from __future__ import annotations
from pathlib import Path
from backend.core.config import DATA_DIR, to_bj_iso


def media_url(path: str | None) -> str:
    if not path:
        return ""
    try:
        rel = Path(path).resolve().relative_to(DATA_DIR.resolve())
        return "/media/" + rel.as_posix()
    except Exception:
        return ""


def intel_dict(r, full: bool = False) -> dict:
    d = {
        "id": r.id, "title": r.title_zh or r.title, "title_orig": r.title, "title_zh": r.title_zh, "summary": r.summary_zh or r.summary, "summary_orig": r.summary,
        "key_data": r.key_data or [], "source_name": r.source_name, "source_type": r.source_type, "is_official": r.is_official, "category": r.category,
        "published_at": to_bj_iso(r.published_at), "event_time": to_bj_iso(r.event_time), "event_time_note": r.event_time_note, "collected_at": to_bj_iso(r.collected_at),
        "credibility": r.credibility, "virality": r.virality, "importance": r.importance, "suitable_xhs": r.suitable_xhs, "used_in_article": r.used_in_article,
        "heat": r.heat, "url": r.url, "other_sources_count": len(r.other_sources or []), "enrich_mode": r.enrich_mode,
    }
    if full:
        d.update(other_sources=r.other_sources or [], analysis=r.analysis or {}, content_excerpt=(r.content or "")[:1200])
    return d


def topic_dict(t) -> dict:
    return {
        "id": t.id, "intelligence_id": t.intelligence_id, "title": t.title, "angle": t.angle, "score": t.score, "score_detail": t.score_detail or {}, "recommend_reason": t.recommend_reason,
        "target_audience": t.target_audience, "viral_value": t.viral_value, "suggested_structure": t.suggested_structure or [], "score_mode": t.score_mode, "status": t.status,
        "priority": t.priority, "favorite": t.favorite, "scheduled_date": t.scheduled_date, "manual": t.manual, "rec_date": t.rec_date, "created_at": to_bj_iso(t.created_at),
        "source": ({"name": t.intelligence.source_name, "url": t.intelligence.url, "published_at": to_bj_iso(t.intelligence.published_at), "event_time": to_bj_iso(t.intelligence.event_time),
                    "event_time_note": t.intelligence.event_time_note, "category": t.intelligence.category, "is_official": t.intelligence.is_official} if t.intelligence else None),
    }


def article_dict(a, db=None, full: bool = True) -> dict:
    from backend.models.tables import ImageAsset
    cover = None
    n_img = 0
    if db is not None:
        imgs = db.query(ImageAsset).filter_by(article_id=a.id).order_by(ImageAsset.position).all()
        n_img = len(imgs)
        if imgs and imgs[0].file_path:
            cover = media_url(imgs[0].file_path) + f"?v={imgs[0].version}"
    d = {"id": a.id, "topic_id": a.topic_id, "title": a.title, "style": a.style, "category": a.category, "status": a.status, "gen_mode": a.gen_mode, "hashtags": a.hashtags or [],
         "cover": cover, "image_count": n_img, "visual_template": a.visual_template, "scheduled_at": a.scheduled_at, "created_at": to_bj_iso(a.created_at), "updated_at": to_bj_iso(a.updated_at),
         "word_count": len(a.body or "")}
    if full:
        d.update(body=a.body, sections=a.sections or {}, title_candidates=a.title_candidates or [], references=a.references_json or [], quality=a.quality or {},
                 topic=({"id": a.topic.id, "title": a.topic.title, "score": a.topic.score} if a.topic else None))
    return d
