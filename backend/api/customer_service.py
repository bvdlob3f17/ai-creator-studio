"""API router for Omnichannel Multimodal Customer Service & Evaluation Center."""
from __future__ import annotations
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.core.config import ASSETS_DIR, DATA_DIR, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import CsChannel, CsConversation, CsEvalRun, CsMessage, ModelConfig
from backend.providers import cli_agent as cli, llm_provider as llm
from backend.services.customer_service import channels, engine, evaluator

router = APIRouter(prefix="/api/cs", tags=["customer-service"])


def _chan_dict(c: CsChannel) -> dict:
    return {
        "id": c.id,
        "platform": c.platform,
        "name": c.name,
        "enabled": bool(c.enabled),
        "auto_reply": bool(c.auto_reply),
        "confidence_threshold": c.confidence_threshold,
        "kb_ids": c.kb_ids_json or [],
        "config": c.config_json or {},
        "handoff_keywords": c.handoff_keywords_json or [],
        "webhook_url": f"/api/cs/channels/{c.platform}/webhook",
        "updated_at": to_bj_iso(c.updated_at),
    }


def _conv_dict(c: CsConversation) -> dict:
    return {
        "id": c.id,
        "platform": c.platform,
        "external_user_id": c.external_user_id,
        "customer_name": c.customer_name,
        "status": c.status,
        "last_message": c.last_message,
        "last_confidence": c.last_confidence,
        "kb_ids": c.kb_ids_json or [],
        "created_at": to_bj_iso(c.created_at),
        "updated_at": to_bj_iso(c.updated_at),
    }


def _msg_dict(m: CsMessage) -> dict:
    return {
        "id": m.id,
        "conversation_id": m.conversation_id,
        "role": m.role,
        "content": m.content,
        "media_type": m.media_type,
        "media_urls": m.media_urls_json or [],
        "citations": m.citations_json or [],
        "confidence": m.confidence,
        "latency_ms": m.latency_ms,
        "handoff_triggered": bool(m.handoff_triggered),
        "llm_model": m.llm_model,
        "reply_source": m.reply_source,
        "intent": m.intent,
        "created_at": to_bj_iso(m.created_at),
    }


@router.get("/llm-models")
def list_cs_llm_models(db: Session = Depends(get_db)):
    rows = db.query(ModelConfig).filter_by(kind="llm", enabled=True).order_by(ModelConfig.is_default.desc(), ModelConfig.id.asc()).all()
    items = []
    for c in rows:
        avail = bool(cli.find_cli(c.provider, c.base_url or "")) if c.provider in llm.CLI_PROVIDERS else bool(llm.resolve_key(c))
        items.append({
            "id": c.id,
            "name": c.name,
            "provider": c.provider,
            "model": c.model or c.provider,
            "is_default": bool(c.is_default),
            "available": avail,
        })
    default_item = next((x for x in items if x["is_default"] and x["available"]), None) or next((x for x in items if x["available"]), None)
    return {
        "llm_available": bool(default_item),
        "default_model_id": default_item["id"] if default_item else None,
        "default_model_name": f"{default_item['name']} ({default_item['model']})" if default_item else "",
        "items": items,
    }


@router.post("/seed-demo-kb")
def seed_demo_kb():
    return evaluator.ensure_demo_multimodal_kb()


@router.get("/channels")
def list_channels(db: Session = Depends(get_db)):
    channels.ensure_default_channels(db)
    db.commit()
    rows = db.query(CsChannel).order_by(CsChannel.id.asc()).all()
    return {"items": [_chan_dict(r) for r in rows]}


class ChannelPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    auto_reply: bool | None = None
    confidence_threshold: float | None = None
    kb_ids: list[int] | None = None
    config: dict | None = None
    handoff_keywords: list[str] | None = None


@router.patch("/channels/{platform}")
def patch_channel(platform: str, req: ChannelPatch, db: Session = Depends(get_db)):
    channels.ensure_default_channels(db)
    ch = db.query(CsChannel).filter(CsChannel.platform == platform).first()
    if not ch:
        raise HTTPException(404, "渠道不存在")
    data = req.model_dump(exclude_unset=True)
    if "kb_ids" in data:
        ch.kb_ids_json = data.pop("kb_ids")
    if "config" in data:
        ch.config_json = data.pop("config")
    if "handoff_keywords" in data:
        ch.handoff_keywords_json = data.pop("handoff_keywords")
    for k, v in data.items():
        setattr(ch, k, v)
    db.commit()
    db.refresh(ch)
    return _chan_dict(ch)


@router.post("/channels/{platform}/webhook")
def channel_webhook(platform: str, payload: dict, db: Session = Depends(get_db)):
    channels.ensure_default_channels(db)
    db.commit()
    norm = channels.normalize_inbound_payload(platform, payload)
    if not norm["message"] and not norm["media_urls"]:
        raise HTTPException(422, "入站消息内容为空")
    reply_res = engine.reply_customer(
        message=norm["message"],
        platform=norm["platform"],
        external_user_id=norm["external_user_id"],
        customer_name=norm["customer_name"],
        attachment_paths=norm["media_urls"],
        use_llm=True,
        persist=True,
    )
    return {
        "ok": True,
        "conversation_id": reply_res["conversation_id"],
        "outbound": channels.format_outbound_payload(platform, reply_res),
        "detail": reply_res,
    }


@router.get("/conversations")
def list_conversations(platform: str = "", db: Session = Depends(get_db)):
    q = db.query(CsConversation)
    if platform and platform != "all":
        q = q.filter(CsConversation.platform == platform)
    rows = q.order_by(CsConversation.updated_at.desc(), CsConversation.id.desc()).limit(60).all()
    return {"items": [_conv_dict(r) for r in rows]}


class ConvCreate(BaseModel):
    platform: str = "web_sandbox"
    customer_name: str = "测试客户"
    kb_ids: list[int] = Field(default_factory=list)


@router.post("/conversations")
def create_conversation(req: ConvCreate, db: Session = Depends(get_db)):
    c = CsConversation(
        platform=req.platform,
        customer_name=req.customer_name or "访客用户",
        kb_ids_json=req.kb_ids,
        status="ai_active",
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _conv_dict(c)


class ConvPatch(BaseModel):
    status: str | None = None
    kb_ids: list[int] | None = None


@router.patch("/conversations/{cid}")
def patch_conversation(cid: int, req: ConvPatch, db: Session = Depends(get_db)):
    c = db.get(CsConversation, cid)
    if not c:
        raise HTTPException(404, "会话不存在")
    if req.status is not None:
        c.status = req.status
    if req.kb_ids is not None:
        c.kb_ids_json = req.kb_ids
    db.commit()
    db.refresh(c)
    return _conv_dict(c)


@router.get("/conversations/{cid}/messages")
def list_messages(cid: int, db: Session = Depends(get_db)):
    rows = db.query(CsMessage).filter(CsMessage.conversation_id == cid).order_by(CsMessage.id.asc()).all()
    return {"items": [_msg_dict(r) for r in rows]}


@router.post("/upload-media")
async def upload_customer_media(file: UploadFile = File(...)):
    data = await file.read()
    if not data:
        raise HTTPException(422, "文件为空")
    ext = Path(file.filename or "upload.png").suffix.lower() or ".png"
    dest_dir = ASSETS_DIR / "cs" / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex[:12]}{ext}"
    dest.write_bytes(data)
    rel = dest.resolve().relative_to(DATA_DIR.resolve()).as_posix()
    return {"url": f"/media/{rel}", "filename": file.filename}


class CsChatReq(BaseModel):
    message: str = ""
    conversation_id: int | None = None
    platform: str = "web_sandbox"
    customer_name: str = "访客用户"
    kb_ids: list[int] = Field(default_factory=list)
    attachment_urls: list[str] = Field(default_factory=list)
    llm_config_id: int | None = None
    use_llm: bool = True


@router.post("/chat")
def cs_chat(req: CsChatReq):
    if not req.message.strip() and not req.attachment_urls:
        raise HTTPException(422, "请输入客户消息或上传图片/视频")
    return engine.reply_customer(
        message=req.message,
        conversation_id=req.conversation_id,
        platform=req.platform,
        customer_name=req.customer_name,
        kb_ids=req.kb_ids or None,
        attachment_paths=req.attachment_urls or None,
        llm_config_id=req.llm_config_id,
        use_llm=req.use_llm,
        persist=True,
    )


@router.get("/eval/runs")
def list_eval_runs(db: Session = Depends(get_db)):
    rows = db.query(CsEvalRun).order_by(CsEvalRun.id.desc()).limit(20).all()
    return {
        "items": [
            {
                "id": r.id,
                "name": r.name,
                "kb_id": r.kb_id,
                "total_cases": r.total_cases,
                "overall_score": r.overall_score,
                "recall_at_k": r.recall_at_k,
                "mrr": r.mrr,
                "multimodal_hit_rate": r.multimodal_hit_rate,
                "keyword_accuracy": r.keyword_accuracy,
                "refusal_accuracy": r.refusal_accuracy,
                "p50_ms": r.p50_ms,
                "p95_ms": r.p95_ms,
                "results": r.results_json or [],
                "created_at": to_bj_iso(r.created_at),
            }
            for r in rows
        ]
    }


@router.post("/eval/run")
def run_eval():
    return evaluator.run_multimodal_benchmark(cleanup_kb=False)
