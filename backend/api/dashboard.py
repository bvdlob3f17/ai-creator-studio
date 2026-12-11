from __future__ import annotations
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.api.common import intel_dict, topic_dict, article_dict, media_url
from backend.core.config import BJ, now_utc, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import (IntelligenceItem, Topic, Article, PublishTask, PublishRecord, Workflow, WorkflowLog, ImageAsset, Source, ModelConfig)
from backend.workflows import runner, scheduler as sch

router = APIRouter(tags=["dashboard"])


def today_bounds():
    now_bj = datetime.now(BJ)
    start_bj = now_bj.replace(hour=0, minute=0, second=0, microsecond=0)
    utc = lambda d: d.astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None)  # noqa: E731
    return utc(start_bj), now_bj.strftime("%Y-%m-%d")


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.query(Source).count()
    return {"ok": True, "time": now_utc().isoformat()}


@router.get("/api/dashboard/overview")
def overview(db: Session = Depends(get_db)):
    start, today = today_bounds()
    now = now_utc()
    intel_today = db.query(IntelligenceItem).filter(IntelligenceItem.collected_at >= start).count()
    recent = db.query(IntelligenceItem).filter(IntelligenceItem.published_at >= now - timedelta(hours=48))
    pending_hot = recent.filter(IntelligenceItem.used_in_article == False, IntelligenceItem.suitable_xhs == True, IntelligenceItem.importance >= 0.6).count()  # noqa: E712
    rec_topics = db.query(Topic).filter(Topic.status.in_(["recommended", "backup"])).filter(Topic.rec_date == today).count()
    arts = db.query(Article)
    pending_arts = arts.filter(Article.status.in_(["draft", "review", "ready"])).count()
    published = arts.filter(Article.status == "published").count()
    published_today = db.query(PublishRecord).filter(PublishRecord.published_at >= start, PublishRecord.result.in_(["success", "manual"]), PublishRecord.mode != "dry_run").count()
    last_sync = db.query(IntelligenceItem.collected_at).order_by(IntelligenceItem.collected_at.desc()).first()
    last_run = db.query(WorkflowLog).filter_by(workflow_key="daily_intelligence").order_by(WorkflowLog.id.desc()).first()
    best = db.query(Topic).filter(Topic.status == "recommended").order_by(Topic.rec_date.desc(), Topic.score.desc()).first()
    hot = recent.order_by(IntelligenceItem.importance.desc()).limit(8).all()
    if len(hot) < 6:
        hot = db.query(IntelligenceItem).order_by(IntelligenceItem.published_at.desc(), IntelligenceItem.importance.desc()).limit(8).all()
    with_img = {r[0] for r in db.query(ImageAsset.article_id).distinct().all()}
    n_draft_noimg = arts.filter(Article.status == "draft").count()
    n_review = arts.filter(Article.status == "review").count()
    n_ready = arts.filter(Article.status == "ready").count() + db.query(PublishTask).filter(PublishTask.status.in_(["awaiting_confirmation", "pending_upload"])).count()
    running = set(runner.RUNNING.keys())
    stages = [
        {"key": "intel", "name": "情报采集", "count": intel_today, "link": "/intelligence", "running": "daily_intelligence" in running},
        {"key": "topic", "name": "热点筛选", "count": rec_topics, "link": "/topics", "running": "daily_topics" in running},
        {"key": "write", "name": "文案生成", "count": n_draft_noimg, "link": "/editor", "running": "article_generation" in running},
        {"key": "image", "name": "图片生成", "count": len([a for a in arts.filter(Article.status == "draft").all() if a.id in with_img]), "link": "/visual-studio", "running": "image_generation" in running},
        {"key": "review", "name": "内容审核", "count": n_review, "link": "/articles", "running": False},
        {"key": "ready", "name": "待发布", "count": n_ready, "link": "/publishing", "running": "publish_pipeline" in running},
        {"key": "published", "name": "已发布", "count": published, "link": "/articles?status=published", "running": False},
    ]
    llm_cfg = db.query(ModelConfig).filter_by(kind="llm", enabled=True, is_default=True).first()
    return {
        "now_bj": datetime.now(BJ).isoformat(timespec="seconds"),
        "last_sync": to_bj_iso(last_sync[0]) if last_sync else None, "last_collect_status": last_run.status if last_run else None,
        "kpis": {"intel_today": intel_today, "pending_hot": pending_hot, "recommended_topics": rec_topics, "pending_articles": pending_arts, "published": published, "published_today": published_today},
        "best_topic": topic_dict(best) if best else None,
        "hot": [intel_dict(r) for r in hot],
        "stages": stages,
        "recent_articles": [article_dict(a, db, full=False) for a in db.query(Article).order_by(Article.updated_at.desc()).limit(8).all()],
        "running_workflows": sorted(running),
        "total_intel": db.query(IntelligenceItem).count(),
        "llm": {"name": llm_cfg.name if llm_cfg else None, "last_error": llm_cfg.last_error if llm_cfg else ""},
    }


@router.get("/api/search")
def search(q: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    like = f"%{q}%"
    intel = db.query(IntelligenceItem).filter(or_(IntelligenceItem.title.like(like), IntelligenceItem.title_zh.like(like))).order_by(IntelligenceItem.importance.desc()).limit(6).all()
    topics = db.query(Topic).filter(Topic.title.like(like)).limit(5).all()
    arts = db.query(Article).filter(or_(Article.title.like(like), Article.body.like(like))).limit(5).all()
    return {"intelligence": [{"id": r.id, "title": r.title_zh or r.title, "meta": r.source_name} for r in intel],
            "topics": [{"id": t.id, "title": t.title, "meta": f"评分 {t.score}"} for t in topics],
            "articles": [{"id": a.id, "title": a.title or "（无标题）", "meta": a.status} for a in arts]}


# ---- workflows ----
def wf_dict(w: Workflow, db: Session | None = None) -> dict:
    active_run_id = runner.RUNNING.get(w.key)
    latest_run = None
    if db is not None:
        r = (
            db.query(WorkflowLog).filter_by(run_id=active_run_id).first()
            if active_run_id
            else db.query(WorkflowLog).filter_by(workflow_key=w.key).order_by(WorkflowLog.id.desc()).first()
        )
        if r is not None:
            prog = runner.get_run_progress(
                r.run_id,
                (r.result or {}).get("_steps"),
                r.status,
                r.started_at,
                r.finished_at,
            )
            latest_run = {
                "run_id": r.run_id,
                "status": r.status,
                "started_at": to_bj_iso(r.started_at),
                "finished_at": to_bj_iso(r.finished_at),
                "error": r.error,
                **prog,
            }
    return {
        "key": w.key,
        "name": w.name,
        "description": w.description,
        "steps": w.steps,
        "cron": w.cron,
        "enabled": w.enabled,
        "last_run_at": to_bj_iso(w.last_run_at),
        "last_status": w.last_status,
        "running": w.key in runner.RUNNING,
        "active_run_id": active_run_id,
        "latest_run": latest_run,
    }


@router.get("/api/workflows")
def workflows(db: Session = Depends(get_db)):
    return [wf_dict(w, db) for w in db.query(Workflow).all()]


class WfPatch(BaseModel):
    cron: str | None = None
    enabled: bool | None = None


@router.patch("/api/workflows/{key}")
def wf_patch(key: str, req: WfPatch, db: Session = Depends(get_db)):
    w = db.query(Workflow).filter_by(key=key).first()
    if not w:
        raise HTTPException(404)
    if req.cron is not None:
        from apscheduler.triggers.cron import CronTrigger
        try:
            if req.cron:
                CronTrigger.from_crontab(req.cron)
        except Exception:
            raise HTTPException(422, "cron 表达式无效，格式：分 时 日 月 周，例如 0 8 * * *")
        w.cron = req.cron
    if req.enabled is not None:
        w.enabled = req.enabled
    db.commit()
    sch.reload_jobs()
    return wf_dict(w, db)


class RunReq(BaseModel):
    params: dict | None = None


@router.post("/api/workflows/{key}/run")
def wf_run(key: str, req: RunReq | None = None):
    if key not in sch.RUNNERS:
        raise HTTPException(404)
    run_id = sch.trigger(key, (req.params if req else None))
    if run_id is None:
        raise HTTPException(409, "任务正在运行")
    return {"run_id": run_id}


def log_dict(r: WorkflowLog, with_log: bool = True) -> dict:
    res = r.result or {}
    prog = runner.get_run_progress(
        r.run_id,
        res.get("_steps"),
        r.status,
        r.started_at,
        r.finished_at,
    )
    d = {
        "run_id": r.run_id,
        "workflow_key": r.workflow_key,
        "status": r.status,
        "trigger": r.trigger,
        "started_at": to_bj_iso(r.started_at),
        "finished_at": to_bj_iso(r.finished_at),
        "error": r.error,
        "result": {k: v for k, v in res.items() if k not in ("sources", "_steps")},
        "sources": res.get("sources"),
        **prog,
    }
    if with_log:
        d["log"] = r.log
    return d


@router.get("/api/workflows/logs")
def wf_logs(key: str | None = None, limit: int = 30, db: Session = Depends(get_db)):
    q = db.query(WorkflowLog)
    if key:
        q = q.filter_by(workflow_key=key)
    return [log_dict(r, with_log=False) for r in q.order_by(WorkflowLog.id.desc()).limit(limit).all()]


@router.get("/api/workflows/runs/{run_id}")
def wf_run_detail(run_id: str, db: Session = Depends(get_db)):
    r = db.query(WorkflowLog).filter_by(run_id=run_id).first()
    if not r:
        raise HTTPException(404)
    return log_dict(r)
