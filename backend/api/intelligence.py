from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.api.common import intel_dict, topic_dict
from backend.core.config import now_utc, BJ
from backend.database.session import get_db
from backend.models.tables import IntelligenceItem, Topic, Source
from backend.services.intelligence import pipeline
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


def window(range_: str, start: str | None, end: str | None):
    now = now_utc()
    if range_ == "custom" and start:
        s = datetime.fromisoformat(start)
        e = datetime.fromisoformat(end) + timedelta(days=1) if end else now
        # custom dates are Beijing local days → convert to UTC naive
        off = timedelta(hours=8)
        return s - off, e - off
    h = {"24h": 24, "7d": 168, "30d": 720}.get(range_, 24)
    return now - timedelta(hours=h), now + timedelta(hours=1)


@router.get("")
def list_items(range: str = "24h", start_date: str | None = None, end_date: str | None = None, category: str | None = None, source_type: str | None = None,
               source: str | None = None, q: str | None = None, sort: str = "importance", xhs_only: bool = False, limit: int = 60, offset: int = 0, db: Session = Depends(get_db)):
    s, e = window(range, start_date, end_date)
    qs = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= s, IntelligenceItem.published_at <= e)
    if category:
        qs = qs.filter(IntelligenceItem.category == category)
    if source_type:
        qs = qs.filter(IntelligenceItem.source_type == source_type)
    if source:
        qs = qs.filter(IntelligenceItem.source_key == source)
    if xhs_only:
        qs = qs.filter(IntelligenceItem.suitable_xhs == True)  # noqa: E712
    if q:
        like = f"%{q}%"
        qs = qs.filter(or_(IntelligenceItem.title.like(like), IntelligenceItem.title_zh.like(like), IntelligenceItem.summary.like(like), IntelligenceItem.summary_zh.like(like)))
    total = qs.count()
    order = {"importance": IntelligenceItem.importance.desc(), "viral": IntelligenceItem.virality.desc(), "heat": IntelligenceItem.heat.desc(), "published_at": IntelligenceItem.published_at.desc()}.get(sort, IntelligenceItem.importance.desc())
    rows = qs.order_by(order, IntelligenceItem.published_at.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [intel_dict(r) for r in rows]}


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    cats = [r[0] for r in db.query(IntelligenceItem.category).distinct().all()]
    srcs = [{"key": s.key, "name": s.name, "type": s.type, "enabled": s.enabled, "last_status": s.last_status, "last_count": s.last_count, "last_error": s.last_error, "last_fetch_at": s.last_fetch_at and s.last_fetch_at.isoformat()} for s in db.query(Source).all()]
    return {"categories": pipeline.CATEGORIES, "present_categories": cats, "sources": srcs}


class CollectReq(BaseModel):
    hours: int | None = None


@router.post("/collect")
def collect(req: CollectReq | None = None):
    run_id = sch.trigger("daily_intelligence", {"hours": (req.hours if req else None)})
    if run_id is None:
        raise HTTPException(409, "情报采集任务正在运行中")
    return {"run_id": run_id}


@router.get("/{item_id}")
def detail(item_id: int, refresh: bool = False, auto_analyze: bool = True, db: Session = Depends(get_db)):
    r = db.get(IntelligenceItem, item_id)
    if not r:
        raise HTTPException(404, "情报不存在")
    if not r.analysis:
        r.analysis = pipeline.rule_analysis(r)
        db.commit()
        db.refresh(r)
    if refresh or (auto_analyze and (r.analysis or {}).get("mode") != "llm"):
        analyzing = pipeline.start_deep_analysis_async(item_id, force=refresh)
    else:
        analyzing = pipeline.is_analyzing(item_id)
    d = intel_dict(r, full=True)
    d["analyzing"] = analyzing
    d["topic"] = None
    t = db.query(Topic).filter_by(intelligence_id=item_id).first()
    if t:
        d["topic"] = {"id": t.id, "status": t.status, "score": t.score}
    return d


@router.post("/{item_id}/analyze")
def trigger_analyze(item_id: int, force: bool = True, db: Session = Depends(get_db)):
    from backend.providers import llm_provider as llm
    r = db.get(IntelligenceItem, item_id)
    if not r:
        raise HTTPException(404, "情报不存在")
    started = pipeline.start_deep_analysis_async(item_id, force=force)
    return {"ok": True, "analyzing": started, "llm_available": llm.llm_available()}


@router.post("/{item_id}/to-topic")
def to_topic(item_id: int, db: Session = Depends(get_db)):
    import threading
    from backend.database.session import session_scope
    from backend.providers import llm_provider as llm
    from backend.services.topic_engine import scorer
    r = db.get(IntelligenceItem, item_id)
    if not r:
        raise HTTPException(404, "情报不存在")
    t = db.query(Topic).filter_by(intelligence_id=item_id).first()
    if t:
        return topic_dict(t)
    snap = scorer._snapshot(r)
    snap["dims"] = scorer.rule_score(snap)
    f = scorer.build_topic_fields(snap, None)
    t = Topic(intelligence_id=item_id, angle=scorer.CAT_STYLE.get(r.category, "tech_deep_dive"), status="candidate", **f)
    db.add(t)
    db.commit()
    db.refresh(t)
    tid = t.id
    if llm.llm_available():
        pers = scorer.persona()

        def _refine_bg():
            try:
                refs = scorer._llm_refine([snap], pers)
                ref = refs.get(item_id)
                if not ref:
                    return
                nf = scorer.build_topic_fields(snap, ref)
                with session_scope() as sdb:
                    row = sdb.get(Topic, tid)
                    if row:
                        for k, v in nf.items():
                            setattr(row, k, v)
            except Exception:
                pass

        threading.Thread(target=_refine_bg, daemon=True, name=f"topic-refine-{tid}").start()
    return topic_dict(t)
