"""WorkBuddy-style Enterprise Agent orchestrator: Task Planning, Execution Timeline, Deliverables & CLI Streaming."""
from __future__ import annotations
import re
import time
from datetime import timedelta
from typing import Iterator

from backend.api.common import media_url
from backend.core.config import ROOT, now_utc, redact
from backend.database.session import session_scope
from backend.models.tables import AgentSession, AgentMessage, AppSetting, IntelligenceItem, Topic, Article, ImageAsset
from backend.providers import cli_agent as cli
from backend.providers import llm_provider as llm

_CODE_BLOCK_RE = re.compile(r"```([A-Za-z0-9_+\-]*)\n([\s\S]*?)```")
_HASHTAG_RE = re.compile(r"(?<!#)#([\u4e00-\u9fa5A-Za-z0-9_]{2,24})")


def _extract_deliverable(full_text: str) -> dict:
    """Auto-extract structured title, clean body, hashtags, and code blocks from any assistant reply."""
    txt = (full_text or "").strip()
    if not txt:
        return {}

    # If the model narrated its tool thinking before a clear '---' separator followed by a structured heading, strip preamble
    clean_body = txt
    if "\n---\n" in txt:
        head, tail = txt.split("\n---\n", 1)
        if len(tail.strip()) >= 80 and ("##" in tail or "**" in tail) and len(head) < len(tail) * 1.5:
            clean_body = tail.strip()

    lines = [ln.strip() for ln in clean_body.splitlines() if ln.strip()]
    title = ""
    for ln in lines[:8]:
        if ln.startswith("#"):
            cand = ln.lstrip("# ").strip("* ")
            if cand and cand not in ("标题", "正文", "话题"):
                title = cand[:60]
                break
        if ln.startswith("**") and ln.endswith("**") and 4 <= len(ln) <= 64:
            title = ln.strip("* ").strip()[:60]
            break
    if not title and lines:
        title = lines[0].lstrip("#* ").strip()[:60]

    code_blocks = [
        {"lang": (m.group(1) or "text").strip(), "code": m.group(2).strip()}
        for m in _CODE_BLOCK_RE.finditer(clean_body)
        if m.group(2).strip()
    ][:6]

    hashtags = []
    for tag in _HASHTAG_RE.findall(clean_body):
        if tag not in hashtags:
            hashtags.append(tag)
        if len(hashtags) >= 8:
            break

    return {
        "title": title,
        "clean_body": clean_body,
        "word_count": len(clean_body),
        "hashtags": hashtags,
        "code_blocks": code_blocks,
    }


def _studio_context(include_intel: bool = True, query: str = "") -> str:
    from backend.models.tables import KnowledgeBase
    from backend.services.knowledge.retriever import search_knowledge
    from backend.services.tools.hub import get_active_extensions_context

    with session_scope() as db:
        pers = (db.get(AppSetting, "persona").value if db.get(AppSetting, "persona") else {}) or {}
        lines = [
            f"你是 AI Creator Studio 的桌面端智能体搭档（类似 WorkBuddy），服务于 AI 技术博主「{pers.get('name', 'AI 创作者')}」。",
            f"账号定位：{pers.get('bio', '')}",
            f"受众：{pers.get('audience', '')}；表达风格：{pers.get('tone', '')}",
            f"禁用词汇：{pers.get('banned_words', [])}",
        ]
        ext_ctx = get_active_extensions_context("agent", db=db)
        if ext_ctx:
            lines.append(ext_ctx)
        kb_ids = [r[0] for r in db.query(KnowledgeBase.id).filter(KnowledgeBase.attach_to_agent == True).all()]  # noqa: E712
        if include_intel:
            hot = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= now_utc() - timedelta(days=3)).order_by(IntelligenceItem.importance.desc()).limit(6).all()
            if hot:
                lines.append("\n当前库中最新高价值 AI 情报参考：")
                for h in hot:
                    lines.append(f"- [{h.category}] {h.title_zh or h.title}（来源：{h.source_name}，重要度 {int(h.importance * 100)}）")

    if kb_ids and query.strip():
        hits = search_knowledge(query, kb_ids=kb_ids, top_k=3)
        if hits:
            lines.append("\n【知识库 RAG 检索增强参考】")
            for h in hits:
                lines.append(f"- 《{h['doc_title']}》({h['modality']}, 相关度 {h['score']:.2f}): {h['content'][:220]}")
    return "\n".join(lines)


def stream_turn(session_id: int, prompt: str, playbook: str = "", include_intel: bool = True) -> Iterator[dict]:
    """Run one user turn, persist user+assistant messages, yield structured Enterprise Agent SSE events."""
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
    plan_steps: list[dict] = []
    new_cli_sid = cli_sid
    actual_engine = engine
    final_status = "done"

    def record(ev: dict) -> dict:
        if ev.get("type") not in ("text", "done", "session"):
            events.append(ev)
        return ev

    def emit_phase(phase: str, label: str) -> dict:
        ev = {"type": "phase", "phase": phase, "label": label, "ts": int(time.time() * 1000)}
        events.append(ev)
        return ev

    def init_plan(steps: list[dict]) -> dict:
        plan_steps.clear()
        plan_steps.extend(steps)
        ev = {"type": "plan", "steps": [dict(s) for s in plan_steps], "ts": int(time.time() * 1000)}
        events.append(ev)
        return ev

    def update_plan(step_id: str, status: str, detail: str = "", duration_ms: int = 0) -> dict:
        for s in plan_steps:
            if s["id"] == step_id:
                s["status"] = status
                if detail:
                    s["detail"] = detail
                if duration_ms:
                    s["duration_ms"] = duration_ms
                break
        ev = {
            "type": "plan_update",
            "step_id": step_id,
            "status": status,
            "detail": detail,
            "duration_ms": duration_ms,
            "ts": int(time.time() * 1000),
        }
        events.append(ev)
        return ev

    try:
        if playbook == "daily_pipeline":
            yield from _run_daily_pipeline(events, text_parts, artifacts, emit_phase, init_plan, update_plan)
        else:
            yield emit_phase("planning", "任务规划与上下文装配")
            yield init_plan([
                {"id": "s1", "title": "加载人设与情报上下文", "status": "running", "detail": "装配博主定位与近期高价值情报", "duration_ms": 0},
                {"id": "s2", "title": "任务规划与推理", "status": "pending", "detail": "", "duration_ms": 0},
                {"id": "s3", "title": "执行生成与工具调用", "status": "pending", "detail": "", "duration_ms": 0},
                {"id": "s4", "title": "整理交付产物", "status": "pending", "detail": "", "duration_ms": 0},
            ])
            s1_t0 = time.time()
            sys_prompt = _studio_context(include_intel=include_intel, query=prompt)
            yield update_plan("s1", "done", "上下文已就绪", int((time.time() - s1_t0) * 1000))

            s2_t0 = time.time()
            s2_done = False
            s3_started = False
            s3_t0 = time.time()
            yield update_plan("s2", "running", "正在分析任务目标")
            yield emit_phase("executing", "正在执行智能体任务")

            def _run_http_llm() -> Iterator[dict]:
                nonlocal s2_done, s3_started, s3_t0, final_status, actual_engine
                actual_engine = "http_llm"
                if not s2_done:
                    s2_done = True
                    yield update_plan("s2", "done", "上下文分析完成", int((time.time() - s2_t0) * 1000))
                s3_started = True
                s3_t0 = time.time()
                yield update_plan("s3", "running", "正在调用 HTTP 大模型")
                yield record({"type": "status", "message": "正在调用 HTTP 大模型..."})
                try:
                    out = llm.chat([{"role": "system", "content": sys_prompt}, {"role": "user", "content": prompt}])
                    text_parts.append(out)
                    yield {"type": "text", "delta": out}
                    yield {"type": "done"}
                except Exception as e:
                    final_status = "error"
                    yield record({"type": "error", "message": redact(str(e))})

            if engine in ("claude_cli", "codex_cli", "custom_cli"):
                reachable, warn_msg = cli.check_cli_endpoint(engine)
                if not reachable:
                    if llm.llm_available():
                        yield record({"type": "status", "message": f"检测到 {warn_msg}，已自动切换至已配置的 HTTP 大模型继续执行"})
                        yield from _run_http_llm()
                    else:
                        final_status = "error"
                        yield record({
                            "type": "error",
                            "message": f"{warn_msg}。请先启动对应本地代理，或在「系统设置 → 模型配置」配置可用的 HTTP 大模型后重试。",
                        })
                else:
                    skey = f"agent-{session_id}"
                    cli_error_msg = ""
                    for ev in cli.stream_cli_agent(skey, engine, prompt, system=sys_prompt, cwd=cwd, permission_mode=perm, cli_session_id=cli_sid):
                        et = ev["type"]
                        if et == "session" and ev.get("cli_session_id"):
                            new_cli_sid = ev["cli_session_id"]
                        elif et == "thinking":
                            if not s2_done:
                                yield update_plan("s2", "running", (ev.get("text") or "推理规划中")[:64])
                        elif et in ("tool_call", "tool_result"):
                            if not s2_done:
                                s2_done = True
                                yield update_plan("s2", "done", "规划完成", int((time.time() - s2_t0) * 1000))
                            if not s3_started:
                                s3_started = True
                                s3_t0 = time.time()
                            yield update_plan("s3", "running", f"{ev.get('name', 'tool')}: {(ev.get('input') or ev.get('output') or '')[:56]}")
                        elif et == "text":
                            if not s2_done:
                                s2_done = True
                                yield update_plan("s2", "done", "规划完成", int((time.time() - s2_t0) * 1000))
                            if not s3_started:
                                s3_started = True
                                s3_t0 = time.time()
                                yield update_plan("s3", "running", "正在流式输出内容")
                            if ev.get("final") and text_parts:
                                continue
                            text_parts.append(ev.get("delta", ""))
                        elif et == "error":
                            cli_error_msg = ev.get("message") or "CLI 执行错误"
                            continue
                        yield record(ev)

                    if cli_error_msg:
                        if "".join(text_parts).strip().startswith("API Error:"):
                            text_parts.clear()
                        if (
                            not text_parts
                            and any(tok in cli_error_msg for tok in ("ECONNREFUSED", "Connection refused", "连接被拒绝"))
                            and llm.llm_available()
                        ):
                            yield record({"type": "status", "message": f"{engine} 连接被拒绝，已自动回退至 HTTP 大模型重试..."})
                            final_status = "done"
                            yield from _run_http_llm()
                        else:
                            final_status = "error"
                            yield record({"type": "error", "message": cli_error_msg})
            else:
                yield from _run_http_llm()

            if final_status == "error":
                yield update_plan("s3", "error", "执行异常中断", int((time.time() - s3_t0) * 1000))
                yield update_plan("s4", "error", "未生成完整产物")
                yield emit_phase("failed", "任务执行失败")
            else:
                if not s2_done:
                    yield update_plan("s2", "done", "规划完成", int((time.time() - s2_t0) * 1000))
                yield update_plan("s3", "done", f"生成 {sum(len(t) for t in text_parts)} 字输出", int((time.time() - s3_t0) * 1000))
                yield emit_phase("synthesizing", "整理交付产物")
                yield update_plan("s4", "running", "提取结构化标题与代码块")
    except Exception as e:
        final_status = "error"
        yield record({"type": "error", "message": redact(str(e))[:400]})
        yield emit_phase("failed", "任务执行异常")
    finally:
        dur = int((time.time() - t0) * 1000)
        full_text = "".join(text_parts).strip()
        if final_status != "error" and full_text and "deliverable" not in artifacts:
            artifacts["deliverable"] = _extract_deliverable(full_text)
        if final_status != "error" and plan_steps:
            last_step = plan_steps[-1]
            if last_step["status"] != "done":
                yield update_plan(last_step["id"], "done", "产物已就绪", 12)
            yield emit_phase("completed", "任务已完成")
        if plan_steps:
            artifacts["plan"] = [dict(s) for s in plan_steps]

        with session_scope() as db:
            sess = db.get(AgentSession, session_id)
            if sess:
                sess.status = "error" if final_status == "error" else "idle"
                if new_cli_sid:
                    sess.cli_session_id = new_cli_sid
            msg = db.get(AgentMessage, asst_id)
            if msg:
                msg.content = full_text
                msg.engine = actual_engine
                msg.events = events[:100]
                msg.artifacts = artifacts
                msg.duration_ms = dur
                msg.status = final_status
        yield {"type": "artifacts", "artifacts": artifacts, "duration_ms": dur, "message_id": asst_id}


def _run_daily_pipeline(
    events: list[dict],
    text_parts: list[str],
    artifacts: dict,
    emit_phase,
    init_plan,
    update_plan,
) -> Iterator[dict]:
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

    yield emit_phase("planning", "初始化全流程创作计划")
    yield init_plan([
        {"id": "p1", "title": "情报采集", "status": "pending", "detail": "检查今日全球 AI 情报库", "duration_ms": 0},
        {"id": "p2", "title": "六维热点选题", "status": "pending", "detail": "按 6 维加权模型选出最优选题", "duration_ms": 0},
        {"id": "p3", "title": "AI 创作文案", "status": "pending", "detail": "生成标题、正文、话题与信源", "duration_ms": 0},
        {"id": "p4", "title": "视觉排版出图", "status": "pending", "detail": "渲染 6 张 1080×1440 图文", "duration_ms": 0},
    ])
    yield emit_phase("executing", "正在执行全流程自动创作")

    # Step 1
    t_s = time.time()
    yield update_plan("p1", "running", "检查今日全球 AI 情报库")
    yield step("情报采集", "检查今日全球 AI 情报库（若不足则实时采集）")
    with session_scope() as db:
        cnt = db.query(IntelligenceItem).count()
    if cnt < 5:
        run_tracked("daily_intelligence", lambda r: pipeline.collect_all(r, hours=24), "agent")
        with session_scope() as db:
            cnt = db.query(IntelligenceItem).count()
        msg1 = f"已完成采集，情报库共 {cnt} 条"
    else:
        msg1 = f"情报库已有 {cnt} 条最新情报，跳过重复抓取"
    yield res("情报采集", msg1)
    yield update_plan("p1", "done", msg1, int((time.time() - t_s) * 1000))

    # Step 2
    t_s = time.time()
    yield update_plan("p2", "running", "评估今日高潜选题池")
    yield step("热点选题", "按 6 维加权模型评估并选出今日最优选题")
    rec = scorer.recommend(force_llm=False)
    tid = rec["best"]
    with session_scope() as db:
        tp = db.get(Topic, tid)
        t_title, t_score = tp.title, tp.score
    msg2 = f"最优选题 #{tid}（评分 {t_score}）：{t_title}"
    yield res("热点选题", msg2)
    yield update_plan("p2", "done", msg2, int((time.time() - t_s) * 1000))

    # Step 3
    t_s = time.time()
    yield update_plan("p3", "running", "撰写小红书风格图文文案")
    yield step("AI 创作文案", "按博主人设生成小红书标题、正文、话题与信源")
    aid = writer.generate_article(topic_id=tid)
    with session_scope() as db:
        art = db.get(Article, aid)
        a_title, a_body, a_tags, a_tpl = art.title, art.body, list(art.hashtags or []), art.visual_template
    msg3 = f"作品 #{aid} 已生成：《{a_title}》（{len(a_body)} 字）"
    yield res("AI 创作文案", msg3)
    yield update_plan("p3", "done", msg3, int((time.time() - t_s) * 1000))

    # Step 4
    t_s = time.time()
    yield update_plan("p4", "running", f"模板 {a_tpl} 渲染 6 张 PNG")
    yield step("视觉排版出图", f"使用模板 {a_tpl} 渲染 6 张 1080×1440 中文 PNG")
    gres = renderer.generate_set(aid, template=a_tpl, n=6, use_ai_bg=False)
    with session_scope() as db:
        imgs = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
        urls = [media_url(i.file_path) + f"?v={i.version}" for i in imgs if i.file_path]
    msg4 = f"成功渲染 {gres['ok']}/6 张 1080×1440 PNG"
    yield res("视觉排版出图", msg4)
    yield update_plan("p4", "done", msg4, int((time.time() - t_s) * 1000))

    artifacts.update({
        "article_id": aid,
        "topic_id": tid,
        "title": a_title,
        "body": a_body,
        "hashtags": a_tags,
        "image_urls": urls,
        "deliverable": {
            "title": a_title,
            "clean_body": a_body,
            "word_count": len(a_body),
            "hashtags": a_tags,
            "code_blocks": [],
        },
    })
    summary = (
        f"已完成今日全流程自动化创作！\n\n"
        f"## {a_title}\n\n"
        f"- **选中选题**：{t_title}（综合评分 {t_score}）\n"
        f"- **正文摘要**：{a_body[:160]}...\n"
        f"- **视觉产物**：已生成 {len(urls)} 张 `1080×1440` 小红书竖版图文，可在右侧「交付产物」面板直接预览、导出 ZIP 或一键前往发布工作台。"
    )
    text_parts.append(summary)
    yield {"type": "text", "delta": summary}
    yield {"type": "done"}
