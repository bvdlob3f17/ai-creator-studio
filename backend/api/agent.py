from __future__ import annotations
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.config import ROOT, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import AgentSession, AgentMessage, Article, WechatArticle
from backend.providers import cli_agent as cli
from backend.services.agent import orchestrator as orch
from backend.services.writing import writer

router = APIRouter(prefix="/api/agent", tags=["agent"])


def _sess_dict(s: AgentSession, meta: dict | None = None) -> dict:
    d = {
        "id": s.id,
        "title": s.title,
        "engine": s.engine,
        "cli_session_id": s.cli_session_id,
        "workspace_dir": s.workspace_dir or str(ROOT),
        "permission_mode": s.permission_mode,
        "status": s.status,
        "created_at": to_bj_iso(s.created_at),
        "updated_at": to_bj_iso(s.updated_at),
    }
    if meta is not None:
        d.update(meta)
    return d


def _msg_dict(m: AgentMessage) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "events": m.events or [],
        "artifacts": m.artifacts or {},
        "engine": m.engine,
        "duration_ms": m.duration_ms,
        "status": m.status,
        "created_at": to_bj_iso(m.created_at),
    }


def _pick_default_engine(clis: list[dict] | None = None) -> str:
    from backend.providers import llm_provider as llm
    items = clis if clis is not None else cli.detect_cli_engines()
    ready = next((c["provider"] for c in items if c.get("ready")), None)
    if ready:
        return ready
    if llm.llm_available():
        return "http_llm"
    avail = next((c["provider"] for c in items if c.get("available")), None)
    return avail or "http_llm"


@router.get("/engines")
def engines():
    from backend.providers import llm_provider as llm
    clis = cli.detect_cli_engines()
    http_cfg = llm.get_config("llm")
    return {
        "cli_engines": clis,
        "http_llm": {"name": http_cfg["name"], "available": llm.llm_available()} if http_cfg else None,
        "default_engine": _pick_default_engine(clis),
    }


@router.get("/sessions")
def list_sessions(q: str = "", status: str = "", db: Session = Depends(get_db)):
    query = db.query(AgentSession)
    qn = (q or "").strip()
    if qn:
        query = query.filter(AgentSession.title.ilike(f"%{qn}%"))
    rows = query.order_by(AgentSession.updated_at.desc(), AgentSession.id.desc()).limit(60).all()
    if not rows:
        return []

    sids = [s.id for s in rows]
    msgs = (
        db.query(AgentMessage)
        .filter(AgentMessage.session_id.in_(sids))
        .order_by(AgentMessage.id.asc())
        .all()
    )
    agg: dict[int, dict] = {
        sid: {"message_count": 0, "has_artifacts": False, "last_duration_ms": 0, "last_preview": ""}
        for sid in sids
    }
    for m in msgs:
        info = agg.get(m.session_id)
        if not info:
            continue
        info["message_count"] += 1
        art = m.artifacts or {}
        if art.get("article_id") or art.get("image_urls") or art.get("deliverable"):
            info["has_artifacts"] = True
        if m.duration_ms:
            info["last_duration_ms"] = m.duration_ms
        if m.content:
            info["last_preview"] = (m.content or "").replace("\n", " ").strip()[:60]

    out = [_sess_dict(s, agg.get(s.id)) for s in rows]
    st = (status or "").strip().lower()
    if st == "artifacts":
        out = [d for d in out if d.get("has_artifacts")]
    elif st in ("running", "idle", "done", "error"):
        out = [d for d in out if d.get("status") == st]
    return out


class SessionCreate(BaseModel):
    title: str = "新建 Agent 任务"
    engine: str | None = None
    workspace_dir: str = ""
    permission_mode: str = "safe_readonly"


@router.post("/sessions")
def create_session(req: SessionCreate, db: Session = Depends(get_db)):
    eng = req.engine or _pick_default_engine()
    s = AgentSession(title=req.title or "新建 Agent 任务", engine=eng, workspace_dir=req.workspace_dir or str(ROOT), permission_mode=req.permission_mode)
    db.add(s)
    db.commit()
    return _sess_dict(s, {"message_count": 0, "has_artifacts": False, "last_duration_ms": 0, "last_preview": ""})


@router.get("/sessions/{sid}")
def get_session(sid: int, db: Session = Depends(get_db)):
    s = db.get(AgentSession, sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    msgs = db.query(AgentMessage).filter_by(session_id=sid).order_by(AgentMessage.id).all()
    return {**_sess_dict(s), "messages": [_msg_dict(m) for m in msgs]}


class SessionPatch(BaseModel):
    title: str | None = None
    engine: str | None = None
    workspace_dir: str | None = None
    permission_mode: str | None = None


@router.patch("/sessions/{sid}")
def patch_session(sid: int, req: SessionPatch, db: Session = Depends(get_db)):
    s = db.get(AgentSession, sid)
    if not s:
        raise HTTPException(404)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    return _sess_dict(s)


@router.delete("/sessions/{sid}")
def delete_session(sid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除会话需要用户确认 (confirm=true)")
    s = db.get(AgentSession, sid)
    if not s:
        raise HTTPException(404)
    cli.stop_session(f"agent-{sid}")
    db.delete(s)
    db.commit()
    return {"ok": True}


class ChatReq(BaseModel):
    prompt: str
    playbook: str = ""
    include_intel: bool = True


@router.post("/sessions/{sid}/chat")
def chat_stream(sid: int, req: ChatReq):
    if not req.prompt.strip():
        raise HTTPException(422, "请输入任务指令")

    def gen():
        for ev in orch.stream_turn(sid, req.prompt.strip(), playbook=req.playbook, include_intel=req.include_intel):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/sessions/{sid}/stop")
def stop_chat(sid: int):
    stopped = cli.stop_session(f"agent-{sid}")
    return {"stopped": stopped}


class ImportReq(BaseModel):
    message_id: int


@router.post("/sessions/{sid}/import-to-article")
def import_to_article(sid: int, req: ImportReq, db: Session = Depends(get_db)):
    m = db.get(AgentMessage, req.message_id)
    if not m or m.session_id != sid:
        raise HTTPException(404, "消息不存在")
    deliv = (m.artifacts or {}).get("deliverable") or {}
    body = deliv.get("clean_body") or m.content or ""
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    title = (deliv.get("title") or (lines[0].lstrip("#* ") if lines else "Agent 创作草稿"))[:20]
    tags = deliv.get("hashtags") or ["AI", "人工智能"]
    a = Article(title=title, body=body, sections={"core": body}, hashtags=tags, style="tech_deep_dive", gen_mode=m.engine or "agent")
    db.add(a)
    db.flush()
    writer.add_version(db, a, "从 AI 智能体工作台导入")
    db.commit()
    return {"article_id": a.id}


@router.post("/sessions/{sid}/import-to-wechat")
def import_to_wechat(sid: int, req: ImportReq, db: Session = Depends(get_db)):
    m = db.get(AgentMessage, req.message_id)
    if not m or m.session_id != sid:
        raise HTTPException(404, "消息不存在")
    deliv = (m.artifacts or {}).get("deliverable") or {}
    body = deliv.get("clean_body") or m.content or ""
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    title = (deliv.get("title") or (lines[0].lstrip("#* ") if lines else "Agent 公众号草稿"))[:64]
    digest = body.replace("#", "").replace("*", "").replace("\n", " ").strip()[:110]
    w = WechatArticle(
        title=title,
        digest=digest,
        markdown_body=body,
        style="deep_analysis",
        theme="tech_blue",
        gen_mode=m.engine or "agent",
    )
    db.add(w)
    db.commit()
    return {"wechat_id": w.id}
