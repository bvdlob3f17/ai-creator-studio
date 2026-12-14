"""Extensible Omnichannel Adapters for Xiaohongshu, Douyin, Xianyu, WeChat & Generic Webhooks."""
from __future__ import annotations
from typing import Any

from sqlalchemy.orm import Session

from backend.models.tables import CsChannel

DEFAULT_HANDOFF_KEYWORDS = ["转人工", "人工客服", "投诉", "工商", "12315", "起诉", "退款纠纷", "假货"]

DEFAULT_CHANNELS: list[dict[str, Any]] = [
    {
        "platform": "xiaohongshu",
        "name": "小红书私信 / 店铺客服",
        "enabled": True,
        "auto_reply": True,
        "confidence_threshold": 0.20,
        "config": {"account_name": "小红书主理人账号", "mode": "webhook_or_rpa", "reply_media": True},
    },
    {
        "platform": "douyin",
        "name": "抖音小店 / 私信客服",
        "enabled": True,
        "auto_reply": True,
        "confidence_threshold": 0.20,
        "config": {"app_key": "", "shop_id": "", "reply_media": True},
    },
    {
        "platform": "xianyu",
        "name": "闲鱼智能客服管家",
        "enabled": True,
        "auto_reply": True,
        "confidence_threshold": 0.20,
        "config": {"seller_nick": "", "auto_quote_price": True, "reply_media": True},
    },
    {
        "platform": "wechat",
        "name": "微信公众号 / 企微客服",
        "enabled": True,
        "auto_reply": True,
        "confidence_threshold": 0.20,
        "config": {"app_id": "", "token": "", "reply_media": True},
    },
    {
        "platform": "webhook",
        "name": "自定义通用 Webhook / H5",
        "enabled": True,
        "auto_reply": True,
        "confidence_threshold": 0.18,
        "config": {"secret": "", "callback_url": ""},
    },
]


def ensure_default_channels(db: Session) -> None:
    existing = {c.platform for c in db.query(CsChannel).all()}
    for ch in DEFAULT_CHANNELS:
        if ch["platform"] in existing:
            continue
        db.add(
            CsChannel(
                platform=ch["platform"],
                name=ch["name"],
                enabled=ch["enabled"],
                auto_reply=ch["auto_reply"],
                confidence_threshold=ch["confidence_threshold"],
                kb_ids_json=[],
                config_json=ch["config"],
                handoff_keywords_json=list(DEFAULT_HANDOFF_KEYWORDS),
            )
        )
    db.flush()


def normalize_inbound_payload(platform: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize Xiaohongshu / Douyin / Xianyu / WeChat / Webhook payloads into a unified message."""
    p = (platform or "webhook").lower()
    user_id = str(
        payload.get("external_user_id")
        or payload.get("sender_id")
        or payload.get("buyer_id")
        or payload.get("open_id")
        or payload.get("FromUserName")
        or "guest_01"
    )
    customer_name = str(
        payload.get("customer_name")
        or payload.get("nickname")
        or payload.get("buyer_nick")
        or f"{p}_用户_{user_id[-4:]}"
    )
    text = str(
        payload.get("message")
        or payload.get("content")
        or payload.get("text")
        or payload.get("Content")
        or ""
    ).strip()
    media_urls = list(payload.get("media_urls") or [])
    if payload.get("image_url"):
        media_urls.append(str(payload["image_url"]))
    if payload.get("video_url"):
        media_urls.append(str(payload["video_url"]))
    return {
        "platform": p,
        "external_user_id": user_id,
        "customer_name": customer_name,
        "message": text,
        "media_urls": media_urls,
    }


def format_outbound_payload(platform: str, reply_data: dict[str, Any]) -> dict[str, Any]:
    """Format assistant multimodal reply for downstream platform delivery."""
    p = (platform or "webhook").lower()
    media_cards = reply_data.get("media_cards") or []
    return {
        "platform": p,
        "msg_type": "mixed" if media_cards else "text",
        "text": reply_data.get("reply", ""),
        "attachments": [
            {"type": m.get("type", "image"), "url": m.get("url", ""), "thumb_url": m.get("thumb_url", "")}
            for m in media_cards
        ],
        "handoff_human": bool(reply_data.get("handoff_triggered")),
        "confidence": reply_data.get("confidence", 0.0),
    }
