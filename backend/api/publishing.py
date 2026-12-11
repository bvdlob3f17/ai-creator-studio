from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import media_url
from backend.core.config import to_bj_iso
from backend.database.session import get_db
from backend.models.tables import PublishAccount, PublishTask, PublishRecord, Article
from backend.services.publishing import xhs_publisher as xp
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/publishing", tags=["publishing"])

MODE_NOTICE = "推荐优先使用『安全手动发布助手（0 脚本风控）』：一键导出图片目录并复制到你自己的日常浏览器发布。若小红书提示「疑似使用三方工具或脚本自动浏览/发布」，请勿再使用下方的 Playwright 自动填表。"


def acc_dict(a: PublishAccount) -> dict:
    return {"id": a.id, "platform": a.platform, "auth_mode": a.auth_mode, "nickname": a.nickname, "avatar_url": a.avatar_url, "login_status": a.login_status, "last_login_at": to_bj_iso(a.last_login_at),
            "last_check_at": to_bj_iso(a.last_check_at), "browser_status": a.browser_status, "note": a.note, "notice": MODE_NOTICE}


def task_dict(t: PublishTask) -> dict:
    return {"id": t.id, "article_id": t.article_id, "title": t.title, "body": t.body, "hashtags": t.hashtags, "image_urls": [media_url(p) for p in (t.image_paths or [])], "status": t.status,
            "preview_url": media_url(t.preview_path) if t.preview_path else "", "error": t.error, "created_at": to_bj_iso(t.created_at), "updated_at": to_bj_iso(t.updated_at)}


@router.get("/account")
def account(db: Session = Depends(get_db)):
    a = db.query(PublishAccount).filter_by(platform="xiaohongshu").first()
    return acc_dict(a)


def _err(e: Exception):
    raise HTTPException(502, str(e))


@router.post("/account/login")
def login():
    try:
        return xp.open_login_browser()
    except xp.PublishError as e:
        _err(e)


@router.post("/account/check")
def check():
    try:
        return xp.check_login_status()
    except xp.PublishError as e:
        _err(e)


@router.post("/account/reset-browser")
def reset_browser():
    xp.reset_browser()
    return {"ok": True, "message": "浏览器会话已重置，请重新点击『打开浏览器登录』（已保存的登录状态会保留）"}


@router.get("/readiness/{article_id}")
def readiness(article_id: int):
    try:
        return xp.readiness(article_id)
    except KeyError:
        raise HTTPException(404, "作品不存在")


class NewTask(BaseModel):
    article_id: int


@router.post("/tasks")
def create_task(req: NewTask, db: Session = Depends(get_db)):
    try:
        tid = xp.create_task(req.article_id)
    except KeyError:
        raise HTTPException(404, "作品不存在")
    return task_dict(db.get(PublishTask, tid))


@router.get("/tasks")
def tasks(db: Session = Depends(get_db)):
    return [task_dict(t) for t in db.query(PublishTask).order_by(PublishTask.id.desc()).limit(50).all()]


@router.get("/tasks/{tid}")
def task(tid: int, db: Session = Depends(get_db)):
    t = db.get(PublishTask, tid)
    if not t:
        raise HTTPException(404)
    return task_dict(t)


class PrepareReq(BaseModel):
    dry_run: bool = False


@router.post("/tasks/{tid}/prepare")
def prepare(tid: int, req: PrepareReq, db: Session = Depends(get_db)):
    from backend.database.session import session_scope
    from backend.models.tables import WorkflowLog
    run_id = sch.trigger("publish_pipeline", {"task_id": tid, "dry_run": req.dry_run}, wait=True)
    with session_scope() as s:
        row = s.query(WorkflowLog).filter_by(run_id=run_id).first()
        status, err = row.status, row.error
    db.expire_all()
    t = db.get(PublishTask, tid)
    if status == "failed":
        raise HTTPException(409 if t.status == "paused_security" else 422, err or t.error)
    return task_dict(t)


class ConfirmReq(BaseModel):
    confirmed: bool = False
    dry_run: bool = False


@router.post("/tasks/{tid}/confirm-publish")
def confirm(tid: int, req: ConfirmReq, db: Session = Depends(get_db)):
    if req.confirmed is not True:
        raise HTTPException(400, "必须由用户明确确认 (confirmed=true) 才能发布")
    try:
        res = xp.confirm_publish(tid, True, dry_run=req.dry_run)
    except xp.PublishError as e:
        raise HTTPException(409, str(e))
    db.expire_all()
    return {**res, "task": task_dict(db.get(PublishTask, tid))}


class ManualReq(BaseModel):
    note_url: str = ""


@router.post("/tasks/{tid}/mark-published")
def mark(tid: int, req: ManualReq, db: Session = Depends(get_db)):
    xp.mark_manual_published(tid, req.note_url)
    db.expire_all()
    return task_dict(db.get(PublishTask, tid))


@router.post("/articles/{article_id}/export-pack")
def export_pack(article_id: int):
    try:
        return xp.export_publish_pack(article_id)
    except KeyError:
        raise HTTPException(404, "作品不存在")


@router.post("/articles/{article_id}/open-folder")
def open_folder(article_id: int):
    try:
        return xp.open_publish_pack_folder(article_id)
    except KeyError:
        raise HTTPException(404, "作品不存在")


@router.get("/records")
def records(db: Session = Depends(get_db)):
    out = []
    for r in db.query(PublishRecord).order_by(PublishRecord.id.desc()).limit(100).all():
        a = db.get(Article, r.article_id)
        out.append({"id": r.id, "task_id": r.task_id, "article_id": r.article_id, "title": a.title if a else "", "mode": r.mode, "result": r.result, "note_url": r.note_url, "detail": r.detail, "published_at": to_bj_iso(r.published_at)})
    return out
