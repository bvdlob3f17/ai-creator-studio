"""Export Video Clipper projects as JianyingPro (剪映) compatible draft packages."""
from __future__ import annotations
import json
import uuid
import zipfile
from pathlib import Path

from backend.core.config import PROJECTS_DIR
from backend.database.session import session_scope
from backend.models.tables import VideoClip, VideoProject


def export_project_jianying_draft(project_id: int) -> Path:
    """Create a Jianying draft zip (draft_content.json, draft_meta_info.json, clips & SRTs)."""
    with session_scope() as db:
        proj = db.get(VideoProject, project_id)
        if not proj:
            raise ValueError("视频工程不存在")
        clips = db.query(VideoClip).filter_by(project_id=project_id).order_by(VideoClip.position, VideoClip.id).all()
        proj_title = proj.title or f"video_{project_id}"
        src_video = Path(proj.video_path) if proj.video_path else None

    draft_id = uuid.uuid4().hex.upper()
    proj_dir = PROJECTS_DIR / f"video_{project_id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    zip_path = proj_dir / f"jianying_draft_{project_id}.zip"

    video_materials: list[dict] = []
    video_segments: list[dict] = []
    manifest_clips: list[dict] = []

    timeline_us = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, c in enumerate(clips, 1):
            use_rendered = bool(c.output_path and Path(c.output_path).is_file())
            media_file = Path(c.output_path) if use_rendered else src_video
            mat_id = uuid.uuid4().hex.upper()
            rel_media = f"materials/{media_file.name}" if (media_file and media_file.is_file()) else ""
            if media_file and media_file.is_file():
                if rel_media not in zf.namelist():
                    zf.write(media_file, arcname=rel_media)
            if c.srt_path and Path(c.srt_path).is_file():
                zf.write(c.srt_path, arcname=f"subtitles/clip_{c.id}.srt")

            dur_sec = max(0.5, float(c.end_sec - c.start_sec))
            dur_us = int(round(dur_sec * 1_000_000))
            src_start_us = 0 if use_rendered else int(round(max(0.0, c.start_sec) * 1_000_000))

            video_materials.append({
                "id": mat_id,
                "type": "video",
                "material_name": c.title or f"切片{idx}",
                "path": rel_media,
                "duration": dur_us,
                "width": 1080 if c.aspect_mode in ("vertical_blur", "vertical_crop") else 1920,
                "height": 1920 if c.aspect_mode in ("vertical_blur", "vertical_crop") else 1080,
            })
            video_segments.append({
                "id": uuid.uuid4().hex.upper(),
                "material_id": mat_id,
                "source_timerange": {"start": src_start_us, "duration": dur_us},
                "target_timerange": {"start": timeline_us, "duration": dur_us},
                "speed": float(c.speed or 1.0),
                "volume": 1.0,
            })
            timeline_us += dur_us
            manifest_clips.append({
                "id": c.id,
                "title": c.title,
                "start_sec": c.start_sec,
                "end_sec": c.end_sec,
                "aspect_mode": c.aspect_mode,
                "caption_copy": c.caption_copy,
                "hashtags": c.hashtags or [],
                "media_file": rel_media,
            })

        draft_content = {
            "id": draft_id,
            "name": proj_title,
            "version": 360000,
            "duration": timeline_us,
            "canvas_config": {"width": 1080, "height": 1920, "ratio": "9:16"},
            "materials": {"videos": video_materials, "texts": []},
            "tracks": [
                {"id": uuid.uuid4().hex.upper(), "type": "video", "segments": video_segments},
            ],
        }
        draft_meta = {
            "draft_id": draft_id,
            "draft_name": proj_title,
            "tm_duration": timeline_us,
            "draft_fold_path": "",
        }
        zf.writestr("draft_content.json", json.dumps(draft_content, ensure_ascii=False, indent=2))
        zf.writestr("draft_meta_info.json", json.dumps(draft_meta, ensure_ascii=False, indent=2))
        zf.writestr("clips_manifest.json", json.dumps(manifest_clips, ensure_ascii=False, indent=2))

    return zip_path
