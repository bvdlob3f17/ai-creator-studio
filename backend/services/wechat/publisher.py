"""WeChat Official Account (MP) Draft Box publisher & config management."""
from __future__ import annotations
import json
import re
import time
from pathlib import Path

import httpx

from backend.core.config import DATA_DIR, mask_secret, now_utc, redact
from backend.database.session import session_scope
from backend.models.tables import AppSetting, WechatArticle
from backend.services.wechat import cover as cover_svc, formatter

_TOKEN_CACHE: dict[str, tuple[str, float]] = {}  # app_id -> (access_token, expires_at_ts)


class WechatMPError(Exception):
    pass


def _translate_wx_err(errcode: int, errmsg: str) -> str:
    if errcode == 40164:
        ip_m = re.search(r"invalid ip\s+([0-9a-fA-F.:]+)", errmsg or "")
        ip_str = f"（当前出口 IP：{ip_m.group(1)}）" if ip_m else ""
        return (
            f"公众号 API IP 白名单拦截{ip_str}：请登录 mp.weixin.qq.com → 设置与开发 → 基本配置 → IP白名单 添加该 IP 后重试。"
        )
    if errcode in (40001, 40013, 40125):
        return f"AppID 或 AppSecret 不正确（errcode={errcode}），请核对『公众号 API 配置』。"
    if errcode == 48001:
        return "当前公众号暂无草稿箱接口权限（个人未认证订阅号受限，建议直接使用「一键复制微信富文本」粘贴到公众号后台）。"
    if errcode == 45009:
        return "公众号接口今日调用次数已达上限，请明日再试或使用「一键复制微信富文本」。"
    return f"微信接口返回错误 ({errcode}): {redact(errmsg or '')[:200]}"


def get_wechat_config(masked: bool = True) -> dict:
    with session_scope() as db:
        row = db.get(AppSetting, "wechat_mp")
        raw = dict(row.value) if (row and isinstance(row.value, dict)) else {}
    app_id = str(raw.get("app_id") or "").strip()
    app_secret = str(raw.get("app_secret") or "").strip()
    out = {
        "app_id": app_id,
        "default_author": str(raw.get("default_author") or "").strip(),
        "show_cover_pic": int(raw.get("show_cover_pic", 1)),
        "need_open_comment": int(raw.get("need_open_comment", 0)),
        "only_fans_can_comment": int(raw.get("only_fans_can_comment", 0)),
        "secret_configured": bool(app_secret),
        "secret_masked": mask_secret(app_secret),
    }
    if not masked:
        out["app_secret"] = app_secret
    return out


def save_wechat_config(data: dict) -> dict:
    with session_scope() as db:
        row = db.get(AppSetting, "wechat_mp")
        if not row:
            row = AppSetting(key="wechat_mp", value={})
            db.add(row)
        cur = dict(row.value) if isinstance(row.value, dict) else {}
        if "app_id" in data and data["app_id"] is not None:
            cur["app_id"] = str(data["app_id"]).strip()
        if data.get("clear_secret"):
            cur["app_secret"] = ""
        elif data.get("app_secret"):
            cur["app_secret"] = str(data["app_secret"]).strip()
        for k in ("default_author",):
            if k in data and data[k] is not None:
                cur[k] = str(data[k]).strip()[:16]
        for k in ("show_cover_pic", "need_open_comment", "only_fans_can_comment"):
            if k in data and data[k] is not None:
                cur[k] = 1 if int(data[k]) else 0
        row.value = cur
    _TOKEN_CACHE.clear()
    return get_wechat_config(masked=True)


def get_access_token(app_id: str, app_secret: str) -> str:
    if not app_id or not app_secret:
        raise WechatMPError("尚未配置公众号 AppID / AppSecret（可先点右上「公众号 API 配置」，或直接使用「一键复制微信富文本」）")
    cached = _TOKEN_CACHE.get(app_id)
    if cached and cached[1] > time.time() + 120:
        return cached[0]

    r = httpx.get(
        "https://api.weixin.qq.com/cgi-bin/token",
        params={"grant_type": "client_credential", "appid": app_id, "secret": app_secret},
        timeout=20,
    )
    r.raise_for_status()
    j = r.json()
    if "errcode" in j and j["errcode"]:
        raise WechatMPError(_translate_wx_err(int(j["errcode"]), j.get("errmsg", "")))
    tok = j.get("access_token")
    if not tok:
        raise WechatMPError("获取 access_token 失败：返回中缺少 access_token")
    expires_in = int(j.get("expires_in") or 7200)
    _TOKEN_CACHE[app_id] = (tok, time.time() + expires_in)
    return tok


def test_wechat_connection() -> tuple[bool, str]:
    cfg = get_wechat_config(masked=False)
    try:
        tok = get_access_token(cfg["app_id"], cfg["app_secret"])
        return True, f"公众号接口连通成功（已获取 access_token，前缀 {tok[:6]}...）"
    except Exception as e:
        return False, redact(str(e))


def _upload_permanent_thumb(access_token: str, img_path: Path) -> str:
    with img_path.open("rb") as f:
        r = httpx.post(
            "https://api.weixin.qq.com/cgi-bin/material/add_material",
            params={"access_token": access_token, "type": "image"},
            files={"media": (img_path.name, f, "image/png")},
            timeout=45,
        )
    r.raise_for_status()
    j = r.json()
    if j.get("errcode"):
        raise WechatMPError(_translate_wx_err(int(j["errcode"]), j.get("errmsg", "")))
    mid = j.get("media_id")
    if not mid:
        raise WechatMPError("上传封面图成功但未返回 media_id")
    return mid


def _upload_content_image(access_token: str, img_path: Path) -> str:
    with img_path.open("rb") as f:
        r = httpx.post(
            "https://api.weixin.qq.com/cgi-bin/media/uploadimg",
            params={"access_token": access_token},
            files={"media": (img_path.name, f, "image/png")},
            timeout=45,
        )
    r.raise_for_status()
    j = r.json()
    if j.get("errcode"):
        raise WechatMPError(_translate_wx_err(int(j["errcode"]), j.get("errmsg", "")))
    return j.get("url") or ""


def _resolve_local_media(src: str) -> Path | None:
    if not src.startswith("/media/"):
        return None
    rel = src[len("/media/"):].split("?", 1)[0]
    try:
        target = (DATA_DIR / rel).resolve()
        if DATA_DIR.resolve() in target.parents and target.is_file():
            return target
    except Exception:
        return None
    return None


def push_to_draft_box(wid: int) -> dict:
    cfg = get_wechat_config(masked=False)
    try:
        tok = get_access_token(cfg["app_id"], cfg["app_secret"])
        with session_scope() as db:
            wa = db.get(WechatArticle, wid)
            if not wa:
                raise WechatMPError("公众号文章不存在")
            title = (wa.title or "未命名文章").strip()[:64]
            author = (wa.author or cfg.get("default_author") or "AI创作者").strip()[:8]
            digest = (wa.digest or "").strip()[:120]
            md_body = wa.markdown_body or ""
            theme = wa.theme or "tech_blue"
            accent = wa.accent_color or ""
            font_size = wa.font_size or 15
            show_fn = bool(wa.show_footnotes)
            cover_path = Path(wa.cover_path) if wa.cover_path else None

        if not cover_path or not cover_path.is_file():
            cover_path = Path(cover_svc.generate_wechat_cover(wid, mode="procedural"))

        thumb_media_id = _upload_permanent_thumb(tok, cover_path)
        rendered = formatter.render_wechat_html(
            md_body, theme=theme, accent_color=accent, font_size=font_size, show_footnotes=show_fn
        )
        html_content = rendered["html"]

        # Replace any local /media/... images with WeChat CDN URLs
        local_srcs = set(re.findall(r'<img[^>]+src="(/media/[^"]+)"', html_content))
        for src in local_srcs:
            p = _resolve_local_media(src)
            if p:
                wx_url = _upload_content_image(tok, p)
                if wx_url:
                    html_content = html_content.replace(src, wx_url)

        payload = {
            "articles": [
                {
                    "title": title,
                    "author": author,
                    "digest": digest,
                    "content": html_content,
                    "thumb_media_id": thumb_media_id,
                    "show_cover_pic": cfg.get("show_cover_pic", 1),
                    "need_open_comment": cfg.get("need_open_comment", 0),
                    "only_fans_can_comment": cfg.get("only_fans_can_comment", 0),
                }
            ]
        }
        r = httpx.post(
            "https://api.weixin.qq.com/cgi-bin/draft/add",
            params={"access_token": tok},
            content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=45,
        )
        r.raise_for_status()
        j = r.json()
        if j.get("errcode"):
            raise WechatMPError(_translate_wx_err(int(j["errcode"]), j.get("errmsg", "")))

        media_id = str(j.get("media_id") or "")
        with session_scope() as db:
            wa = db.get(WechatArticle, wid)
            if wa:
                wa.wechat_media_id = media_id
                wa.last_pushed_at = now_utc()
                wa.last_push_error = ""
                wa.status = "pushed_draft"
        return {"ok": True, "media_id": media_id}
    except Exception as e:
        err_msg = redact(str(e))
        with session_scope() as db:
            wa = db.get(WechatArticle, wid)
            if wa:
                wa.last_push_error = err_msg[:400]
        if isinstance(e, WechatMPError):
            raise
        raise WechatMPError(err_msg)
