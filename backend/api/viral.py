from __future__ import annotations
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.core.config import ASSETS_DIR
from backend.database.session import get_db
from backend.models.tables import ViralCase
from backend.services.viral import service as vs

router = APIRouter(prefix="/api/viral", tags=["viral"])


@router.get("/cases")
def list_cases(keyword: str | None = None, sort_by: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    qs = db.query(ViralCase)
    if keyword:
        qs = qs.filter(ViralCase.keyword.like(f"%{keyword}%"))
    if sort_by:
        qs = qs.filter(ViralCase.sort_by == sort_by)
    if q:
        like = f"%{q}%"
        qs = qs.filter(or_(ViralCase.title.like(like), ViralCase.raw_content.like(like), ViralCase.author.like(like)))
    rows = qs.order_by(ViralCase.likes.desc(), ViralCase.id.desc()).limit(120).all()
    return [vs.case_dict(r) for r in rows]


@router.get("/cases/{cid}")
def get_case(cid: int, db: Session = Depends(get_db)):
    r = db.get(ViralCase, cid)
    if not r:
        raise HTTPException(404, "案例不存在")
    return vs.case_dict(r)


class ManualCaseIn(BaseModel):
    title: str = ""
    raw_content: str = ""
    note_url: str = ""
    author: str = ""
    keyword: str = ""
    sort_by: str = "manual"
    likes: str | int = 0
    collects: str | int = 0
    comments: str | int = 0
    auto_analyze: bool = True


@router.post("/cases")
def create_case(req: ManualCaseIn):
    try:
        return vs.create_manual_case(req.model_dump(exclude={"auto_analyze"}), auto_analyze=req.auto_analyze)
    except vs.ViralError as e:
        raise HTTPException(422, str(e))


class BatchIn(BaseModel):
    raw_blob: str
    keyword: str = ""
    sort_by: str = "manual"
    auto_analyze: bool = True


@router.post("/cases/batch")
def batch_import(req: BatchIn):
    try:
        return vs.batch_import_cases(req.raw_blob, keyword=req.keyword, sort_by=req.sort_by, auto_analyze=req.auto_analyze)
    except vs.ViralError as e:
        raise HTTPException(422, str(e))


@router.post("/cases/{cid}/analyze")
def analyze(cid: int, force: bool = True, db: Session = Depends(get_db)):
    try:
        vs.analyze_case(cid, force=force)
    except KeyError:
        raise HTTPException(404, "案例不存在")
    db.expire_all()
    return vs.case_dict(db.get(ViralCase, cid))


@router.post("/cases/{cid}/extract-media")
def extract_media(cid: int):
    try:
        return vs.extract_case_media(cid, reanalyze=True)
    except KeyError:
        raise HTTPException(404, "案例不存在")


@router.post("/cases/{cid}/upload-media")
async def upload_media(cid: int, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    if not db.get(ViralCase, cid):
        raise HTTPException(404, "案例不存在")
    case_dir = ASSETS_DIR / "viral" / f"case_{cid}"
    case_dir.mkdir(parents=True, exist_ok=True)
    img_paths: list[Path] = []
    vid_path: Path | None = None
    idx = len(list(case_dir.glob("img_*"))) + 1
    for f in files[:9]:
        ext = Path(f.filename or "").suffix.lower()
        data = await f.read()
        if ext in (".png", ".jpg", ".jpeg", ".webp"):
            p = case_dir / f"img_{idx:02d}{ext}"
            p.write_bytes(data)
            img_paths.append(p)
            idx += 1
        elif ext in (".mp4", ".mov", ".webm", ".mkv"):
            p = case_dir / f"video_{uuid.uuid4().hex[:6]}{ext}"
            p.write_bytes(data)
            vid_path = p
        else:
            raise HTTPException(422, f"不支持的媒体格式：{ext}")
    return vs.extract_case_media(cid, image_paths=img_paths or None, video_path=vid_path, reanalyze=True)


@router.delete("/cases/{cid}")
def delete_case(cid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要确认 (confirm=true)")
    r = db.get(ViralCase, cid)
    if not r:
        raise HTTPException(404)
    db.delete(r)
    db.commit()
    return {"ok": True}


class BrowserSearchIn(BaseModel):
    keyword: str = "AI 开发 app 赚钱"
    sort_by: str = "most_liked"
    limit: int = 15


@router.post("/browser/open-search")
def open_search(req: BrowserSearchIn):
    try:
        return vs.open_search_browser(req.keyword, req.sort_by)
    except vs.ViralError as e:
        raise HTTPException(409, str(e))


@router.post("/browser/capture-search")
def capture_search(req: BrowserSearchIn):
    try:
        return vs.capture_current_search_page(req.keyword, req.sort_by, req.limit)
    except vs.ViralError as e:
        raise HTTPException(409, str(e))


@router.post("/browser/capture-detail")
def capture_detail(req: BrowserSearchIn):
    try:
        return vs.capture_current_note_detail(req.keyword, req.sort_by)
    except vs.ViralError as e:
        raise HTTPException(409, str(e))


class CaptureUrlIn(BaseModel):
    url: str
    keyword: str = ""
    sort_by: str = "manual"


@router.post("/browser/capture-url")
def capture_url(req: CaptureUrlIn):
    try:
        return vs.capture_note_by_url(req.url, req.keyword, req.sort_by)
    except vs.ViralError as e:
        raise HTTPException(409, str(e))


class SynthesizeIn(BaseModel):
    case_ids: list[int]
    angle: str = "essence_playbook"
    custom_focus: str = ""


@router.post("/synthesize")
def synthesize(req: SynthesizeIn):
    try:
        return vs.synthesize_cases(req.case_ids, angle=req.angle, custom_focus=req.custom_focus)
    except vs.ViralError as e:
        raise HTTPException(422, str(e))
