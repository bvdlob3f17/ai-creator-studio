"""FastAPI routes for Video Clipping Studio."""
from __future__ import annotations
import os
import shutil
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.common import media_url
from backend.core.config import PROJECTS_DIR, redact, to_bj_iso
from backend.database.session import get_db, session_scope
from backend.models.tables import VideoClip, VideoProject, VideoStyleTemplate, ViralCase
from backend.services.video_clipper import analyzer, jianying_export, probe, renderer, style_analyzer

router = APIRouter(prefix="/api/video-clipper", tags=["video-clipper"])


def _clip_dict(c: VideoClip) -> dict:
    return {
        "id": c.id,
        "project_id": c.project_id,
        "position": c.position,
        "title": c.title,
        "hook": c.hook,
        "caption_copy": c.caption_copy,
        "hashtags": c.hashtags or [],
        "reason": c.reason,
        "score": c.score,
        "score_detail": c.score_detail or {},
        "clip_source": c.clip_source,
        "style_template_id": c.style_template_id,
        "start_sec": c.start_sec,
        "end_sec": c.end_sec,
        "hook_start_sec": c.hook_start_sec,
        "hook_end_sec": c.hook_end_sec,
        "prepend_hook": bool(c.prepend_hook),
        "remove_silence": bool(c.remove_silence),
        "speed": float(c.speed or 1.0),
        "top_banner_text": c.top_banner_text or "",
        "duration_sec": round(max(0.0, (c.end_sec or 0) - (c.start_sec or 0)), 2),
        "aspect_mode": c.aspect_mode,
        "burn_subtitles": c.burn_subtitles,
        "subtitle_style": c.subtitle_style,
        "output_url": media_url(c.output_path) if c.output_path else "",
        "srt_url": media_url(c.srt_path) if c.srt_path else "",
        "thumb_url": media_url(c.thumb_path) if c.thumb_path else "",
        "status": c.status,
        "error": c.error,
        "created_at": to_bj_iso(c.created_at),
        "updated_at": to_bj_iso(c.updated_at),
    }


def _project_dict(p: VideoProject, db: Session | None = None, full: bool = False) -> dict:
    clips = []
    if db is not None:
        clips = db.query(VideoClip).filter_by(project_id=p.id).order_by(VideoClip.position, VideoClip.id).all()
    d = {
        "id": p.id,
        "title": p.title,
        "source_type": p.source_type,
        "source_url": p.source_url,
        "viral_case_id": p.viral_case_id,
        "video_url": media_url(p.video_path) if p.video_path else "",
        "thumb_url": media_url(p.thumb_path) if p.thumb_path else "",
        "duration_sec": p.duration_sec,
        "width": p.width,
        "height": p.height,
        "fps": p.fps,
        "file_size": p.file_size,
        "asr_mode": p.asr_mode,
        "status": p.status,
        "progress": p.progress,
        "progress_msg": p.progress_msg,
        "error": p.error,
        "clip_count": len(clips),
        "done_count": sum(1 for c in clips if c.status == "done"),
        "created_at": to_bj_iso(p.created_at),
        "updated_at": to_bj_iso(p.updated_at),
    }
    if full:
        d.update(
            transcript_segments=p.transcript_segments or [],
            scene_cuts=p.scene_cuts or [],
            clips=[_clip_dict(c) for c in clips],
        )
    return d


@router.get("/env")
def get_env():
    return {
        "tools": probe.check_env(),
        "aspect_modes": renderer.ASPECT_MODES,
        "subtitle_styles": [{"key": k, "name": v["name"]} for k, v in renderer.SUBTITLE_STYLES.items()],
    }


@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    rows = db.query(VideoProject).order_by(VideoProject.updated_at.desc()).all()
    return [_project_dict(p, db, full=False) for p in rows]


@router.get("/viral-videos")
def list_viral_videos(db: Session = Depends(get_db)):
    rows = db.query(ViralCase).filter(ViralCase.media_type == "video").order_by(ViralCase.created_at.desc()).all()
    out = []
    for r in rows:
        ma = r.media_assets or {}
        vpath = str(ma.get("video_local_path") or "")
        if vpath and Path(vpath).is_file():
            out.append({
                "id": r.id,
                "title": r.title,
                "author": r.author,
                "likes": r.likes,
                "video_url": media_url(vpath),
            })
    return out


@router.post("/projects/upload")
async def upload_project(
    file: UploadFile = File(...),
    title: str = Form(""),
    db: Session = Depends(get_db),
):
    orig_name = Path(file.filename or "video.mp4")
    ext = orig_name.suffix.lower() or ".mp4"
    if ext not in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"):
        ext = ".mp4"

    p = VideoProject(
        title=(title or orig_name.stem or "本地视频")[:120],
        source_type="upload",
        status="uploaded",
        progress=0,
        progress_msg="已上传，等待解析",
    )
    db.add(p)
    db.flush()

    proj_dir = PROJECTS_DIR / f"video_{p.id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    target = proj_dir / f"source{ext}"
    with target.open("wb") as out_f:
        while True:
            chunk = await file.read(1024 * 512)
            if not chunk:
                break
            out_f.write(chunk)

    p.video_path = str(target)
    try:
        meta = probe.probe_video_meta(target)
        p.duration_sec = meta["duration_sec"]
        p.width = meta["width"]
        p.height = meta["height"]
        p.fps = meta["fps"]
        p.file_size = meta["file_size"]
        p.thumb_path = probe.extract_thumbnail(target, proj_dir / "thumb.jpg", at_sec=min(1.0, max(0.0, meta["duration_sec"] * 0.2)))
    except Exception as e:
        p.error = redact(str(e))[:200]
    db.commit()
    db.refresh(p)
    return _project_dict(p, db, full=True)


class ImportUrlReq(BaseModel):
    url: str
    title: str = ""


def _bg_download(pid: int, url: str) -> None:
    try:
        out_dir = PROJECTS_DIR / f"video_{pid}"
        downloaded, dl_title = probe.download_video_from_url(url, out_dir)
        meta = probe.probe_video_meta(downloaded)
        thumb = probe.extract_thumbnail(downloaded, out_dir / "thumb.jpg", at_sec=min(1.0, max(0.0, meta["duration_sec"] * 0.2)))
        with session_scope() as db:
            p = db.get(VideoProject, pid)
            if p:
                if not p.title or p.title == "在线视频导入中…":
                    p.title = dl_title[:120]
                p.video_path = str(downloaded)
                p.thumb_path = thumb
                p.duration_sec = meta["duration_sec"]
                p.width = meta["width"]
                p.height = meta["height"]
                p.fps = meta["fps"]
                p.file_size = meta["file_size"]
                p.status = "uploaded"
                p.progress = 100
                p.progress_msg = "视频下载完成，可开始 AI 解析"
                p.error = ""
    except Exception as e:
        with session_scope() as db:
            p = db.get(VideoProject, pid)
            if p:
                p.status = "error"
                p.error = redact(str(e))[:400]
                p.progress_msg = "视频下载失败"


@router.post("/projects/import-url")
def import_url(req: ImportUrlReq, db: Session = Depends(get_db)):
    u = (req.url or "").strip()
    if not u.startswith(("http://", "https://")):
        raise HTTPException(422, "请输入以 http:// 或 https:// 开头的有效视频链接")
    p = VideoProject(
        title=(req.title or "在线视频导入中…")[:120],
        source_type="url",
        source_url=u,
        status="downloading",
        progress=15,
        progress_msg="正在下载在线视频…",
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    threading.Thread(target=_bg_download, args=(p.id, u), daemon=True).start()
    return _project_dict(p, db, full=True)


@router.post("/projects/import-viral/{case_id}")
def import_from_viral(case_id: int, db: Session = Depends(get_db)):
    vc = db.get(ViralCase, case_id)
    if not vc:
        raise HTTPException(404, "爆款案例不存在")
    ma = vc.media_assets or {}
    src_video = Path(str(ma.get("video_local_path") or ""))
    if not src_video.is_file():
        raise HTTPException(400, "该爆款案例本地未缓存视频文件")

    p = VideoProject(
        title=(vc.title or f"爆款视频 #{vc.id}")[:120],
        source_type="viral_case",
        source_url=vc.note_url or "",
        viral_case_id=vc.id,
        status="uploaded",
        progress=0,
        progress_msg="已从爆款库导入，可开始切片分析",
        transcript_segments=list(ma.get("speech_segments") or []),
        asr_mode="viral_cached" if ma.get("speech_segments") else "",
    )
    db.add(p)
    db.flush()

    proj_dir = PROJECTS_DIR / f"video_{p.id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    target = proj_dir / f"source{src_video.suffix or '.mp4'}"
    shutil.copy2(src_video, target)
    p.video_path = str(target)

    meta = probe.probe_video_meta(target)
    p.duration_sec = meta["duration_sec"]
    p.width = meta["width"]
    p.height = meta["height"]
    p.fps = meta["fps"]
    p.file_size = meta["file_size"]
    p.thumb_path = probe.extract_thumbnail(target, proj_dir / "thumb.jpg", at_sec=min(1.0, max(0.0, meta["duration_sec"] * 0.2)))
    db.commit()
    db.refresh(p)
    return _project_dict(p, db, full=True)


@router.get("/projects/{pid}")
def get_project(pid: int, db: Session = Depends(get_db)):
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404, "视频工程不存在")
    return _project_dict(p, db, full=True)


@router.delete("/projects/{pid}")
def delete_project(pid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要确认 (confirm=true)")
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404)
    db.delete(p)
    db.commit()
    proj_dir = PROJECTS_DIR / f"video_{pid}"
    if proj_dir.exists():
        shutil.rmtree(proj_dir, ignore_errors=True)
    return {"ok": True}


class AnalyzeReq(BaseModel):
    run_asr: bool = True
    run_scenes: bool = True
    run_ai_plan: bool = True
    min_clip_sec: int = 15
    max_clip_sec: int = 75
    target_clips: int = 5
    style_template_id: int | None = None


@router.post("/projects/{pid}/analyze")
def start_analyze(pid: int, req: AnalyzeReq, db: Session = Depends(get_db)):
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404, "视频工程不存在")
    if p.status in ("downloading", "analyzing", "rendering"):
        raise HTTPException(409, "当前任务正在执行中，请稍候")
    p.status = "analyzing"
    p.progress = 5
    p.progress_msg = "启动解析流水线…"
    db.commit()
    threading.Thread(
        target=analyzer.analyze_project,
        kwargs={
            "pid": pid,
            "run_asr": req.run_asr,
            "run_scenes": req.run_scenes,
            "run_ai_plan": req.run_ai_plan,
            "min_clip_sec": req.min_clip_sec,
            "max_clip_sec": req.max_clip_sec,
            "target_clips": req.target_clips,
            "style_template_id": req.style_template_id,
        },
        daemon=True,
    ).start()
    return {"ok": True, "project_id": pid}


class SceneClipsReq(BaseModel):
    min_sec: float = 8.0
    max_sec: float = 60.0


@router.post("/projects/{pid}/scene-clips")
def generate_scene_clips(pid: int, req: SceneClipsReq, db: Session = Depends(get_db)):
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404)
    cnt = analyzer.plan_clips_from_scenes(pid, min_sec=req.min_sec, max_sec=req.max_sec)
    db.refresh(p)
    return {"added": cnt, "project": _project_dict(p, db, full=True)}


class CreateClipReq(BaseModel):
    title: str = "手动切片"
    start_sec: float = 0.0
    end_sec: float = 15.0
    aspect_mode: str = "vertical_blur"
    burn_subtitles: bool = True
    subtitle_style: str = "classic_white"


@router.post("/projects/{pid}/clips")
def create_clip(pid: int, req: CreateClipReq, db: Session = Depends(get_db)):
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404)
    st = max(0.0, float(req.start_sec))
    en = max(st + 0.5, float(req.end_sec))
    if p.duration_sec and en > p.duration_sec:
        en = p.duration_sec
    pos = db.query(VideoClip).filter_by(project_id=pid).count()
    c = VideoClip(
        project_id=pid,
        position=pos,
        title=(req.title or f"手动切片 {pos + 1}")[:60],
        clip_source="manual",
        start_sec=round(st, 2),
        end_sec=round(en, 2),
        aspect_mode=req.aspect_mode,
        burn_subtitles=req.burn_subtitles,
        subtitle_style=req.subtitle_style,
        status="planned",
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _clip_dict(c)


class PatchClipReq(BaseModel):
    title: str | None = None
    hook: str | None = None
    caption_copy: str | None = None
    hashtags: list[str] | None = None
    start_sec: float | None = None
    end_sec: float | None = None
    hook_start_sec: float | None = None
    hook_end_sec: float | None = None
    prepend_hook: bool | None = None
    remove_silence: bool | None = None
    speed: float | None = None
    top_banner_text: str | None = None
    aspect_mode: str | None = None
    burn_subtitles: bool | None = None
    subtitle_style: str | None = None


@router.patch("/clips/{cid}")
def patch_clip(cid: int, req: PatchClipReq, db: Session = Depends(get_db)):
    c = db.get(VideoClip, cid)
    if not c:
        raise HTTPException(404)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    if c.end_sec <= c.start_sec:
        c.end_sec = c.start_sec + 1.0
    db.commit()
    db.refresh(c)
    return _clip_dict(c)


@router.delete("/clips/{cid}")
def delete_clip(cid: int, db: Session = Depends(get_db)):
    c = db.get(VideoClip, cid)
    if not c:
        raise HTTPException(404)
    for fp in (c.output_path, c.srt_path, c.thumb_path):
        if fp:
            Path(fp).unlink(missing_ok=True)
    db.delete(c)
    db.commit()
    return {"ok": True}


@router.post("/clips/{cid}/render")
def start_render_clip(cid: int, sync: bool = False, db: Session = Depends(get_db)):
    c = db.get(VideoClip, cid)
    if not c:
        raise HTTPException(404)
    if sync:
        res = renderer.render_clip(cid)
        db.refresh(c)
        return {**res, "clip": _clip_dict(c)}
    c.status = "rendering"
    c.error = ""
    db.commit()
    threading.Thread(target=renderer.render_clip, args=(cid,), daemon=True).start()
    return {"ok": True, "clip_id": cid}


@router.post("/projects/{pid}/render-all")
def start_render_all(pid: int, db: Session = Depends(get_db)):
    p = db.get(VideoProject, pid)
    if not p:
        raise HTTPException(404)
    if p.status in ("downloading", "analyzing", "rendering"):
        raise HTTPException(409, "当前任务正在执行中，请稍候")
    p.status = "rendering"
    p.progress = 5
    p.progress_msg = "准备批量渲染…"
    db.commit()
    threading.Thread(target=renderer.render_all_clips, args=(pid,), daemon=True).start()
    return {"ok": True, "project_id": pid}


@router.post("/projects/{pid}/open-folder")
def open_output_folder(pid: int):
    out_dir = PROJECTS_DIR / f"video_{pid}" / "clips"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        if hasattr(os, "startfile"):
            os.startfile(str(out_dir))
    except Exception:
        pass
    return {"ok": True, "path": str(out_dir)}


@router.post("/projects/{pid}/export-jianying")
def export_jianying(pid: int):
    try:
        zp = jianying_export.export_project_jianying_draft(pid)
        return {"ok": True, "download_url": media_url(str(zp)), "path": str(zp)}
    except ValueError as e:
        raise HTTPException(404, str(e))


def _style_dict(t: VideoStyleTemplate) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "source_type": t.source_type,
        "source_url": t.source_url,
        "thumb_url": media_url(t.thumb_path) if t.thumb_path else "",
        "duration_sec": t.duration_sec,
        "width": t.width,
        "height": t.height,
        "avg_shot_sec": t.avg_shot_sec,
        "cut_count": t.cut_count,
        "speech_cpm": t.speech_cpm,
        "silence_ratio": t.silence_ratio,
        "hook_type": t.hook_type,
        "hook_formula": t.hook_formula,
        "pacing_label": t.pacing_label,
        "narrative_blocks": t.narrative_blocks or [],
        "recommended_config": t.recommended_config or {},
        "imitation_prompt": t.imitation_prompt,
        "analysis_summary": t.analysis_summary,
        "status": t.status,
        "error": t.error,
        "created_at": to_bj_iso(t.created_at),
    }


@router.get("/style-templates")
def list_style_templates(db: Session = Depends(get_db)):
    style_analyzer.ensure_builtin_templates()
    rows = db.query(VideoStyleTemplate).order_by(VideoStyleTemplate.source_type == "builtin", VideoStyleTemplate.id.desc()).all()
    return [_style_dict(t) for t in rows]


@router.get("/style-templates/{tid}")
def get_style_template(tid: int, db: Session = Depends(get_db)):
    t = db.get(VideoStyleTemplate, tid)
    if not t:
        raise HTTPException(404, "模仿风格模板不存在")
    return _style_dict(t)


@router.post("/style-templates/upload")
async def upload_style_template(
    file: UploadFile = File(...),
    name: str = Form(""),
    db: Session = Depends(get_db),
):
    orig = Path(file.filename or "ref.mp4")
    ext = orig.suffix.lower() or ".mp4"
    t = VideoStyleTemplate(
        name=(name or orig.stem or "参考爆款视频")[:120],
        source_type="upload",
        status="analyzing",
    )
    db.add(t)
    db.flush()
    sdir = PROJECTS_DIR / f"style_{t.id}"
    sdir.mkdir(parents=True, exist_ok=True)
    target = sdir / f"ref{ext}"
    with target.open("wb") as out_f:
        while True:
            chunk = await file.read(1024 * 512)
            if not chunk:
                break
            out_f.write(chunk)
    t.video_path = str(target)
    db.commit()
    db.refresh(t)
    threading.Thread(target=style_analyzer.analyze_reference_video, args=(t.id,), daemon=True).start()
    return _style_dict(t)


class StyleUrlReq(BaseModel):
    url: str
    name: str = ""


def _bg_style_url(tid: int, url: str) -> None:
    try:
        sdir = PROJECTS_DIR / f"style_{tid}"
        downloaded, dl_title = probe.download_video_from_url(url, sdir)
        with session_scope() as db:
            t = db.get(VideoStyleTemplate, tid)
            if t:
                t.video_path = str(downloaded)
                if not t.name or t.name == "爆款视频拉片中…":
                    t.name = dl_title[:120]
        style_analyzer.analyze_reference_video(tid)
    except Exception as e:
        with session_scope() as db:
            t = db.get(VideoStyleTemplate, tid)
            if t:
                t.status = "error"
                t.error = redact(str(e))[:400]


@router.post("/style-templates/import-url")
def import_style_url(req: StyleUrlReq, db: Session = Depends(get_db)):
    u = (req.url or "").strip()
    if not u.startswith(("http://", "https://")):
        raise HTTPException(422, "请输入有效的视频链接")
    t = VideoStyleTemplate(
        name=(req.name or "爆款视频拉片中…")[:120],
        source_type="url",
        source_url=u,
        status="analyzing",
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    threading.Thread(target=_bg_style_url, args=(t.id, u), daemon=True).start()
    return _style_dict(t)


@router.post("/style-templates/from-viral/{case_id}")
def style_from_viral(case_id: int, db: Session = Depends(get_db)):
    vc = db.get(ViralCase, case_id)
    if not vc:
        raise HTTPException(404, "爆款案例不存在")
    ma = vc.media_assets or {}
    src = Path(str(ma.get("video_local_path") or ""))
    if not src.is_file():
        raise HTTPException(400, "该爆款案例本地未缓存视频文件")
    t = VideoStyleTemplate(
        name=(vc.title or f"爆款模仿 #{vc.id}")[:120],
        source_type="viral_case",
        source_url=vc.note_url or "",
        status="analyzing",
    )
    db.add(t)
    db.flush()
    sdir = PROJECTS_DIR / f"style_{t.id}"
    sdir.mkdir(parents=True, exist_ok=True)
    target = sdir / f"ref{src.suffix or '.mp4'}"
    shutil.copy2(src, target)
    t.video_path = str(target)
    db.commit()
    db.refresh(t)
    threading.Thread(target=style_analyzer.analyze_reference_video, args=(t.id,), daemon=True).start()
    return _style_dict(t)


@router.delete("/style-templates/{tid}")
def delete_style_template(tid: int, db: Session = Depends(get_db)):
    t = db.get(VideoStyleTemplate, tid)
    if not t:
        raise HTTPException(404)
    if t.source_type == "builtin":
        raise HTTPException(400, "内置模板不可删除")
    db.delete(t)
    db.commit()
    sdir = PROJECTS_DIR / f"style_{tid}"
    if sdir.exists():
        shutil.rmtree(sdir, ignore_errors=True)
    return {"ok": True}
