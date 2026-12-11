"""Collection → clean → dedupe → time-validate → credibility → AI summary → persist."""
from __future__ import annotations
import asyncio
import hashlib
import math
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import httpx

from backend.core.config import now_utc, redact
from backend.database.session import session_scope
from backend.models.tables import IntelligenceItem, Source
from backend.providers import llm_provider as llm
from backend.services.intelligence import collectors as C

CATEGORIES = ["AI模型", "AI Agent", "AI应用", "AI编程", "算力芯片", "AI商业", "AI政策", "开源工具", "学术论文"]
_TRACK = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "fbclid", "gclid", "source", "cmpid"}
_STOP = set("the a an of to in on for and or with is are was be by at from as its it this that new how why what your you we our can will into over more than not has have had".split())


def canonical_url(url: str) -> str:
    try:
        p = urlsplit(url.strip())
        host = p.netloc.lower().removeprefix("www.")
        q = urlencode([(k, v) for k, v in parse_qsl(p.query) if k.lower() not in _TRACK])
        return urlunsplit(("https", host, p.path.rstrip("/"), q, ""))
    except Exception:
        return url


def fingerprint(url: str) -> str:
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()


def tokens(title: str) -> set[str]:
    t = re.sub(r"[^\w\u4e00-\u9fff]+", " ", title.lower())
    words = {w for w in t.split() if len(w) >= 3 and w not in _STOP}
    zh = re.findall(r"[\u4e00-\u9fff]", t)
    words |= {zh[i] + zh[i + 1] for i in range(len(zh) - 1)}
    return words


def similar(a: set[str], b: set[str]) -> bool:
    if not a or not b:
        return False
    inter = a & b
    return len(inter) >= 3 and len(inter) / len(a | b) >= 0.5


def classify(text: str, src_type: str = "") -> str:
    t = text.lower()
    if src_type == "github":
        for cat, pat in (("AI编程", r"cursor|copilot|claude code|codex|coding|code review|ide\b|编程"), ("AI Agent", r"agent|agentic|mcp|skills|workflow|智能体"), ("AI模型", r"\bllms?\b|model|diffusion|inference|weights|gpt|qwen|llama")):
            if re.search(pat, t):
                return cat
        return "开源工具"
    rules = [
        ("学术论文", r"arxiv|paper|benchmark dataset|we propose|论文") if src_type == "arxiv" else None,
        ("算力芯片", r"\bgpu|nvidia|chip|tpu|h100|b200|semiconductor|算力|芯片|inference hardware|datacenter|data center"),
        ("AI政策", r"regulat|\bpolicy|\blaws?\b|congress|eu ai act|lawsuit|copyright|监管|政策|法案"),
        ("AI编程", r"cursor|copilot|claude code|codex|coding|ide\b|programming|developer tool|code review|vibe cod|编程"),
        ("AI Agent", r"agent|agentic|mcp|model context protocol|workflow|autonomous|智能体"),
        ("AI模型", r"gpt-?\d|claude|gemini|llama|qwen|deepseek|mistral|grok|model release|launches? .*model|benchmark|reasoning model|大模型|new model|weights"),
        ("AI商业", r"funding|raises|valuation|acquisition|acquires|revenue|ipo|startup|invest|billion|million|融资|估值|收购"),
        ("开源工具", r"github\.com|open[- ]source|open source|repo|library|framework|sdk|开源"),
    ]
    for r in rules:
        if r and re.search(r[1], t):
            return r[0]
    if src_type == "arxiv":
        return "学术论文"
    if src_type == "github":
        return "开源工具"
    return "AI应用"


def rule_scores(raw: C.RawItem, n_sources: int) -> tuple[float, float, float]:
    cred = {"arxiv": 0.85, "github": 0.8, "hackernews": 0.6, "rss": 0.7, "tavily": 0.65}.get(raw.source_type, 0.6)
    if raw.is_official:
        cred = 0.95
    cred = min(0.98, cred + 0.05 * (n_sources - 1))
    viral = min(1.0, math.log10(raw.heat + 1) / 3.2) if raw.heat else (0.55 if raw.is_official else 0.35)
    age_h = (now_utc() - raw.published_at).total_seconds() / 3600 if raw.published_at else 24
    rec = max(0.0, 1 - age_h / 72)
    imp = 0.4 * cred + 0.35 * viral + 0.25 * rec
    return round(cred, 2), round(viral, 2), round(imp, 2)


async def _gather(sources: list[dict], hours: int, rl) -> tuple[list[C.RawItem], dict]:
    status: dict[str, dict] = {}
    tavily_key = os.environ.get("TAVILY_API_KEY", "")
    async with httpx.AsyncClient(timeout=25, headers=C.UA, follow_redirects=True) as client:
        async def run(s):
            t = s["type"]
            if t == "hackernews":
                res = await C.collect_hackernews(client, s, hours)
            elif t == "github" and s["key"] == "github_trending" or t == "github_trending":
                res = await C.collect_github_trending(client, s, hours)
            elif t == "github":
                res = await C.collect_github_api(client, s, hours)
            elif t == "arxiv":
                res = await C.collect_arxiv(client, s, hours)
            elif t == "rss":
                res = await C.collect_rss(client, s, hours)
            elif t == "tavily":
                res = await C.collect_tavily(client, s, hours, tavily_key)
            else:
                raise RuntimeError(f"未知信源类型 {t}")
            return res

        async def run_wrapped(s):
            try:
                return s, await run(s), None
            except Exception as e:
                return s, None, e

        items: list[C.RawItem] = []
        done_cnt = 0
        total_src = len(sources)
        for fut in asyncio.as_completed([run_wrapped(s) for s in sources]):
            s, res, err = await fut
            done_cnt += 1
            if err is not None:
                status[s["key"]] = {"ok": False, "count": 0, "error": redact(f"{type(err).__name__}: {err}")[:200]}
                rl.warn(f"信源 {s['name']} 失败：{status[s['key']]['error']}")
            else:
                status[s["key"]] = {"ok": True, "count": len(res), "error": ""}
                rl.info(f"信源 {s['name']}：获取 {len(res)} 条")
                items.extend(res)
            if hasattr(rl, "step_update"):
                rl.step_update(0, f"已完成 {done_cnt}/{total_src} 个信源，累计 {len(items)} 条")
        return items, status


async def _extract(items: list[C.RawItem], rl, limit: int = 18):
    targets = sorted([i for i in items if not i.content], key=lambda x: (-int(x.is_official), -x.heat))[:limit]
    token = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN", "")
    sem = asyncio.Semaphore(6)
    async with httpx.AsyncClient(timeout=12, headers={**C.UA, **({"Authorization": f"Bearer {token}"} if token else {})}, follow_redirects=True) as client:
        async def one(it):
            async with sem:
                try:
                    it.content = await C.extract_article(client, it)
                except Exception:
                    it.content = ""
        await asyncio.gather(*[one(i) for i in targets])
    got = sum(1 for i in targets if i.content)
    rl.info(f"正文抽取：{got}/{len(targets)} 成功")


def _dedupe_batch(items: list[C.RawItem]) -> list[tuple[C.RawItem, list[dict]]]:
    items = sorted(items, key=lambda x: (not x.is_official, x.published_at or datetime.max))
    kept: list[tuple[C.RawItem, set[str], list[dict]]] = []
    seen_url: dict[str, int] = {}
    for it in items:
        cu = canonical_url(it.url)
        tk = tokens(it.title)
        idx = seen_url.get(cu)
        if idx is None:
            for i, (k, ktk, _) in enumerate(kept):
                if similar(tk, ktk):
                    idx = i
                    break
        if idx is not None:
            kept[idx][2].append({"name": it.source_name, "url": it.url, "published_at": it.published_at.isoformat() if it.published_at else None})
            continue
        seen_url[cu] = len(kept)
        kept.append((it, tk, []))
    return [(k, o) for k, _, o in kept]


def _time_validate(items: list[C.RawItem], hours: int, rl) -> list[C.RawItem]:
    now = now_utc()
    cutoff = now - timedelta(hours=hours)
    out, future, old = [], 0, 0
    for it in items:
        if it.published_at is None:
            it.published_at = now
            it.event_time_note = (it.event_time_note + "；源未提供发布时间，已记为采集时间").strip("；")
        if it.published_at > now + timedelta(hours=1):
            future += 1
            continue
        if it.published_at < cutoff and it.source_type != "github":
            old += 1
            continue
        out.append(it)
    rl.info(f"时间校验：保留 {len(out)}，丢弃未来时间 {future}、超出窗口 {old}")
    return out


def collect_all(rl, hours: int = 24, source_keys: list[str] | None = None) -> dict:
    with session_scope() as db:
        q = db.query(Source).filter_by(enabled=True)
        if source_keys:
            q = db.query(Source).filter(Source.key.in_(source_keys))
        sources = [dict(key=s.key, name=s.name, type=s.type, url=s.url, is_official=s.is_official, config=s.config or {}) for s in q.all()]
    rl.info(f"开始采集：{len(sources)} 个信源，时间窗口 {hours} 小时")
    if hasattr(rl, "step_start"):
        rl.step_start(0, f"并行拉取 {len(sources)} 个信源（{hours}h 窗口）")
    raw, status = asyncio.run(_gather(sources, hours, rl))
    ok_cnt = sum(1 for st in status.values() if st.get("ok"))
    with session_scope() as db:
        for k, st in status.items():
            s = db.query(Source).filter_by(key=k).first()
            if s:
                s.last_fetch_at = now_utc()
                s.last_status = "ok" if st["ok"] else "error"
                s.last_error = st["error"]
                s.last_count = st["count"]
    rl.info(f"原始条目 {len(raw)}")
    if hasattr(rl, "step_done"):
        rl.step_done(0, f"{ok_cnt}/{len(sources)} 个信源成功，共 {len(raw)} 条")

    if hasattr(rl, "step_start"):
        rl.step_start(1, f"对 {len(raw)} 条原始条目批内去重...")
    merged_all = _dedupe_batch(raw)
    rl.info(f"批内去重：{len(raw)} → {len(merged_all)}")
    if hasattr(rl, "step_done"):
        rl.step_done(1, f"去重 {len(raw)} → {len(merged_all)} 条")

    if hasattr(rl, "step_start"):
        rl.step_start(2, f"校验 {hours} 小时时间窗口...")
    valid_items = _time_validate([m[0] for m in merged_all], hours, rl)
    valid_set = {id(it) for it in valid_items}
    merged = [m for m in merged_all if id(m[0]) in valid_set]
    if hasattr(rl, "step_done"):
        rl.step_done(2, f"时间校验通过 {len(merged)}/{len(merged_all)} 条")

    if hasattr(rl, "step_start"):
        rl.step_start(3, f"抽取正文并评估 {len(merged)} 条情报可信度...")
    asyncio.run(_extract([m[0] for m in merged], rl))

    new_ids: list[int] = []
    dup_db = 0
    with session_scope() as db:
        recent = db.query(IntelligenceItem).filter(IntelligenceItem.collected_at >= now_utc() - timedelta(days=30)).all()
        recent_tk = [(r, tokens(r.title)) for r in recent]
        by_fp = {r.fingerprint: r for r in recent}
        for it, others in merged:
            fp = fingerprint(it.url)
            existing = by_fp.get(fp)
            if existing is None:
                tk = tokens(it.title)
                for r, rtk in recent_tk:
                    if similar(tk, rtk):
                        existing = r
                        break
            if existing is not None:
                dup_db += 1
                urls = {o.get("url") for o in (existing.other_sources or [])}
                add = [o for o in others if o["url"] not in urls]
                if it.url != existing.url and it.url not in urls:
                    add.append({"name": it.source_name, "url": it.url, "published_at": it.published_at.isoformat() if it.published_at else None})
                if add:
                    existing.other_sources = (existing.other_sources or []) + add
                if it.heat > existing.heat:
                    existing.heat = it.heat
                continue
            n_src = 1 + len(others)
            cred, viral, imp = rule_scores(it, n_src)
            row = IntelligenceItem(
                fingerprint=fp, title=it.title[:500], summary=it.summary, content=it.content, url=it.url, canonical_url=canonical_url(it.url),
                source_key=it.source_key, source_name=it.source_name, source_type=it.source_type, is_official=it.is_official,
                category=classify(it.title + " " + it.summary, it.source_type), published_at=it.published_at, event_time=it.event_time,
                event_time_note=it.event_time_note, heat=it.heat, key_data=[k for k in it.key_data if k], other_sources=others,
                credibility=cred, virality=viral, importance=imp, suitable_xhs=True, enrich_mode="rule", collected_at=now_utc())
            db.add(row)
            db.flush()
            new_ids.append(row.id)
            by_fp[fp] = row
            recent_tk.append((row, tokens(row.title)))
    if hasattr(rl, "step_done"):
        rl.step_done(3, f"待入库 {len(new_ids)} 条，历史重复合并 {dup_db} 条")

    if hasattr(rl, "step_start"):
        rl.step_start(4, "调用大模型生成中文摘要与评分..." if (new_ids and llm.llm_available()) else "使用规则模式摘要评分")
    enriched = enrich_batch(rl, limit=24) if new_ids else 0
    if hasattr(rl, "step_done"):
        rl.step_done(4, f"AI 摘要完成 {enriched} 条" if enriched else "规则模式完成")

    if hasattr(rl, "step_start"):
        rl.step_start(5, "确认入库并更新统计...")
    rl.info(f"入库：新增 {len(new_ids)}，与历史重复合并 {dup_db}")
    if hasattr(rl, "step_done"):
        rl.step_done(5, f"新增 {len(new_ids)} 条，合并重复 {dup_db} 条")
    return {"new": len(new_ids), "duplicates_merged": dup_db, "raw": len(raw), "sources": status, "enriched": enriched}


# ---------------- AI enrichment ----------------

def enrich_batch(rl, limit: int = 24) -> int:
    if not llm.llm_available():
        rl.warn("未配置可用大模型，AI 摘要/评分使用规则模式（已标记 enrich_mode=rule）")
        return 0
    with session_scope() as db:
        rows = db.query(IntelligenceItem).filter_by(enriched=False).order_by(IntelligenceItem.importance.desc()).limit(limit).all()
        payload = [dict(id=r.id, title=r.title, summary=r.summary[:400], content=(r.content or "")[:700], source=r.source_name,
                        official=r.is_official, published=r.published_at.isoformat() if r.published_at else "", heat=r.heat) for r in rows]
    done = 0
    sysmsg = ("你是资深 AI 行业分析师，服务于一位面向小红书的 AI 技术博主（受众：开发者、AI 爱好者）。"
              "对每条情报输出 JSON：{\"items\":[{\"id\":int,\"title_zh\":中文标题(<=40字，忠实原意，不夸张),\"summary_zh\":一句话中文摘要(<=80字),"
              "\"key_data\":[关键数据，原文出现的数字/指标，没有则空数组],\"category\":之一" + str(CATEGORIES) + ",\"credibility\":0-1,\"virality\":0-1,\"importance\":0-1,"
              "\"suitable_xhs\":bool,\"event_time\":\"事件实际发生日期 YYYY-MM-DD，无法确定则 null\",\"event_time_note\":\"事件时间依据，<=30字\"}]}。"
              "严禁编造原文没有的数字；可信度考虑官方信源与是否多源佐证。")
    for i in range(0, len(payload), 6):
        chunk = payload[i:i + 6]
        try:
            out = llm.chat_json(sysmsg, "情报列表：\n" + str(chunk), max_tokens=3000)
            arr = out.get("items", out) if isinstance(out, dict) else out
        except Exception as e:
            rl.warn(f"AI 摘要批次失败：{redact(str(e))[:150]}")
            continue
        with session_scope() as db:
            for o in arr:
                r = db.get(IntelligenceItem, int(o.get("id", -1)))
                if not r:
                    continue
                r.title_zh = str(o.get("title_zh") or "")[:200]
                r.summary_zh = str(o.get("summary_zh") or "")[:300]
                if o.get("key_data"):
                    r.key_data = [str(x) for x in o["key_data"]][:6]
                if o.get("category") in CATEGORIES:
                    r.category = o["category"]
                for f, k in (("credibility", "credibility"), ("virality", "virality"), ("importance", "importance")):
                    try:
                        setattr(r, f, round(max(0.0, min(1.0, float(o[k]))), 2))
                    except Exception:
                        pass
                r.suitable_xhs = bool(o.get("suitable_xhs", True))
                et = o.get("event_time")
                if et:
                    try:
                        r.event_time = datetime.fromisoformat(str(et)[:10])
                    except Exception:
                        pass
                r.event_time_note = str(o.get("event_time_note") or r.event_time_note)[:120]
                r.enriched = True
                r.enrich_mode = "llm"
                done += 1
        if hasattr(rl, "step_update"):
            rl.step_update(4, f"AI 精加工进度：{done}/{len(payload)} 条")
    rl.info(f"AI 摘要与评估完成 {done} 条")
    return done


def rule_analysis(r: IntelligenceItem) -> dict:
    others = r.other_sources or []
    official = [{"name": r.source_name, "url": r.url}] if r.is_official else []
    facts = [x for x in [r.summary_zh or r.summary] if x]
    if r.content:
        facts += [s.strip() for s in re.split(r"(?<=[。.!?])\s+", r.content)[:3] if len(s.strip()) > 30]
    return {
        "background": r.summary or r.title, "core_facts": facts[:4], "key_data": r.key_data or [],
        "official_sources": official, "other_sources": [{"name": o.get("name"), "url": o.get("url")} for o in others],
        "tech_interpretation": "（规则模式：未调用大模型。请配置大模型后点击『重新生成 AI 解读』获得技术解读。）",
        "industry_impact": "（待 AI 解读）", "dev_value": "（待 AI 解读）",
        "xhs_angle": f"可从「{r.category}」角度切入，用通俗语言解释“{(r.title_zh or r.title)[:30]}”对开发者/普通用户意味着什么。",
        "original_url": r.url, "mode": "rule",
    }


_ANALYZE_LOCK = threading.Lock()
ANALYZING_IDS: set[int] = set()


def is_analyzing(item_id: int) -> bool:
    with _ANALYZE_LOCK:
        return item_id in ANALYZING_IDS


def start_deep_analysis_async(item_id: int, force: bool = False) -> bool:
    """Kick off background LLM deep analysis without blocking detail HTTP responses."""
    if not llm.llm_available():
        return False
    with _ANALYZE_LOCK:
        if item_id in ANALYZING_IDS:
            return True
    if not force:
        with session_scope() as db:
            r = db.get(IntelligenceItem, item_id)
            if not r or (r.analysis and r.analysis.get("mode") == "llm"):
                return False
    with _ANALYZE_LOCK:
        if item_id in ANALYZING_IDS:
            return True
        ANALYZING_IDS.add(item_id)

    def _run():
        try:
            deep_analysis(item_id, force=force)
        finally:
            with _ANALYZE_LOCK:
                ANALYZING_IDS.discard(item_id)

    threading.Thread(target=_run, daemon=True, name=f"intel-analyze-{item_id}").start()
    return True


def deep_analysis(item_id: int, force: bool = False) -> dict:
    with session_scope() as db:
        r = db.get(IntelligenceItem, item_id)
        if not r:
            raise KeyError(item_id)
        if r.analysis and r.analysis.get("mode") == "llm" and not force:
            return r.analysis
        snap = dict(title=r.title, summary=r.summary, content=(r.content or "")[:3500], source=r.source_name, url=r.url, published=str(r.published_at),
                    official=r.is_official, others=r.other_sources or [], key_data=r.key_data, category=r.category)
    ana = None
    if llm.llm_available():
        try:
            ana = llm.chat_json(
                "你是资深 AI 行业分析师。基于给定情报（只能使用其中的事实，不得编造数据与来源），输出 JSON，字段："
                "background(事件背景,<=120字),core_facts(核心事实数组,3-5条),key_data(关键数据数组,来自原文),tech_interpretation(技术解读,<=200字,通俗但专业),"
                "industry_impact(行业影响,<=150字),dev_value(对 AI 开发者的价值,<=150字),xhs_angle(小红书创作角度,给出2个切入角度,<=150字)。"
                "若原文信息不足，请在相应字段如实说明“原文未提供”。",
                str(snap), max_tokens=2200, retries=0, timeout=35)
            ana = {k: ana.get(k) for k in ("background", "core_facts", "key_data", "tech_interpretation", "industry_impact", "dev_value", "xhs_angle")}
            ana["official_sources"] = [{"name": snap["source"], "url": snap["url"]}] if snap["official"] else []
            ana["other_sources"] = [{"name": o.get("name"), "url": o.get("url")} for o in snap["others"]]
            ana["original_url"] = snap["url"]
            ana["mode"] = "llm"
        except Exception:
            ana = None
    with session_scope() as db:
        r = db.get(IntelligenceItem, item_id)
        if ana is not None:
            r.analysis = ana
        elif not r.analysis:
            r.analysis = rule_analysis(r)
        return r.analysis
