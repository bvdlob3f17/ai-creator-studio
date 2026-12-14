"""Multimodal RAG + Real LLM Customer Service Engine with Intent Routing & Multi-Bubble Dispatch."""
from __future__ import annotations
import logging
import re
import time
from pathlib import Path
from typing import Any

from backend.core.config import DATA_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import (
    AppSetting,
    CsChannel,
    CsConversation,
    CsMessage,
    KnowledgeBase,
    KnowledgeDocument,
)
from backend.providers import llm_provider as llm
from backend.services.customer_service.channels import DEFAULT_HANDOFF_KEYWORDS
from backend.services.knowledge.pipeline import media_rel_url, tokenize_for_embedding
from backend.services.knowledge.retriever import search_knowledge
from backend.services.tools.hub import get_active_extensions_context
from backend.services.viral.media_extractor import extract_image_text, extract_video_content

log = logging.getLogger("cs.engine")

_GREETING_EXACT = {
    "你好", "您好", "hi", "hello", "hey", "在吗", "在不在", "有人吗", "哈喽",
    "你好呀", "早上好", "下午好", "晚上好", "你是谁", "你是", "你是哪位",
    "你能做什么", "你可以做什么", "怎么称呼", "谢谢", "感谢", "多谢", "拜拜", "再见",
}
_GREETING_PREFIXES = ("你好", "您好", "在吗", "你是谁", "你是", "请问你是", "hello", "hi ")


def _is_greeting_or_chitchat(text: str) -> bool:
    clean = re.sub(r"[！!？?。.,，\s]+", "", (text or "").lower())
    if not clean:
        return False
    if clean in _GREETING_EXACT:
        return True
    if len(clean) <= 10 and any(clean.startswith(p.strip()) for p in _GREETING_PREFIXES):
        return True
    return False


def _extract_customer_attachment_text(attachment_paths: list[str] | None) -> tuple[str, list[dict]]:
    """Extract OCR / speech context from customer-sent images or videos."""
    if not attachment_paths:
        return "", []

    notes: list[str] = []
    media_items: list[dict] = []
    for raw_p in attachment_paths[:3]:
        p = Path(raw_p)
        if not p.is_absolute():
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
        kb_ids = [int(x) for x in (explicit_kb_ids or [])]
        if not kb_ids and ch and ch.kb_ids_json:
            kb_ids = [int(x) for x in ch.kb_ids_json]
        if not kb_ids:
            kb_ids = [
                r[0]
                for r in db.query(KnowledgeBase.id)
                .filter(KnowledgeBase.attach_to_cs == True, KnowledgeBase.chunk_count > 0)  # noqa: E712
                .all()
            ]
        if not kb_ids:
            # Fallback to any non-empty user KB so newly created KBs work immediately
            kb_ids = [
                r[0]
                for r in db.query(KnowledgeBase.id)
                .filter(KnowledgeBase.chunk_count > 0, KnowledgeBase.name != "__CS_MULTIMODAL_EVAL_BENCHMARK__")
                .all()
            ]
        return kb_ids, float(threshold), handoff_kws


def _get_kb_overview(kb_ids: list[int]) -> tuple[str, list[str]]:
    with session_scope() as db:
        pers = (db.get(AppSetting, "persona").value if db.get(AppSetting, "persona") else {}) or {}
        brand = pers.get("name") or "AI Creator Studio 官方客服"
        if not kb_ids:
            return brand, []
        docs = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.kb_id.in_(kb_ids), KnowledgeDocument.status == "indexed")
            .order_by(KnowledgeDocument.id.desc())
            .limit(8)
            .all()
        )
        return brand, [f"{d.title}（{d.modality}）" for d in docs]


def _collect_kb_media_catalog(kb_ids: list[int], query: str) -> list[dict]:
    if not kb_ids:
        return []
    q_tokens = set(tokenize_for_embedding(query))
    with session_scope() as db:
        docs = (
            db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.kb_id.in_(kb_ids),
                KnowledgeDocument.status == "indexed",
                KnowledgeDocument.modality.in_(["image", "video"]),
                KnowledgeDocument.media_path != "",
            )
            .order_by(KnowledgeDocument.id.desc())
            .limit(10)
            .all()
        )
        catalog: list[dict] = []
        for idx, d in enumerate(docs, 1):
            m_url = media_rel_url(d.media_path)
            if not m_url:
                continue
            t_url = media_rel_url(d.thumb_path) or m_url
            corpus = f"{d.title} {d.cleaned_text[:300]}"
            d_tokens = set(tokenize_for_embedding(corpus))
            overlap = len(q_tokens & d_tokens) if q_tokens else 0
            catalog.append({
                "media_id": f"MEDIA_{idx}",
                "doc_id": d.id,
                "type": d.modality,
                "url": m_url,
                "thumb_url": t_url,
                "caption": d.title,
                "summary": (d.cleaned_text or "").replace("\n", " ").strip()[:160],
                "overlap": overlap,
            })
        catalog.sort(key=lambda x: x["overlap"], reverse=True)
        return catalog[:6]


def _resolve_llm_cfg(llm_config_id: int | None) -> dict | None:
    cfg = llm.get_config("llm", cfg_id=llm_config_id)
    if not cfg:
        return None
    if cfg["provider"] in llm.CLI_PROVIDERS:
        from backend.providers import cli_agent as cli
        return cfg if cli.find_cli(cfg["provider"], cfg.get("base_url", "")) else None
    if not cfg.get("key") or llm._auth_blocked(cfg["id"]):
        return None
    return cfg


def _model_label(cfg: dict | None) -> str:
    if not cfg:
        return ""
    m = cfg.get("model") or cfg.get("provider") or ""
    return f"{cfg.get('name', 'LLM')} ({m})" if m else cfg.get("name", "LLM")


def _llm_greeting_reply(
    query: str,
    kb_ids: list[int],
    cfg: dict | None,
    use_llm: bool,
) -> tuple[str, list[str], str, str]:
    brand, doc_titles = _get_kb_overview(kb_ids)
    topics_hint = "、".join(doc_titles[:4]) if doc_titles else "产品介绍、套餐价格、发货与售后服务"
    fallback_text = (
        f"您好！我是 **{brand}** 智能客服助手。很高兴为您服务！\n"
        f"我可以帮您解答：{topics_hint} 等问题，也支持直接发送商品图片或视频给我识别。\n"
        "请问有什么可以帮您？"
    )
    follow_ups = ["产品多少钱？有价格图吗", "发货和售后退换政策是什么？", "有操作教程视频吗？"]

    if not use_llm or not cfg:
        return fallback_text, follow_ups, "rag_kb_fallback", ""

    sys_prompt = (
        f"你是「{brand}」的金牌在线智能客服，正在通过聊天窗口接待客户。\n"
        f"当前知识库覆盖范围：{topics_hint}。\n"
        "要求：\n"
        "1. 热情礼貌、自然口语化回复客户的问候（80字以内），主动说明可以提供产品咨询、价格表图片或教程视频。\n"
        "2. 严禁虚构不存在的活动或价格。\n"
        "请输出 JSON：{\"reply_text\": \"...\", \"follow_ups\": [\"问题1\", \"问题2\"]}"
    )
    try:
        raw = llm.chat(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": query}],
            temperature=0.5,
            max_tokens=300,
            timeout=25,
            cfg=cfg,
            json_mode=True,
            disable_thinking=True,
        )
        try:
            obj = llm.extract_json(raw)
            txt = str(obj.get("reply_text") or "").strip() or fallback_text
            fups = [str(x).strip() for x in (obj.get("follow_ups") or follow_ups) if str(x).strip()][:3]
            return txt, fups, "llm_chat", _model_label(cfg)
        except Exception:
            clean = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S | re.I).strip()
            if len(clean) >= 8:
                return clean, follow_ups, "llm_chat", _model_label(cfg)
    except Exception as exc:
        log.warning("CS greeting LLM failed, using fallback: %s", redact(str(exc)))
    return fallback_text, follow_ups, "rag_kb_fallback", ""


def _deterministic_kb_reply(hits: list[dict], media_cards: list[dict]) -> str:
    top = hits[0]
    lines = [f"您好！根据官方资料《{top['doc_title']}》，为您整理如下解答：\n", top["content"].strip()]
    if len(hits) > 1 and hits[1]["score"] >= 0.20:
        lines.append(f"\n补充参考（《{hits[1]['doc_title']}》）：{hits[1]['content'].strip()[:200]}")
    if media_cards:
        lines.append("\n已为您附上相关的产品图文/视频资料，请查看下一条消息。")
    return "\n".join(lines)


def _llm_multimodal_rag_reply(
    query: str,
    hits: list[dict],
    media_catalog: list[dict],
    ext_ctx: str,
    history: list[dict],
    cfg: dict | None,
    use_llm: bool,
) -> tuple[str, list[dict], list[str], bool, str, str, str]:
    """Return (reply_text, chosen_media_cards, follow_ups, need_handoff, intent, reply_source, model_lbl)."""
    # Pre-select deterministic media cards from hits or high-overlap media catalog
    det_cards: list[dict] = []
    seen_urls: set[str] = set()
    top_score = hits[0]["score"] if hits else 0.0
    for h in hits:
        murl = h.get("media_url", "")
        if murl and h["modality"] in ("image", "video") and murl not in seen_urls and h["score"] >= max(0.15, top_score * 0.55):
            seen_urls.add(murl)
            det_cards.append({
                "type": h["modality"],
                "url": murl,
                "thumb_url": h.get("thumb_url") or murl,
                "caption": f"{h['doc_title']}" + (f" ({h['timestamp_label']})" if h.get("timestamp_label") else ""),
            })
    if not det_cards and media_catalog and media_catalog[0]["overlap"] >= 2:
        mc = media_catalog[0]
        det_cards.append({
            "type": mc["type"],
            "url": mc["url"],
            "thumb_url": mc["thumb_url"],
            "caption": mc["caption"],
        })

    fallback_text = _deterministic_kb_reply(hits, det_cards) if hits else ""
    if not use_llm or not cfg:
        return fallback_text, det_cards[:3], [], False, "product_qa", "rag_kb_fallback", ""

    kb_context = "\n\n".join(
        f"[资料{i+1} | 《{h['doc_title']}》 | 模态:{h['modality']} | 相关度:{h['score']:.2f}]\n{h['content']}"
        for i, h in enumerate(hits)
    ) or "（暂无高匹配文本分块）"

    media_ctx = "\n".join(
        f"- {m['media_id']} | 类型:{m['type']} | 标题:{m['caption']} | 摘要:{m['summary']}"
        for m in media_catalog
    ) or "（当前知识库暂无图片/视频附件）"

    sys_prompt = (
        "你是企业级全渠道多模态智能客服。请严格依据【知识库检索资料】与【知识库可发送媒体目录】回答客户：\n"
        "1. 严禁编造知识库中不存在的价格、发货时间、参数或售后承诺。\n"
        "2. 回复风格自然亲切、条理清晰（180字以内）。\n"
        "3. 当客户询问价格、海报、故障排查、教程视频或希望看图/视频时，务必在 `send_media_ids` 中填入最匹配的 `MEDIA_x` 编号（最多2个），并在 `reply_text` 中提示已为您发送对应图片/视频。\n"
        "4. 若【知识库检索资料】完全无法回答客户问题（如要求跨业务审计、金融投资或未收录商品），将 `need_handoff` 设为 true。\n"
        f"{ext_ctx}\n\n"
        f"【知识库检索资料】\n{kb_context}\n\n"
        f"【知识库可发送媒体目录】\n{media_ctx}\n\n"
        "请只输出一个合法 JSON 对象：\n"
        '{"intent": "product_qa|after_sales|out_of_scope", "reply_text": "...", "send_media_ids": ["MEDIA_1"], "follow_ups": ["...", "..."], "need_handoff": false}'
    )

    msgs = [{"role": "system", "content": sys_prompt}]
    for h in history[-4:]:
        role = "user" if h.get("role") == "customer" else "assistant"
        if h.get("content"):
            msgs.append({"role": role, "content": str(h["content"])[:280]})
    msgs.append({"role": "user", "content": query})

    try:
        raw = llm.chat(
            msgs,
            temperature=0.25,
            max_tokens=650,
            timeout=35,
            cfg=cfg,
            json_mode=True,
            disable_thinking=True,
        )
        try:
            obj = llm.extract_json(raw)
            reply_text = str(obj.get("reply_text") or "").strip() or fallback_text
            intent = str(obj.get("intent") or "product_qa")
            need_handoff = bool(obj.get("need_handoff", False))
            fups = [str(x).strip() for x in (obj.get("follow_ups") or []) if str(x).strip()][:3]

            chosen_cards: list[dict] = []
            media_map = {m["media_id"]: m for m in media_catalog}
            for mid in (obj.get("send_media_ids") or [])[:3]:
                m = media_map.get(str(mid).strip())
                if m and m["url"] not in {c["url"] for c in chosen_cards}:
                    chosen_cards.append({
                        "type": m["type"],
                        "url": m["url"],
                        "thumb_url": m["thumb_url"],
                        "caption": m["caption"],
                    })
            if not chosen_cards:
                chosen_cards = det_cards[:3]
            return reply_text, chosen_cards, fups, need_handoff, intent, "llm_rag", _model_label(cfg)
        except Exception:
            clean = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S | re.I).strip()
            if len(clean) >= 12:
                return clean, det_cards[:3], [], False, "product_qa", "llm_rag", _model_label(cfg)
    except Exception as exc:
        log.warning("CS RAG LLM failed, using deterministic fallback: %s", redact(str(exc)))

    return fallback_text, det_cards[:3], [], False, "product_qa", "rag_kb_fallback", ""


def reply_customer(
    message: str,
    conversation_id: int | None = None,
    platform: str = "web_sandbox",
    external_user_id: str = "",
    customer_name: str = "访客用户",
    kb_ids: list[int] | None = None,
    attachment_paths: list[str] | None = None,
    llm_config_id: int | None = None,
    use_llm: bool = True,
    persist: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_msg = (message or "").strip()
    attach_text, customer_media = _extract_customer_attachment_text(attachment_paths)
    combined_query = f"{raw_msg}\n{attach_text}".strip()

    resolved_kbs, threshold, handoff_kws = _resolve_kb_ids(platform, kb_ids)
    cfg = _resolve_llm_cfg(llm_config_id) if use_llm else None
    explicit_handoff = any(kw in combined_query for kw in handoff_kws)

    hits: list[dict] = []
    media_cards: list[dict] = []
    citations: list[dict] = []
    follow_ups: list[str] = []
    top_score = 0.0
    handoff_triggered = False
    intent = "product_qa"
    reply_source = "rag_kb_fallback"
    model_lbl = ""

    if explicit_handoff:
        handoff_triggered = True
        intent = "handoff"
        reply_source = "handoff"
        reply_text = "已收到您的诉求，当前已为您升级转接【人工专属客服】，人工客服将在第一时间核实并跟进处理，请您稍候。"
    elif not customer_media and _is_greeting_or_chitchat(raw_msg):
        intent = "greeting"
        top_score = 1.0
        reply_text, follow_ups, reply_source, model_lbl = _llm_greeting_reply(raw_msg, resolved_kbs, cfg, use_llm)
    else:
        hits = search_knowledge(combined_query, kb_ids=resolved_kbs or None, top_k=4) if combined_query else []
        top_score = hits[0]["score"] if hits else 0.0
        media_catalog = _collect_kb_media_catalog(resolved_kbs, combined_query)

        if not hits or top_score < threshold:
            handoff_triggered = True
            intent = "out_of_scope"
            reply_source = "handoff"
            reply_text = (
                "抱歉，我在当前已绑定的企业知识库中暂未检索到足够确切的官方依据，不敢随意为您承诺。"
                "我已为您标记【转人工客服】协助核实，您也可以补充更具体的商品型号或问题截图。"
            )
        else:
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
            ext_ctx = get_active_extensions_context("cs")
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

            reply_text, media_cards, follow_ups, llm_handoff, intent, reply_source, model_lbl = _llm_multimodal_rag_reply(
                combined_query, hits, media_catalog, ext_ctx, history_msgs, cfg, use_llm
            )
            if llm_handoff:
                handoff_triggered = True

    latency_ms = int((time.perf_counter() - t0) * 1000)

    dispatched_messages: list[dict] = []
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
            conv.status = "handoff_human" if handoff_triggered else "ai_active"

            db.add(
                CsMessage(
                    conversation_id=conv.id,
                    role="customer",
                    content=raw_msg + (f"\n{attach_text}" if attach_text else ""),
                    media_type="mixed" if customer_media else "text",
                    media_urls_json=customer_media,
                    confidence=1.0,
                    intent=intent,
                )
            )
            b1 = CsMessage(
                conversation_id=conv.id,
                role="assistant",
                content=reply_text,
                media_type="text",
                media_urls_json=[],
                citations_json=citations,
                confidence=float(top_score),
                latency_ms=latency_ms,
                handoff_triggered=handoff_triggered,
                llm_model=model_lbl,
                reply_source=reply_source,
                intent=intent,
            )
            db.add(b1)
            db.flush()
            dispatched_messages.append({"id": b1.id, "media_type": "text", "content": reply_text, "media_urls": []})

            for mc in media_cards[:3]:
                bm = CsMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content=mc.get("caption") or ("为您发送参考图片" if mc.get("type") == "image" else "为您发送演示视频"),
                    media_type=mc.get("type", "image"),
                    media_urls_json=[mc],
                    citations_json=[],
                    confidence=float(top_score),
                    latency_ms=0,
                    handoff_triggered=False,
                    llm_model=model_lbl,
                    reply_source="kb_media_dispatch",
                    intent=intent,
                )
                db.add(bm)
                db.flush()
                dispatched_messages.append({"id": bm.id, "media_type": bm.media_type, "content": bm.content, "media_urls": [mc]})

    return {
        "conversation_id": conv_id,
        "platform": platform,
        "reply": reply_text,
        "media_cards": media_cards,
        "citations": citations,
        "follow_ups": follow_ups,
        "confidence": round(float(top_score), 4),
        "handoff_triggered": handoff_triggered,
        "llm_model": model_lbl,
        "reply_source": reply_source,
        "intent": intent,
        "latency_ms": latency_ms,
        "messages": dispatched_messages,
    }
