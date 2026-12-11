"""Workflow registry + APScheduler integration."""
from __future__ import annotations
import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.core.config import BJ
from backend.database.session import session_scope
from backend.models.tables import Workflow, AppSetting
from backend.workflows import runner

log = logging.getLogger("scheduler")
scheduler = BackgroundScheduler(timezone=BJ)


def _window_hours() -> int:
    with session_scope() as db:
        s = db.get(AppSetting, "system")
        return int((s.value if s else {}).get("intel_window_hours", 24))


def fn_daily_intelligence(rl, params=None):
    from backend.services.intelligence import pipeline
    p = params or {}
    return pipeline.collect_all(rl, hours=int(p.get("hours") or _window_hours()))


def fn_daily_topics(rl, params=None):
    from backend.services.topic_engine import scorer
    res = scorer.recommend(rl)
    rl.info(f"推荐完成：最优选题 ID={res['best']}，模式={res['mode']}")
    return res


def fn_article_generation(rl, params=None):
    from backend.services.writing import writer
    p = params or {}
    aid = writer.generate_article(topic_id=p.get("topic_id"), intelligence_id=p.get("intelligence_id"), style=p.get("style"), article_id=p.get("article_id"), rl=rl)
    return {"article_id": aid}


def fn_image_generation(rl, params=None):
    from backend.services.image_generation import renderer
    p = params or {}
    use_ai_bg = bool(p.get("use_ai_bg", False))
    render_mode = p.get("render_mode") or ("photo_card" if use_ai_bg else "pure_note")
    res = renderer.generate_set(
        int(p["article_id"]),
        template=p.get("template"),
        n=int(p.get("n") or 6),
        use_ai_bg=use_ai_bg,
        render_mode=render_mode,
        bg_prompt=p.get("bg_prompt") or "",
        cover_only_bg=bool(p.get("cover_only_bg", True)),
        image_cfg_id=p.get("image_cfg_id"),
        rl=rl,
    )
    with session_scope() as db:
        from backend.models.tables import Article
        a = db.get(Article, int(p["article_id"]))
        if a and a.status == "draft" and res["ok"]:
            a.status = "review"
    return res


def fn_publish_pipeline(rl, params=None):
    from backend.services.publishing import xhs_publisher as xp
    p = params or {}
    rl.info("完整性检查 → 登录检查 → 自动填写 → 预览（发布需用户确认，本任务不会发布）")
    return xp.prepare_task(int(p["task_id"]), rl, dry_run=bool(p.get("dry_run")))


RUNNERS = {"daily_intelligence": fn_daily_intelligence, "daily_topics": fn_daily_topics, "article_generation": fn_article_generation,
           "image_generation": fn_image_generation, "publish_pipeline": fn_publish_pipeline}


def trigger(key: str, params: dict | None = None, trigger_by: str = "manual", wait: bool = False) -> str | None:
    fn = RUNNERS[key]
    wrapped = lambda rl: fn(rl, params)  # noqa: E731
    if wait:
        rl = runner.run_tracked(key, wrapped, trigger_by)
        return rl.run_id
    return runner.start_background(key, wrapped, trigger_by)


def _job(key: str):
    trigger(key, None, "schedule")


def reload_jobs() -> None:
    for j in scheduler.get_jobs():
        scheduler.remove_job(j.id)
    with session_scope() as db:
        for wf in db.query(Workflow).filter_by(enabled=True).all():
            if not wf.cron or wf.key not in ("daily_intelligence", "daily_topics"):
                continue
            try:
                scheduler.add_job(_job, CronTrigger.from_crontab(wf.cron, timezone=BJ), args=[wf.key], id=wf.key, replace_existing=True, misfire_grace_time=3600, coalesce=True)
            except Exception as e:
                log.warning("bad cron for %s: %s", wf.key, e)


def start() -> None:
    # runs left as "running" by a crash/restart are marked failed so state stays truthful
    from backend.models.tables import WorkflowLog
    from backend.core.config import now_utc
    with session_scope() as db:
        for r in db.query(WorkflowLog).filter_by(status="running").all():
            r.status, r.error, r.finished_at = "failed", "服务重启，任务被中断（可重新运行）", now_utc()
        for wf in db.query(Workflow).filter_by(last_status="running").all():
            wf.last_status = "failed"
    if not scheduler.running:
        scheduler.start()
    reload_jobs()


def stop() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
