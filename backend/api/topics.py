from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import topic_dict
from backend.core.config import BJ
from backend.database.session import get_db
from backend.models.tables import Topic, IntelligenceItem
from backend.services.topic_engine import scorer
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/topics", tags=["topics"])


def _today() -> str:
    return datetime.now(BJ).strftime("%Y-%m-%d")


@router.get("")
def list_topics(status: str | None = None, favorite: bool | None = None, db: Session = Depends(get_db)):
    q = db.query(Topic)
    if status:
        q = q.filter(Topic.status == status)
    if favorite is not None:
        q = q.filter(Topic.favorite == favorite)
    rows = q.order_by(Topic.priority.desc(), Topic.score.desc()).all()
    return [topic_dict(t) for t in rows]


@router.get("/best")
def best(db: Session = Depends(get_db)):
    t = db.query(Topic).filter(Topic.status == "recommended").order_by(Topic.rec_date.desc(), Topic.score.desc()).first()
    return topic_dict(t) if t else None


@router.post("/recommend")
def recommend():
    run_id = sch.trigger("daily_topics")
    if run_id is None:
        raise HTTPException(409, "选题任务正在运行")
    return {"run_id": run_id}


@router.post("/swap-best")
def swap_best(db: Session = Depends(get_db)):
    """'换一个选题': promote the next-best backup, demote the current best to backup."""
    cur = db.query(Topic).filter(Topic.status == "recommended").order_by(Topic.rec_date.desc()).first()
    pool = db.query(Topic).filter(Topic.status.in_(["backup", "candidate"]), Topic.id != (cur.id if cur else -1)).order_by(Topic.score.desc()).all()
    if not pool:
        raise HTTPException(404, "没有备选选题，请先执行『AI 智能选题』")
    nxt = None
    if cur:  # rotate: take the best-scoring one that is lower than current, else the best backup
        lower = [t for t in pool if t.score <= cur.score and t.status == "backup"]
        nxt = (lower or pool)[0]
        cur.status = "backup"
    else:
        nxt = pool[0]
    nxt.status = "recommended"
    nxt.rec_date = _today()
    db.commit()
    return topic_dict(nxt)


class ManualTopic(BaseModel):
    title: str
    angle: str = "tech_deep_dive"
    note: str = ""
    intelligence_id: int | None = None


@router.post("")
def create_manual(req: ManualTopic, db: Session = Depends(get_db)):
    if not req.title.strip():
        raise HTTPException(422, "标题不能为空")
    t = Topic(title=req.title.strip(), angle=req.angle, manual=True, status="candidate", recommend_reason=req.note, intelligence_id=req.intelligence_id,
              score_detail={}, score=0, score_mode="manual")
    if req.intelligence_id:
        it = db.get(IntelligenceItem, req.intelligence_id)
        if it:
            snap = scorer._snapshot(it)
            snap["dims"] = scorer.rule_score(snap)
            t.score_detail = snap["dims"]
            t.score = scorer.total(snap["dims"])
            t.score_mode = "rule"
    db.add(t)
    db.commit()
    return topic_dict(t)


class TopicPatch(BaseModel):
    status: str | None = None
    priority: int | None = None
    favorite: bool | None = None
    scheduled_date: str | None = None
    title: str | None = None


@router.patch("/{tid}")
def patch(tid: int, req: TopicPatch, db: Session = Depends(get_db)):
    t = db.get(Topic, tid)
    if not t:
        raise HTTPException(404)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    db.commit()
    return topic_dict(t)


@router.delete("/{tid}")
def delete(tid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要用户确认 (confirm=true)")
    t = db.get(Topic, tid)
    if not t:
        raise HTTPException(404)
    db.delete(t)
    db.commit()
    return {"ok": True}


class AssistReq(BaseModel):
    prompt: str


@router.post("/assistant")
def assistant(req: AssistReq):
    return scorer.assistant(req.prompt)


@router.get("/{tid}")
def get(tid: int, db: Session = Depends(get_db)):
    t = db.get(Topic, tid)
    if not t:
        raise HTTPException(404)
    return topic_dict(t)
