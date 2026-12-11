from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import article_dict
from backend.core.config import to_bj_iso
from backend.database.session import get_db
from backend.models.tables import Article, ArticleVersion, ImageAsset, PublishTask, Topic
from backend.providers.llm_provider import LLMError
from backend.services.writing import writer
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/articles", tags=["articles"])


@router.get("")
def list_articles(status: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    qs = db.query(Article)
    if status:
        qs = qs.filter(Article.status == status)
    if q:
        qs = qs.filter(Article.title.like(f"%{q}%"))
    return [article_dict(a, db, full=False) for a in qs.order_by(Article.updated_at.desc()).all()]


class GenReq(BaseModel):
    topic_id: int | None = None
    intelligence_id: int | None = None
    style: str | None = None
    article_id: int | None = None


@router.post("/generate")
def generate(req: GenReq):
    """Synchronous (≈10-40 s with a real model); run is tracked in workflow logs."""
    if not (req.topic_id or req.intelligence_id or req.article_id):
        raise HTTPException(422, "需要 topic_id / intelligence_id / article_id")
    run_id = sch.trigger("article_generation", req.model_dump(), wait=True)
    from backend.database.session import session_scope
    from backend.models.tables import WorkflowLog
    with session_scope() as db:
        row = db.query(WorkflowLog).filter_by(run_id=run_id).first()
        if row.status == "failed":
            raise HTTPException(500, f"文案生成失败：{row.error}")
        aid = (row.result or {}).get("article_id")
    return {"article_id": aid, "run_id": run_id}


class NewArticle(BaseModel):
    title: str = ""
    topic_id: int | None = None
    style: str = "tech_deep_dive"


@router.post("")
def create(req: NewArticle, db: Session = Depends(get_db)):
    a = Article(title=req.title, topic_id=req.topic_id, style=req.style, gen_mode="manual", sections={}, hashtags=[], title_candidates=[])
    db.add(a)
    db.flush()
    writer.add_version(db, a, "空白草稿")
    db.commit()
    return article_dict(a, db)


@router.get("/{aid}")
def get(aid: int, db: Session = Depends(get_db)):
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404, "作品不存在")
    return article_dict(a, db)


class Patch(BaseModel):
    title: str | None = None
    body: str | None = None
    sections: dict | None = None
    hashtags: list[str] | None = None
    style: str | None = None
    status: str | None = None
    scheduled_at: str | None = None
    visual_template: str | None = None
    save_version: bool = False
    note: str = ""


@router.patch("/{aid}")
def patch(aid: int, req: Patch, db: Session = Depends(get_db)):
    """Auto-save (no version) or explicit save (creates a version snapshot)."""
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404)
    data = req.model_dump(exclude_unset=True)
    for k in ("save_version", "note"):
        data.pop(k, None)
    if req.sections is not None and "body" not in data:
        data["body"] = writer.assemble_body(req.sections)
    for k, v in data.items():
        setattr(a, k, v)
    if req.save_version:
        writer.add_version(db, a, req.note or "手动保存")
    db.commit()
    return article_dict(a, db)


@router.get("/{aid}/versions")
def versions(aid: int, db: Session = Depends(get_db)):
    rows = db.query(ArticleVersion).filter_by(article_id=aid).order_by(ArticleVersion.version_no.desc()).all()
    return [{"id": v.id, "version_no": v.version_no, "title": v.title, "body": v.body, "hashtags": v.hashtags, "note": v.note, "created_at": to_bj_iso(v.created_at)} for v in rows]


@router.post("/{aid}/restore/{vid}")
def restore(aid: int, vid: int, db: Session = Depends(get_db)):
    a, v = db.get(Article, aid), db.get(ArticleVersion, vid)
    if not a or not v or v.article_id != aid:
        raise HTTPException(404)
    writer.add_version(db, a, f"恢复前自动快照（将恢复到 v{v.version_no}）")
    a.title, a.body, a.hashtags, a.sections = v.title, v.body, list(v.hashtags or []), dict(v.sections or {})
    db.commit()
    return article_dict(a, db)


class AssistReq(BaseModel):
    action: str  # optimize_title | polish_body | quality_check
    extra: str = ""


@router.post("/{aid}/assist")
def assist(aid: int, req: AssistReq):
    try:
        return writer.assist(aid, req.action, req.extra)
    except LLMError as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/{aid}/duplicate")
def duplicate(aid: int, db: Session = Depends(get_db)):
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404)
    n = Article(topic_id=a.topic_id, title=a.title + "（副本）", title_candidates=a.title_candidates, hook=a.hook, body=a.body, sections=a.sections, hashtags=a.hashtags,
                references_json=a.references_json, style=a.style, category=a.category, status="draft", gen_mode="manual", visual_template=a.visual_template)
    db.add(n)
    db.flush()
    writer.add_version(db, n, f"复制自作品 #{aid}")
    db.commit()
    return article_dict(n, db)


@router.delete("/{aid}")
def delete(aid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除作品需要用户确认 (confirm=true)")
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404)
    for m in (ImageAsset, ArticleVersion):
        db.query(m).filter_by(article_id=aid).delete()
    from backend.models.tables import PublishRecord, ArticleMetric
    db.query(PublishRecord).filter_by(article_id=aid).delete()
    db.query(ArticleMetric).filter_by(article_id=aid).delete()
    db.query(PublishTask).filter_by(article_id=aid).delete()
    db.delete(a)
    db.commit()
    return {"ok": True}
