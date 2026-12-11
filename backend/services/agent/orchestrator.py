"""WorkBuddy-style Agent orchestrator: Creator Playbooks + CLI Agent streaming."""
from __future__ import annotations
import json
import time
from datetime import timedelta
from typing import Iterator

from backend.api.common import media_url
from backend.core.config import ROOT, now_utc, redact
from backend.database.session import session_scope
from backend.models.tables import AgentSession, AgentMessage, AppSetting, IntelligenceItem, Topic, Article, ImageAsset
from backend.providers import cli_agent as cli
from backend.providers import llm_provider as llm


def _studio_context(include_intel: bool = True) -> str:
    with session_scope() as db:
        pers = (db.get(AppSetting, "persona").value if db.get(AppSetting, "persona") else {}) or {}
        lines = [
            f"你是 AI Creator Studio 的桌面端智能体搭档（类似 WorkBuddy），服务于 AI 技术博主「{pers.get('name', 'AI 创作者')}」。",
            f"账号定位：{pers.get('bio', '')}",
            f"受众：{pers.get('audience', '')}；表达风格：{pers.get('tone', '')}",
            f"禁用词汇：{pers.get('banned_words', [])}",
        ]
        if include_intel:
            hot = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= now_utc() - timedelta(days=3)).order_by(IntelligenceItem.importance.desc()).limit(6).all()
            if hot:
                lines.append("\n当前库中最新高价值 AI 情报参考：")
                for h in hot:
                    lines.append(f"- [{h.category}] {h.title_zh or h.title}（来源：{h.source_name}，重要度 {int(h.importance * 100)}）")
        return "\n".join(lines)


def stream_turn(session_id: int, prompt: str, playbook: str = "", include_intel: bool = True) -> Iterator[dict]:
    """Run one user turn, persist user+assistant messages, yield WorkBuddy-style SSE events."""
    t0 = time.time()
    with session_scope() as db:
        sess = db.get(AgentSession, session_id)
        if not sess:
            yield {"type": "error", "message": "会话不存在"}
            return
        if sess.title in ("新建 Agent 任务", "") and prompt.strip():
            sess.title = prompt.strip()[:36]
        sess.status = "running"
        engine = sess.engine
        cwd = sess.workspace_dir or str(ROOT)
        perm = sess.permission_mode
        cli_sid = sess.cli_session_id
        db.add(AgentMessage(session_id=session_id, role="user", content=prompt, engine=engine, status="done"))
        asst = AgentMessage(session_id=session_id, role="assistant", content="", events=[], artifacts={}, engine=engine, status="streaming")
        db.add(asst)
        db.flush()
        asst_id = asst.id

    events: list[dict] = []
    text_parts: list[str] = []
    artifacts: dict = {}
    new_cli_sid = cli_sid
    final_status = "done"

    def record(ev: dict) -> dict:
        if ev.get("type") not in ("text", "done", "session"):
            events.append(ev)
        return ev

    try:
        if playbook == "daily_pipeline":
            yield from _run_daily_pipeline(events, text_parts, artifacts)
        else:
            sys_prompt = _studio_context(include_intel=include_intel)
            if engine in ("claude_cli", "codex_cli", "custom_cli"):
                skey = f"agent-{session_id}"
                for ev in cli.stream_cli_agent(skey, engine, prompt, system=sys_prompt, cwd=cwd, permission_mode=perm, cli_session_id=cli_sid):
                    if ev["type"] == "session" and ev.get("cli_session_id"):
                        new_cli_sid = ev["cli_session_id"]
                    elif ev["type"] == "text":
                        if ev.get("final") and text_parts:
                            continue  # avoid duplicating streamed chunks on final result event
                        text_parts.append(ev.get("delta", ""))
                    elif ev["type"] == "error":
                        final_status = "error"
                    yield record(ev)
            else:
                yield record({"type": "status", "message": "正在调用 HTTP 大模型..."})
                try:
                    out = llm.chat([{"role": "system", "content": sys_prompt}, {"role": "user", "content": prompt}])
                    text_parts.append(out)
                    yield {"type": "text", "delta": out}
                    yield {"type": "done"}
                except Exception as e:
                    final_status = "error"
                    yield record({"type": "error", "message": redact(str(e))})
    except Exception as e:
        final_status = "error"
        yield record({"type": "error", "message": redact(str(e))[:400]})
    finally:
        dur = int((time.time() - t0) * 1000)
        full_text = "".join(text_parts).strip()
        with session_scope() as db:
            sess = db.get(AgentSession, session_id)
            if sess:
                sess.status = "error" if final_status == "error" else "idle"
                if new_cli_sid:
                    sess.cli_session_id = new_cli_sid
            msg = db.get(AgentMessage, asst_id)
            if msg:
                msg.content = full_text
                msg.events = events[:80]
                msg.artifacts = artifacts
                msg.duration_ms = dur
                msg.status = final_status
        yield {"type": "artifacts", "artifacts": artifacts, "duration_ms": dur, "message_id": asst_id}


def _run_daily_pipeline(events: list[dict], text_parts: list[str], artifacts: dict) -> Iterator[dict]:
    """Autonomous 4-step creator playbook: Collect → Topic Score → Write → 6×1080x1440 PNG."""
    from backend.services.intelligence import pipeline
    from backend.services.topic_engine import scorer
    from backend.services.writing import writer
    from backend.services.image_generation import renderer
    from backend.workflows.runner import run_tracked

    def step(name: str, inp: str):
        ev = {"type": "tool_call", "name": name, "input": inp}
        events.append(ev)
        return ev

    def res(name: str, out: str):
        ev = {"type": "tool_result", "name": name, "output": out}
        events.append(ev)
        return ev

    yield step("情报采集", "检查今日全球 AI 情报库（若不足则实时采集）")
    with session_scope() as db:
        cnt = db.query(IntelligenceItem).count()
    if cnt < 5:
        rl = run_tracked("daily_intelligence", lambda r: pipeline.collect_all(r, hours=24), "agent")
        with session_scope() as db:
            cnt = db.query(IntelligenceItem).count()
        yield res("情报采集", f"已完成采集，情报库共 {cnt} 条")
    else:
        yield res("情报采集", f"情报库已有 {cnt} 条最新情报，跳过重复抓取")

    yield step("热点选题", "按 6 维加权模型评估并选出今日最优选题")
    rec = scorer.recommend(force_llm=False)
    tid = rec["best"]
    with session_scope() as db:
        tp = db.get(Topic, tid)
        t_title, t_score = tp.title, tp.score
    yield res("热点选题", f"最优选题 #{tid}（评分 {t_score}）：{t_title}")

    yield step("AI 创作文案", "按博主人设生成小红书标题、正文、话题与信源")
    aid = writer.generate_article(topic_id=tid)
    with session_scope() as db:
        art = db.get(Article, aid)
        a_title, a_body, a_tags, a_tpl = art.title, art.body, list(art.hashtags or []), art.visual_template
    yield res("AI 创作文案", f"作品 #{aid} 已生成：《{a_title}》（{len(a_body)} 字）")

    yield step("视觉排版出图", f"使用模板 {a_tpl} 渲染 6 张 1080×1440 中文 PNG")
    gres = renderer.generate_set(aid, template=a_tpl, n=6, use_ai_bg=False)
    with session_scope() as db:
        imgs = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
        urls = [media_url(i.file_path) + f"?v={i.version}" for i in imgs if i.file_path]
    yield res("视觉排版出图", f"成功渲染 {gres['ok']}/6 张 1080×1440 PNG")

    artifacts.update({"article_id": aid, "topic_id": tid, "title": a_title, "body": a_body, "hashtags": a_tags, "image_urls": urls})
    summary = (
        f"已完成今日全流程自动化创作！\n\n"
        f"- **选中选题**：{t_title}（综合评分 {t_score}）\n"
        f"- **生成标题**：《{a_title}》\n"
        f"- **正文摘要**：{a_body[:160]}...\n"
        f"- **视觉产物**：已生成 {len(urls)} 张 `1080×1440` 小红书竖版图文，可在右侧面板直接预览、导出 ZIP 或一键前往发布工作台。"
    )
    text_parts.append(summary)
    yield {"type": "text", "delta": summary}
    yield {"type": "done"}
