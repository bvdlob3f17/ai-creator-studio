from __future__ import annotations
import shutil
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import media_url
from backend.core.config import ASSETS_DIR, PROJECTS_DIR, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import Article, ImageAsset
from backend.services.image_generation import renderer
from backend.services.image_generation.templates import THEMES
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/visuals", tags=["visuals"])


def img_dict(i: ImageAsset) -> dict:
    return {"id": i.id, "article_id": i.article_id, "position": i.position, "role": i.role, "role_name": renderer.ROLE_NAMES.get(i.role, i.role), "template": i.template, "spec": i.spec,
            "bg_mode": i.bg_mode, "url": (media_url(i.file_path) + f"?v={i.version}") if i.file_path else "", "width": i.width, "height": i.height, "status": i.status, "error": i.error, "version": i.version,
            "updated_at": to_bj_iso(i.updated_at)}


@router.get("/templates")
def templates():
    return [{"key": k, "name": v["name"], "accent": v["accent"], "bg": v["bg"], "dark": v["dark"]} for k, v in THEMES.items()]


@router.get("/providers")
def providers(db: Session = Depends(get_db)):
    from backend.models.tables import ModelConfig
    from backend.providers.llm_provider import resolve_key
    rows = db.query(ModelConfig).filter_by(kind="image").all()
    return [{"id": r.id, "name": r.name, "provider": r.provider, "model": r.model, "enabled": r.enabled, "is_default": r.is_default, "key_configured": bool(resolve_key(r)) or r.provider == "comfyui"} for r in rows]


@router.get("/articles/{aid}")
def list_images(aid: int, db: Session = Depends(get_db)):
    rows = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
    return [img_dict(i) for i in rows]


class GenSet(BaseModel):
    template: str | None = None
    n: int = 6
    use_ai_bg: bool = False
    render_mode: str = "pure_note"
    bg_prompt: str = ""
    cover_only_bg: bool = True
    image_cfg_id: int | None = None
    background: bool = True


@router.get("/articles/{aid}/prompt-preview")
def prompt_preview(aid: int, template: str = "memo_note", render_mode: str = "photo_card", db: Session = Depends(get_db)):
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404, "作品不存在")
    prompt = renderer.build_image_prompt(a.title, a.body or "", a.category or "", template, render_mode=render_mode)
    return {"prompt": prompt, "render_mode": render_mode}


@router.post("/articles/{aid}/generate-set")
def generate_set(aid: int, req: GenSet):
    from backend.database.session import session_scope
    with session_scope() as db:
        if not db.get(Article, aid):
            raise HTTPException(404, "作品不存在")
    if not (2 <= req.n <= 8):
        raise HTTPException(422, "图片数量需在 2-8 之间")
    params = {"article_id": aid, **req.model_dump(exclude={"background"})}
    run_id = sch.trigger("image_generation", params, wait=not req.background)
    if run_id is None:
        raise HTTPException(409, "图片任务正在运行")
    return {"run_id": run_id}


class ImgPatch(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    points: list[str] | None = None
    metric: dict | None = None
    font_scale: float | None = None
    accent: str | None = None
    template: str | None = None
    source: str | None = None
    kicker: str | None = None
    callout: str | None = None
    swipe_hint: str | None = None
    layout_mode: str | None = None
    render: bool = True


@router.patch("/images/{iid}")
def patch_image(iid: int, req: ImgPatch, db: Session = Depends(get_db)):
    i = db.get(ImageAsset, iid)
    if not i:
        raise HTTPException(404)
    data = req.model_dump(exclude_unset=True)
    do_render = data.pop("render", True)
    spec = dict(i.spec)
    if "template" in data:
        if data["template"] not in THEMES:
            raise HTTPException(422, "未知模板")
        i.template = data.pop("template")
    if "font_scale" in data and data["font_scale"] is not None:
        data["font_scale"] = max(0.6, min(1.5, data["font_scale"]))
    spec.update(data)
    i.spec = spec
    db.commit()
    if do_render:
        renderer.render_images([iid])
        db.refresh(i)
    return img_dict(i)


@router.post("/images/{iid}/regenerate")
def regen(iid: int, db: Session = Depends(get_db)):
    i = db.get(ImageAsset, iid)
    if not i:
        raise HTTPException(404)
    renderer.render_images([iid])
    db.refresh(i)
    return img_dict(i)


@router.post("/images/{iid}/upload-bg")
async def upload_bg(iid: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    i = db.get(ImageAsset, iid)
    if not i:
        raise HTTPException(404)
    ext = Path(file.filename or "x.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(422, "仅支持 png/jpg/webp")
    dest = ASSETS_DIR / "uploads"
    dest.mkdir(parents=True, exist_ok=True)
    p = dest / f"{uuid.uuid4().hex[:10]}{ext}"
    p.write_bytes(await file.read())
    i.bg_path, i.bg_mode = str(p), "uploaded"
    if i.role == "cover":
        spec = dict(i.spec or {})
        if spec.get("layout_mode") not in ("photo_card", "full_bg"):
            spec["layout_mode"] = "photo_card"
            i.spec = spec
    db.commit()
    renderer.render_images([iid])
    db.refresh(i)
    return img_dict(i)


@router.delete("/images/{iid}/bg")
def clear_bg(iid: int, db: Session = Depends(get_db)):
    i = db.get(ImageAsset, iid)
    if not i:
        raise HTTPException(404)
    i.bg_path, i.bg_mode = "", "procedural"
    db.commit()
    renderer.render_images([iid])
    db.refresh(i)
    return img_dict(i)


class Reorder(BaseModel):
    ordered_ids: list[int]


@router.post("/articles/{aid}/reorder")
def reorder(aid: int, req: Reorder):
    try:
        renderer.reorder(aid, req.ordered_ids)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


class AddSlide(BaseModel):
    role: str = "tech"


@router.post("/articles/{aid}/slides")
def add_slide(aid: int, req: AddSlide, db: Session = Depends(get_db)):
    rows = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
    if len(rows) >= 8:
        raise HTTPException(422, "最多 8 张")
    tpl = rows[0].template if rows else "knowledge_card"
    row = ImageAsset(article_id=aid, position=len(rows), role=req.role, template=tpl, spec={"title": "新页面", "subtitle": "", "points": ["点击右侧编辑要点"], "metric": {}}, status="pending")
    db.add(row)
    db.commit()
    renderer.render_images([row.id] + [r.id for r in rows])  # refresh page numbers
    db.refresh(row)
    return img_dict(row)


@router.delete("/images/{iid}")
def delete_slide(iid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除图片需要用户确认 (confirm=true)")
    i = db.get(ImageAsset, iid)
    if not i:
        raise HTTPException(404)
    aid = i.article_id
    db.delete(i)
    db.flush()
    rest = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
    for p, r in enumerate(rest):
        r.position = p
    db.commit()
    if rest:
        renderer.render_images([r.id for r in rest])
    return {"ok": True}


@router.get("/articles/{aid}/export-zip")
def export_zip(aid: int):
    try:
        p = renderer.export_zip(aid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return FileResponse(p, media_type="application/zip", filename=f"article_{aid}_images.zip")


@router.get("/images/{iid}/download")
def download(iid: int, db: Session = Depends(get_db)):
    i = db.get(ImageAsset, iid)
    if not i or not i.file_path or not Path(i.file_path).exists():
        raise HTTPException(404)
    return FileResponse(i.file_path, media_type="image/png", filename=f"slide_{i.position + 1:02d}.png")
