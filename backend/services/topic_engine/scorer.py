"""Topic scoring: 6 weighted dimensions, each with an explanation."""
from __future__ import annotations
import math
from datetime import timedelta

from backend.core.config import now_utc, redact, BJ
from backend.database.session import session_scope
from backend.models.tables import IntelligenceItem, Topic, AppSetting
from backend.providers import llm_provider as llm

DIMS = [("truth", "真实性", 0.25), ("timeliness", "时间敏感性", 0.20), ("tech", "AI 技术价值", 0.20),
        ("user_value", "目标用户价值", 0.15), ("viral", "内容传播潜力", 0.15), ("visual", "图片表达能力", 0.05)]

CAT_TECH = {"AI模型": 90, "AI Agent": 90, "AI编程": 85, "开源工具": 80, "学术论文": 75, "算力芯片": 65, "AI应用": 65, "AI商业": 45, "AI政策": 40}
CAT_USER = {"AI编程": 90, "开源工具": 88, "AI Agent": 85, "AI应用": 80, "AI模型": 75, "学术论文": 45, "算力芯片": 45, "AI商业": 55, "AI政策": 50}
CAT_STYLE = {"AI模型": "news_flash", "AI Agent": "tech_deep_dive", "AI编程": "tool_tutorial", "开源工具": "github_recommend", "学术论文": "beginner_guide",
             "算力芯片": "trend_analysis", "AI应用": "tool_tutorial", "AI商业": "trend_analysis", "AI政策": "trend_analysis"}


def persona() -> dict:
    with session_scope() as db:
        r = db.get(AppSetting, "persona")
        return dict(r.value) if r else {}


def total(dims: dict) -> float:
    return round(sum(dims[k]["score"] * w for k, _, w in DIMS), 1)


def rule_score(it: dict) -> dict:
    age_h = (now_utc() - it["published_at"]).total_seconds() / 3600 if it.get("published_at") else 48
    n_other = len(it.get("other_sources") or [])
    truth = it["credibility"] * 100
    tl = max(20, 100 - age_h * 1.5) if it["source_type"] != "github" else 70
    tech = CAT_TECH.get(it["category"], 60) + (5 if it["is_official"] else 0)
    user = CAT_USER.get(it["category"], 60) + (5 if it["suitable_xhs"] else -20)
    viral = it["virality"] * 100
    visual = 55 + (20 if it.get("key_data") else 0) + (10 if it["category"] in ("AI模型", "开源工具", "AI Agent") else 0)
    dims = {
        "truth": {"score": round(truth), "why": f"{'官方信源' if it['is_official'] else it['source_name']}" + (f"，另有 {n_other} 个来源佐证" if n_other else "，暂为单一来源，发布前需交叉核对")},
        "timeliness": {"score": round(tl), "why": f"发布于约 {int(age_h)} 小时前" if it["source_type"] != "github" else "GitHub 项目趋势，持续热度"},
        "tech": {"score": min(100, round(tech)), "why": f"属于「{it['category']}」，与账号赛道{'高度' if tech >= 80 else '部分'}相关"},
        "user_value": {"score": min(100, round(user)), "why": "开发者/AI 爱好者可直接上手或理解" if user >= 75 else "需要转译后才对普通读者有价值"},
        "viral": {"score": round(viral), "why": f"热度 {it['heat']}" if it["heat"] else "无明确热度数据，按信源类型估计"},
        "visual": {"score": min(100, round(visual)), "why": "含可视化的关键数据" if it.get("key_data") else "缺少数字，需靠概念图表达"},
    }
    return dims


def _snapshot(r: IntelligenceItem) -> dict:
    return dict(id=r.id, title=r.title_zh or r.title, orig_title=r.title, summary=r.summary_zh or r.summary, category=r.category, source_name=r.source_name, source_type=r.source_type,
                is_official=r.is_official, credibility=r.credibility, virality=r.virality, heat=r.heat, suitable_xhs=r.suitable_xhs, key_data=r.key_data or [],
                other_sources=r.other_sources or [], published_at=r.published_at)


def _llm_refine(cands: list[dict], pers: dict) -> dict[int, dict]:
    if not llm.llm_available():
        return {}
    brief = [dict(id=c["id"], title=c["title"], summary=c["summary"][:200], category=c["category"], source=c["source_name"], official=c["is_official"], rule={k: v["score"] for k, v in c["dims"].items()}) for c in cands]
    sysmsg = ("你是小红书 AI 博主的选题总监。账号人设：" + str(pers.get("bio", "")) + " 受众：" + str(pers.get("audience", "")) +
              "。对每条情报给出选题判断，输出 JSON {\"items\":[{\"id\":int,\"topic_title\":小红书选题标题(<=24字,不夸张不标题党),"
              "\"scores\":{\"truth\":0-100,\"timeliness\":..,\"tech\":..,\"user_value\":..,\"viral\":..,\"visual\":..},"
              "\"why\":{同键的一句话理由},\"recommend_reason\":2-3句,\"target_audience\":一句,\"viral_value\":一句,\"suggested_structure\":[4-6个要点]}]}。"
              "参考 rule 分数但可修正；不得编造事实。")
    try:
        out = llm.chat_json(sysmsg, str(brief), max_tokens=3500)
        arr = out.get("items", []) if isinstance(out, dict) else out
        return {int(o["id"]): o for o in arr if "id" in o}
    except Exception:
        return {}


def build_topic_fields(c: dict, ref: dict | None) -> dict:
    dims = c["dims"]
    mode = "rule"
    title = c["title"]
    reason = ""
    aud = "AI 技术爱好者、开发者、AI 产品经理"
    viral_v = ""
    structure = ["一句话结论/钩子", "发生了什么（含关键数据）", "技术原理通俗解读", "对开发者/普通人的实际价值", "我的判断与互动提问"]
    if ref:
        mode = "llm"
        title = ref.get("topic_title") or title
        for k, _, _ in DIMS:
            try:
                dims[k] = {"score": int(max(0, min(100, float(ref["scores"][k])))), "why": str(ref.get("why", {}).get(k) or dims[k]["why"])}
            except Exception:
                pass
        reason = ref.get("recommend_reason", "")
        aud = ref.get("target_audience") or aud
        viral_v = ref.get("viral_value", "")
        structure = ref.get("suggested_structure") or structure
    if not reason:
        top = sorted(DIMS, key=lambda d: -dims[d[0]]["score"])[:2]
        reason = f"综合得分较高，主要优势：{top[0][1]}（{dims[top[0][0]]['why']}）；{top[1][1]}（{dims[top[1][0]]['why']}）。"
    if not viral_v:
        viral_v = f"「{c['category']}」话题，" + ("可用关键数据做对比图提升收藏率。" if c.get("key_data") else "可用概念图 + 实操建议提升收藏率。")
    return dict(title=title, score=total(dims), score_detail=dims, recommend_reason=reason, target_audience=aud, viral_value=viral_v, suggested_structure=structure, score_mode=mode)


def recommend(rl=None, hours: int = 48, force_llm: bool = True) -> dict:
    """Score recent intelligence, upsert topics, flag 1 best + 2 backup for today."""
    pers = persona()
    today = now_utc().replace(tzinfo=None).astimezone(BJ).strftime("%Y-%m-%d") if False else __import__("datetime").datetime.now(BJ).strftime("%Y-%m-%d")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(0, f"读取最近 {hours} 小时情报...")
    with session_scope() as db:
        rows = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= now_utc() - timedelta(hours=hours), IntelligenceItem.suitable_xhs == True).all()  # noqa: E712
        if len(rows) < 3:  # widen window when quiet
            rows = db.query(IntelligenceItem).filter(IntelligenceItem.suitable_xhs == True).order_by(IntelligenceItem.published_at.desc()).limit(40).all()  # noqa: E712
        snaps = [_snapshot(r) for r in rows]
        used = {t.intelligence_id for t in db.query(Topic).filter(Topic.status.in_(["created", "published"])).all()}
    if not snaps:
        raise RuntimeError("情报库为空，请先采集情报")
    if rl and hasattr(rl, "step_done"):
        rl.step_done(0, f"读取 {len(snaps)} 条有效情报")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(1, "过滤已使用条目并按赛道定位初筛...")
    for s in snaps:
        s["dims"] = rule_score(s)
        s["rule_total"] = total(s["dims"])
    snaps = [s for s in snaps if s["id"] not in used]
    snaps.sort(key=lambda s: -s["rule_total"])
    top = snaps[:8]
    if rl and hasattr(rl, "step_done"):
        rl.step_done(1, f"筛出 {len(top)} 条高潜候选")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(2, "6 维度选题评分中...")
    refs = _llm_refine(top, pers) if force_llm else {}
    if rl:
        rl.info(f"候选 {len(snaps)} 条，进入精评 {len(top)} 条，{'AI 精评成功' if refs else '使用规则评分'}")
    scored = []
    for c in top:
        f = build_topic_fields(c, refs.get(c["id"]))
        scored.append((c, f))
    scored.sort(key=lambda x: -x[1]["score"])
    if rl and hasattr(rl, "step_done"):
        rl.step_done(2, f"{'AI 精评' if refs else '规则评分'}完成 {len(scored)} 条")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(3, "写入推荐与备选选题...")
    ids = []
    with session_scope() as db:
        # reset old auto recommendations for today
        for t in db.query(Topic).filter(Topic.rec_date == today, Topic.status.in_(["recommended", "backup"])).all():
            t.status = "candidate"
        for rank, (c, f) in enumerate(scored):
            t = db.query(Topic).filter_by(intelligence_id=c["id"]).first()
            if t is None:
                t = Topic(intelligence_id=c["id"], manual=False)
                db.add(t)
            if t.status in ("created", "published", "dismissed"):
                continue
            for k, v in f.items():
                setattr(t, k, v)
            t.angle = CAT_STYLE.get(c["category"], "tech_deep_dive")
            t.rec_date = today
            t.status = "recommended" if rank == 0 else ("backup" if rank <= 2 else "candidate")
            db.flush()
            ids.append(t.id)
    if rl and hasattr(rl, "step_done"):
        rl.step_done(3, f"输出 {len(ids)} 个推荐选题")
    return {"topic_ids": ids, "best": ids[0] if ids else None, "mode": "llm" if refs else "rule"}


def assistant(prompt: str) -> dict:
    """Free-form request → ranked recommendations from REAL intelligence."""
    p = prompt.lower()
    cats = []
    for kw, cat in (("github", "开源工具"), ("开源", "开源工具"), ("agent", "AI Agent"), ("智能体", "AI Agent"), ("编程", "AI编程"), ("模型", "AI模型"), ("论文", "学术论文"), ("芯片", "算力芯片"), ("商业", "AI商业"), ("融资", "AI商业"), ("政策", "AI政策")):
        if kw in p and cat not in cats:
            cats.append(cat)
    with session_scope() as db:
        q = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= now_utc() - timedelta(days=3))
        if cats:
            q = q.filter(IntelligenceItem.category.in_(cats))
        rows = q.order_by(IntelligenceItem.importance.desc()).limit(10).all()
        snaps = [_snapshot(r) for r in rows]
    if not snaps:
        return {"message": "最近 3 天没有匹配的情报，请先在『全球 AI 情报』采集，或放宽条件。", "items": []}
    for s in snaps:
        s["dims"] = rule_score(s)
    snaps.sort(key=lambda s: -total(s["dims"]))
    top = snaps[:3]
    refs = _llm_refine(top, persona())
    items = []
    for c in top:
        f = build_topic_fields(c, refs.get(c["id"]))
        items.append({"intelligence_id": c["id"], "source": c["source_name"], **{k: f[k] for k in ("title", "score", "recommend_reason", "target_audience", "score_mode")}})
    return {"message": f"根据最近 3 天真实情报{('（限定：' + '、'.join(cats) + '）') if cats else ''}，为你筛出 {len(items)} 个候选，排名第一的是「{items[0]['title']}」。", "items": items}
