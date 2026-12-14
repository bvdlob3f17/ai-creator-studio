"""Multimodal RAG + LLM Customer Service Reply Engine with Confidence Guard & Human Handoff."""
from __future__ import annotations
import logging
import time
from pathlib import Path
from typing import Any

from backend.core.config import DATA_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import CsChannel, CsConversation, CsMessage, KnowledgeBase
from backend.providers import llm_provider as llm
from backend.services.customer_service.channels import DEFAULT_HANDOFF_KEYWORDS
from backend.services.knowledge.retriever import search_knowledge
from backend.services.tools.hub import get_active_extensions_context
from backend.services.viral.media_extractor import extract_image_text, extract_video_content

log = logging.getLogger("cs.engine")


def _extract_customer_attachment_text(attachment_paths: list[str] | None) -> tuple[str, list[dict]]:
    """Extract OCR / speech context from customer-sent images or videos."""
    if not attachment_paths:
        return "", []

    notes: list[str] = []
    media_items: list[dict] = []
    for raw_p in attachment_paths[:3]:
        p = Path(raw_p)
        if not p.is_absolute():
            # Handle /media/... URLs
            if raw_p.startswith("/media/"):
                p = DATA_DIR / raw_p[len("/media/") :]
            else:
                p = DATA_DIR / raw_p
        if not p.exists():
            continue
        ext = p.suffix.lower()
        rel_url = "/media/" + p.resolve().relative_to(DATA_DIR.resolve()).as_posix()
        if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            txt, method = extract_image_text(p, prefer_ocr=True)
            if txt:
                notes.append(f"[客户图片识别({method})]: {txt[:320]}")
            media_items.append({"type": "image", "url": rel_url, "thumb_url": rel_url})
        elif ext in (".mp4", ".mov", ".mkv", ".webm"):
            out_dir = p.parent / f"cs_vid_{p.stem}"
            out_dir.mkdir(parents=True, exist_ok=True)
            res = extract_video_content(p, out_dir)
            combined = (res.get("transcript") or "") + " " + (res.get("timeline_text") or "")
            if combined.strip():
                notes.append(f"[客户视频识别]: {combined.strip()[:360]}")
            media_items.append({"type": "video", "url": rel_url, "thumb_url": ""})
    return "\n".join(notes), media_items


def _resolve_kb_ids(platform: str, explicit_kb_ids: list[int] | None) -> tuple[list[int], float, list[str]]:
    with session_scope() as db:
        ch = db.query(CsChannel).filter(CsChannel.platform == platform).first()
        threshold = ch.confidence_threshold if ch else 0.20
        handoff_kws = list(ch.handoff_keywords_json or DEFAULT_HANDOFF_KEYWORDS) if ch else list(DEFAULT_HANDOFF_KEYWORDS)
        kb_ids = list(explicit_kb_ids or [])
        if not kb_ids and ch and ch.kb_ids_json:
            kb_ids = [int(x) for x in ch.kb_ids_json]
        if not kb_ids:
            kb_ids = [r[0] for r in db.query(KnowledgeBase.id).filter(KnowledgeBase.attach_to_cs == True).all()]  # noqa: E712
        return kb_ids, float(threshold), handoff_kws


def _deterministic_kb_reply(hits: list[dict], customer_query: str) -> str:
    top = hits[0]
    lines = [f"您好！根据官方资料《{top['doc_title']}》，为您整理如下解答：\n", top["content"].strip()]
    if len(hits) > 1 and hits[1]["score"] >= 0.20:
        lines.append(f"\n补充参考（《{hits[1]['doc_title']}》）：{hits[1]['content'].strip()[:200]}")
    media_refs = [h for h in hits if h.get("media_url") and h.get("modality") in ("image", "video")]
    if media_refs:
        lines.append("\n已为您附上相关的图文/视频演示说明，请查看下方卡片。")
    return "\n".join(lines)


def _llm_grounded_reply(
    customer_query: str,
    hits: list[dict],
    ext_ctx: str,
    history: list[dict],
    fallback: str,
) -> str:
    if not llm.llm_available():
        return fallback
    kb_context = "\n\n".join(
        f"[资料{i+1} | 《{h['doc_title']}》 | 模态:{h['modality']} | 相关度:{h['score']:.2f}]\n{h['content']}"
        for i, h in enumerate(hits)
    )
    sys_prompt = (
        "你是全渠道多模态智能客服助手。请严格依据下面检索到的【企业知识库资料】回答客户问题：\n"
        "1. 严禁编造知识库中不存在的价格、发货时间、参数或售后承诺。\n"
        "2. 语气温和专业、简洁直接（180字以内）；若检索到了图片/视频资料，提示客户查看附带的图文或视频卡片。\n"
        "3. 如果资料不足以回答，明确说明并建议转接人工客服。\n"
        f"{ext_ctx}\n\n"
        f"【企业知识库资料】\n{kb_context}"
    )
    msgs = [{"role": "system", "content": sys_prompt}]
    for h in history[-4:]:
        role = "user" if h.get("role") == "customer" else "assistant"
        if h.get("content"):
            msgs.append({"role": role, "content": str(h["content"])[:300]})
    msgs.append({"role": "user", "content": customer_query})
    try:
        out = (llm.chat(msgs, temperature=0.25, max_tokens=420, timeout=10, disable_thinking=True) or "").strip()
        if len(out) >= 12:
            return out
    except Exception as exc:
        log.debug("CS LLM fallback used: %s", redact(str(exc)))
    return fallback


def reply_customer(
    message: str,
    conversation_id: int | None = None,
    platform: str = "web_sandbox",
    external_user_id: str = "",
    customer_name: str = "访客用户",
    kb_ids: list[int] | None = None,
    attachment_paths: list[str] | None = None,
    use_llm: bool = True,
    persist: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_msg = (message or "").strip()
    attach_text, customer_media = _extract_customer_attachment_text(attachment_paths)
    combined_query = f"{raw_msg}\n{attach_text}".strip()

    resolved_kbs, threshold, handoff_kws = _resolve_kb_ids(platform, kb_ids)
    explicit_handoff = any(kw in combined_query for kw in handoff_kws)

    hits = search_knowledge(combined_query, kb_ids=resolved_kbs or None, top_k=4) if combined_query else []
    top_score = hits[0]["score"] if hits else 0.0

    handoff_triggered = explicit_handoff or (not hits) or (top_score < threshold)

    media_cards: list[dict] = []
    citations: list[dict] = []
    if hits and not explicit_handoff:
        seen_urls: set[str] = set()
        for h in hits:
            citations.append({
                "doc_id": h["doc_id"],
                "doc_title": h["doc_title"],
                "modality": h["modality"],
                "score": h["score"],
                "snippet": h["content"][:140],
                "media_url": h.get("media_url", ""),
                "thumb_url": h.get("thumb_url", ""),
                "timestamp_label": h.get("timestamp_label", ""),
            })
            murl = h.get("media_url", "")
            if murl and h["modality"] in ("image", "video") and murl not in seen_urls and h["score"] >= max(0.16, top_score * 0.55):
                seen_urls.add(murl)
                media_cards.append({
                    "type": h["modality"],
                    "url": murl,
                    "thumb_url": h.get("thumb_url") or murl,
                    "caption": f"{h['doc_title']}" + (f" ({h['timestamp_label']})" if h.get("timestamp_label") else ""),
                })

    if explicit_handoff:
        reply_text = "已收到您的诉求，当前已为您升级转接【人工专属客服】，人工客服将在第一时间核实并跟进处理，请您稍候。"
    elif not hits or top_score < threshold:
        reply_text = (
            "抱歉，我在当前已绑定的企业知识库中暂未检索到足够确切的官方依据，不敢随意为您承诺。"
            "我已为您标记【转人工客服】协助核实，您也可以补充更具体的商品型号或问题截图。"
        )
    else:
        ext_ctx = get_active_extensions_context("cs")
        fallback = _deterministic_kb_reply(hits, combined_query)
        history_msgs: list[dict] = []
        if persist and conversation_id:
            with session_scope() as db:
                prev = (
                    db.query(CsMessage)
                    .filter(CsMessage.conversation_id == conversation_id)
                    .order_by(CsMessage.id.desc())
                    .limit(6)
                    .all()
                )
                history_msgs = [{"role": m.role, "content": m.content} for m in reversed(prev)]
        reply_text = _llm_grounded_reply(combined_query, hits, ext_ctx, history_msgs, fallback) if use_llm else fallback

    latency_ms = int((time.perf_counter() - t0) * 1000)

    conv_id = conversation_id
    if persist:
        with session_scope() as db:
            conv = db.get(CsConversation, conv_id) if conv_id else None
            if not conv:
                conv = CsConversation(
                    platform=platform,
                    external_user_id=external_user_id,
                    customer_name=customer_name,
                    status="handoff_human" if handoff_triggered else "ai_active",
                    kb_ids_json=resolved_kbs,
                )
                db.add(conv)
                db.flush()
            conv_id = conv.id
            conv.last_message = raw_msg[:200] or "[多媒体消息]"
            conv.last_confidence = float(top_score)
            if handoff_triggered:
                conv.status = "handoff_human"

            db.add(
                CsMessage(
                    conversation_id=conv.id,
                    role="customer",
                    content=raw_msg + (f"\n{attach_text}" if attach_text else ""),
                    media_type="mixed" if customer_media else "text",
                    media_urls_json=customer_media,
                    confidence=1.0,
                )
            )
            db.add(
                CsMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content=reply_text,
                    media_type="mixed" if media_cards else "text",
                    media_urls_json=media_cards,
                    citations_json=citations,
                    confidence=float(top_score),
                    latency_ms=latency_ms,
                    handoff_triggered=handoff_triggered,
                )
            )

    return {
        "conversation_id": conv_id,
        "platform": platform,
        "reply": reply_text,
        "media_cards": media_cards,
        "citations": citations,
        "confidence": round(float(top_score), 4),
        "handoff_triggered": handoff_triggered,
        "latency_ms": latency_ms,
    }
