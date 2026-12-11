from __future__ import annotations
import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.config import now_utc, to_bj_iso, BJ
from backend.database.session import get_db
from backend.models.tables import Article, ArticleMetric, PublishRecord, Topic, AppSetting

cal = APIRouter(prefix="/api/calendar", tags=["calendar"])
ana = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ---------------- calendar ----------------
@cal.get("")
def calendar(month: str, db: Session = Depends(get_db)):
    """month=YYYY-MM → events grouped for the month (Beijing dates)."""
    y, m = map(int, month.split("-"))
    first = datetime(y, m, 1)
    nxt = datetime(y + (m == 12), (m % 12) + 1, 1)
    events = []
    for t in db.query(Topic).filter(Topic.scheduled_date >= first.strftime("%Y-%m-%d"), Topic.scheduled_date < nxt.strftime("%Y-%m-%d")).all():
        events.append({"type": "topic", "id": t.id, "date": t.scheduled_date, "title": t.title, "status": "topic_pending" if t.status not in ("created", "published") else t.status})
    for a in db.query(Article).all():
        d = a.scheduled_at or to_bj_iso(a.created_at)[:10]
        if first.strftime("%Y-%m-%d") <= d < nxt.strftime("%Y-%m-%d"):
            st = {"draft": "creating", "review": "reviewing", "ready": "ready", "publishing": "ready", "published": "published"}.get(a.status, "creating")
            events.append({"type": "article", "id": a.id, "date": d, "title": a.title or "（无标题）", "status": st, "scheduled": bool(a.scheduled_at)})
    pub = db.get(AppSetting, "publishing")
    return {"events": events, "daily_target": (pub.value if pub else {}).get("daily_target", 1)}


class Resched(BaseModel):
    type: str
    id: int
    date: str


@cal.patch("/reschedule")
def reschedule(req: Resched, db: Session = Depends(get_db)):
    try:
        datetime.strptime(req.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(422, "日期格式 YYYY-MM-DD")
    if req.type == "topic":
        t = db.get(Topic, req.id)
        if not t:
            raise HTTPException(404)
        t.scheduled_date = req.date
    elif req.type == "article":
        a = db.get(Article, req.id)
        if not a:
            raise HTTPException(404)
        a.scheduled_at = req.date
    else:
        raise HTTPException(422, "type 需为 topic/article")
    db.commit()
    return {"ok": True}


# ---------------- analytics ----------------
class MetricIn(BaseModel):
    article_id: int
    views: int = 0
    likes: int = 0
    favorites: int = 0
    comments: int = 0
    shares: int = 0
    followers_delta: int | None = None


@ana.post("/metrics")
def add_metric(req: MetricIn, db: Session = Depends(get_db)):
    a = db.get(Article, req.article_id)
    if not a:
        raise HTTPException(404, "作品不存在")
    if a.status != "published":
        raise HTTPException(422, "只能为已发布作品录入数据")
    if min(req.views, req.likes, req.favorites, req.comments, req.shares) < 0:
        raise HTTPException(422, "数值不能为负")
    db.add(ArticleMetric(**req.model_dump(), data_source="manual"))
    db.commit()
    return {"ok": True}


@ana.post("/import-csv")
async def import_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """CSV exported by the user from the platform (columns: article_id|title, views, likes, favorites, comments, shares)."""
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    n, bad = 0, []
    for i, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        a = None
        if row.get("article_id", "").strip().isdigit():
            a = db.get(Article, int(row["article_id"]))
        if a is None and row.get("title"):
            a = db.query(Article).filter(Article.title == row["title"].strip(), Article.status == "published").first()
        if a is None:
            bad.append(f"第{i}行：找不到对应作品")
            continue
        try:
            vals = {k: int(float(row.get(k) or 0)) for k in ("views", "likes", "favorites", "comments", "shares")}
        except ValueError:
            bad.append(f"第{i}行：数值格式错误")
            continue
        db.add(ArticleMetric(article_id=a.id, data_source="imported_csv", **vals))
        n += 1
    db.commit()
    return {"imported": n, "errors": bad}


@ana.get("/overview")
def overview(days: int = 30, db: Session = Depends(get_db)):
    since = now_utc() - timedelta(days=days)
    published = db.query(Article).filter(Article.status == "published").all()
    pub_ids = {a.id for a in published}
    recs = db.query(PublishRecord).filter(PublishRecord.published_at >= since, PublishRecord.result.in_(["success", "manual"]), PublishRecord.mode != "dry_run").all()
    n_published = len({r.article_id for r in recs})
    latest: dict[int, ArticleMetric] = {}
    for m in db.query(ArticleMetric).order_by(ArticleMetric.recorded_at).all():
        latest[m.article_id] = m
    metrics = [m for aid, m in latest.items() if aid in pub_ids]
    tot = {k: sum(getattr(m, k) for m in metrics) for k in ("views", "likes", "favorites", "comments", "shares")}
    by_source: dict[str, int] = defaultdict(int)
    for m in metrics:
        by_source[m.data_source] += 1
    by_cat: dict[str, dict] = defaultdict(lambda: {"posts": 0, "views": 0, "interactions": 0})
    rows = []
    for a in published:
        m = latest.get(a.id)
        c = by_cat[a.category]
        c["posts"] += 1
        if m:
            inter = m.likes + m.favorites + m.comments + m.shares
            c["views"] += m.views
            c["interactions"] += inter
            rows.append({"article_id": a.id, "title": a.title, "category": a.category, "views": m.views, "likes": m.likes, "favorites": m.favorites, "comments": m.comments, "shares": m.shares,
                         "engagement_rate": round(inter / m.views * 100, 2) if m.views >= 100 else None, "data_source": m.data_source, "title_len": len(a.title)})
    rows.sort(key=lambda r: -(r["engagement_rate"] or 0))
    trend = defaultdict(lambda: {"views": 0, "interactions": 0})
    for m in db.query(ArticleMetric).filter(ArticleMetric.recorded_at >= since).all():
        d = to_bj_iso(m.recorded_at)[:10]
        trend[d]["views"] += m.views
        trend[d]["interactions"] += m.likes + m.favorites + m.comments + m.shares
    return {
        "days": days, "has_data": bool(metrics), "published_count": n_published, "total_published_all_time": len(published), "totals": tot if metrics else None,
        "followers_delta": sum(m.followers_delta or 0 for m in metrics) if any(m.followers_delta is not None for m in metrics) else None,
        "sources": {"official_api": by_source.get("official_api", 0), "manual": by_source.get("manual", 0), "imported_csv": by_source.get("imported_csv", 0)},
        "by_category": [{"category": k, **v} for k, v in by_cat.items()], "articles": rows, "trend": [{"date": d, **v} for d, v in sorted(trend.items())],
        "unavailable": ["官方授权数据（尚未获得小红书开放平台数据权限）", "粉丝变化（需用户手动录入或导入）"],
        "insight": _insight(rows),
    }


def _insight(rows):
    ok = [r for r in rows if r["engagement_rate"] is not None]
    if len(ok) < 3:
        return "至少需要 3 篇带有效阅读数据（≥100 阅读）的作品，才会给出标题/内容类型分析。"
    best = ok[0]
    short = [r["engagement_rate"] for r in ok if r["title_len"] <= 14]
    long_ = [r["engagement_rate"] for r in ok if r["title_len"] > 14]
    msg = f"互动率最高：《{best['title']}》（{best['engagement_rate']}%，{best['category']}）。"
    if short and long_:
        msg += f" 短标题（≤14字）平均互动率 {sum(short)/len(short):.2f}% vs 长标题 {sum(long_)/len(long_):.2f}%。"
    return msg
