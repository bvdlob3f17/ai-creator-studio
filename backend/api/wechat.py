"""FastAPI routes for WeChat Official Account Creator Center."""
from __future__ import annotations
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import media_url
from backend.core.config import PROJECTS_DIR, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import WechatArticle
from backend.providers.image_provider import ImageProviderError
from backend.providers.llm_provider import LLMError
from backend.services.wechat import cover as cover_svc, formatter, publisher, writer as wx_writer
from backend.services.writing import writer as xhs_writer

router = APIRouter(prefix="/api/wechat", tags=["wechat"])


def _wechat_dict(w: WechatArticle, with_render: bool = False) -> dict:
    cover_url = media_url(w.cover_path) if w.cover_path else ""
    word_count = len((w.markdown_body or "").strip())
    d = {
        "id": w.id,
        "source_article_id": w.source_article_id,
        "topic_id": w.topic_id,
        "intelligence_id": w.intelligence_id,
        "title": w.title,
        "title_candidates": w.title_candidates or [],
        "author": w.author,
        "digest": w.digest,
        "theme": w.theme,
        "accent_color": w.accent_color,
        "font_size": w.font_size,
        "show_footnotes": w.show_footnotes,
        "style": w.style,
        "cover_url": cover_url,
        "cover_prompt": w.cover_prompt,
        "references": w.references_json or [],
        "gen_mode": w.gen_mode,
        "status": w.status,
        "wechat_media_id": w.wechat_media_id,
        "last_pushed_at": to_bj_iso(w.last_pushed_at),
        "last_push_error": w.last_push_error,
        "word_count": word_count,
        "created_at": to_bj_iso(w.created_at),
        "updated_at": to_bj_iso(w.updated_at),
    }
    if with_render:
        rendered = formatter.render_wechat_html(
            w.markdown_body or "",
            theme=w.theme or "tech_blue",
            accent_color=w.accent_color or "",
            font_size=w.font_size or 15,
            show_footnotes=bool(w.show_footnotes),
        )
        d.update(
            markdown_body=w.markdown_body or "",
            rendered_html=rendered["html"],
            footnotes=rendered["footnotes"],
            read_minutes=rendered["read_minutes"],
            ai_taste=xhs_writer.detect_ai_taste(w.title or "", w.markdown_body or ""),
        )
    return d


@router.get("/meta")
def meta():
    return {
        "themes": formatter.list_themes(),
        "styles": wx_writer.list_wechat_styles(),
    }


@router.get("/articles")
def list_articles(db: Session = Depends(get_db)):
    rows = db.query(WechatArticle).order_by(WechatArticle.updated_at.desc()).all()
    return [_wechat_dict(w, with_render=False) for w in rows]


class NewWechatReq(BaseModel):
    title: str = ""
    theme: str = "tech_blue"
    style: str = "deep_analysis"


@router.post("/articles")
def create_article(req: NewWechatReq, db: Session = Depends(get_db)):
    w = WechatArticle(
        title=req.title,
        theme=req.theme if req.theme in formatter.WECHAT_THEMES else "tech_blue",
        style=req.style if req.style in wx_writer.WECHAT_STYLES else "deep_analysis",
        author=wx_writer._default_author(),
        gen_mode="manual",
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    return _wechat_dict(w, with_render=True)


class GenWechatReq(BaseModel):
    topic_id: int | None = None
    intelligence_id: int | None = None
    source_article_id: int | None = None
    custom_topic: str = ""
    style: str = "deep_analysis"
    theme: str = "tech_blue"
    wechat_article_id: int | None = None


@router.post("/articles/generate")
def generate(req: GenWechatReq, db: Session = Depends(get_db)):
    if not (req.topic_id or req.intelligence_id or req.source_article_id or req.custom_topic.strip()):
        raise HTTPException(422, "请至少选择一个选题、情报、已有作品或输入自定义主题")
    wid = wx_writer.generate_wechat_article(
        topic_id=req.topic_id,
        intelligence_id=req.intelligence_id,
        source_article_id=req.source_article_id,
        custom_topic=req.custom_topic,
        style=req.style,
        theme=req.theme,
        wechat_article_id=req.wechat_article_id,
    )
    w = db.get(WechatArticle, wid)
    return _wechat_dict(w, with_render=True)


@router.get("/articles/{wid}")
def get_article(wid: int, db: Session = Depends(get_db)):
    w = db.get(WechatArticle, wid)
    if not w:
        raise HTTPException(404, "公众号文章不存在")
    return _wechat_dict(w, with_render=True)


class PatchWechatReq(BaseModel):
    title: str | None = None
    author: str | None = None
    digest: str | None = None
    markdown_body: str | None = None
    theme: str | None = None
    accent_color: str | None = None
    font_size: int | None = None
    show_footnotes: bool | None = None
    style: str | None = None
    status: str | None = None


@router.patch("/articles/{wid}")
def patch_article(wid: int, req: PatchWechatReq, db: Session = Depends(get_db)):
    w = db.get(WechatArticle, wid)
    if not w:
        raise HTTPException(404, "公众号文章不存在")
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(w, k, v)
    db.commit()
    db.refresh(w)
    return _wechat_dict(w, with_render=True)


@router.delete("/articles/{wid}")
def delete_article(wid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要确认 (confirm=true)")
    w = db.get(WechatArticle, wid)
    if not w:
        raise HTTPException(404)
    db.delete(w)
    db.commit()
    return {"ok": True}


class RenderReq(BaseModel):
    markdown_body: str = ""
    theme: str = "tech_blue"
    accent_color: str = ""
    font_size: int = 15
    show_footnotes: bool = True


@router.post("/articles/{wid}/render")
def render_preview(wid: int, req: RenderReq):
    return formatter.render_wechat_html(
        req.markdown_body,
        theme=req.theme,
        accent_color=req.accent_color,
        font_size=req.font_size,
        show_footnotes=req.show_footnotes,
    )


class AssistWechatReq(BaseModel):
    action: str
    extra: str = ""


@router.post("/articles/{wid}/assist")
def assist(wid: int, req: AssistWechatReq):
    try:
        return wx_writer.assist_wechat(wid, req.action, req.extra)
    except LLMError as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


class CoverReq(BaseModel):
    mode: str = "procedural"
    custom_prompt: str = ""


@router.post("/articles/{wid}/cover")
def gen_cover(wid: int, req: CoverReq, db: Session = Depends(get_db)):
    try:
        path = cover_svc.generate_wechat_cover(wid, mode=req.mode, custom_prompt=req.custom_prompt)
        w = db.get(WechatArticle, wid)
        return {"cover_url": media_url(path), "cover_prompt": w.cover_prompt if w else ""}
    except ImageProviderError as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post("/articles/{wid}/cover/upload")
async def upload_cover(wid: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    w = db.get(WechatArticle, wid)
    if not w:
        raise HTTPException(404, "公众号文章不存在")
    ext = Path(file.filename or "cover.png").suffix.lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".png"
    out_dir = PROJECTS_DIR / f"wechat_{wid}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"cover_up_{uuid.uuid4().hex[:8]}{ext}"
    out_path.write_bytes(await file.read())
    w.cover_path = str(out_path)
    db.commit()
    return {"cover_url": media_url(str(out_path))}


@router.post("/articles/{wid}/push-draft")
def push_draft(wid: int, db: Session = Depends(get_db)):
    try:
        res = publisher.push_to_draft_box(wid)
        w = db.get(WechatArticle, wid)
        return {**res, "article": _wechat_dict(w, with_render=False) if w else None}
    except publisher.WechatMPError as e:
        raise HTTPException(400, str(e))


@router.get("/config")
def get_config():
    return publisher.get_wechat_config(masked=True)


class WechatConfigReq(BaseModel):
    app_id: str | None = None
    app_secret: str | None = None
    default_author: str | None = None
    show_cover_pic: int | None = None
    need_open_comment: int | None = None
    only_fans_can_comment: int | None = None
    clear_secret: bool = False


@router.put("/config")
def put_config(req: WechatConfigReq):
    return publisher.save_wechat_config(req.model_dump(exclude_unset=True))


@router.post("/config/test")
def test_config():
    ok, msg = publisher.test_wechat_connection()
    return {"ok": ok, "message": msg}
