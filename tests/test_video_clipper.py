"""Tests for Video Clipping Studio: real FFmpeg probe, scene cuts, SRT/ASS, 9:16 rendering, AI planner, and API."""
from __future__ import annotations

import subprocess
from pathlib import Path
from fastapi.testclient import TestClient

from backend.main import app
from backend.database.session import init_db, session_scope
from backend.models.tables import VideoClip, VideoProject, VideoStyleTemplate
from backend.providers import llm_provider as llm
from backend.services.video_clipper import analyzer, jianying_export, probe, renderer, style_analyzer
from backend.services.viral.media_extractor import find_ffmpeg


def setup_module():
    init_db()


def _make_synthetic_video(out_path: Path) -> None:
    """Create a 4-second 1280x720 synthetic MP4 with a sharp scene cut at t=2s + 440Hz audio."""
    ffmpeg = find_ffmpeg()
    assert ffmpeg, "FFmpeg is required for video clipper tests"
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "color=c=navy:s=1280x720:d=2:r=24",
        "-f", "lavfi", "-i", "color=c=crimson:s=1280x720:d=2:r=24",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-map", "2:a",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        str(out_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    assert r.returncode == 0 and out_path.is_file(), r.stderr


def test_probe_scene_cuts_and_srt_ass(tmp_path):
    vid = tmp_path / "sample.mp4"
    _make_synthetic_video(vid)

    meta = probe.probe_video_meta(vid)
    assert 3.5 <= meta["duration_sec"] <= 4.5
    assert meta["width"] == 1280 and meta["height"] == 720
    assert meta["has_video"] and meta["has_audio"]

    thumb = probe.extract_thumbnail(vid, tmp_path / "thumb.jpg", at_sec=1.0)
    assert thumb and Path(thumb).is_file()

    cuts = probe.detect_scene_cuts(vid, threshold=0.3, min_gap_sec=1.0)
    assert any(1.5 <= c <= 2.5 for c in cuts)

    segs = [
        {"start": 0.2, "end": 1.8, "text": "第一句中文测试字幕，验证自动换行与样式渲染。"},
        {"start": 2.1, "end": 3.8, "text": "第二句高光金句分享！"},
    ]
    srt = renderer.build_srt(segs, 0.0, 4.0)
    assert "00:00:00,200 --> 00:00:01,800" in srt
    assert "第一句中文测试字幕" in srt

    ass = renderer.build_ass(segs, 0.0, 4.0, 1080, 1920, style_key="highlight_yellow")
    assert "PlayResX: 1080" in ass
    assert "PlayResY: 1920" in ass
    assert "Dialogue:" in ass


def test_real_ffmpeg_render_all_aspect_modes_and_api(tmp_path):
    vid = tmp_path / "api_sample.mp4"
    _make_synthetic_video(vid)

    client = TestClient(app)
    r_env = client.get("/api/video-clipper/env")
    assert r_env.status_code == 200
    assert r_env.json()["tools"]["ffmpeg"] is True

    with vid.open("rb") as f:
        r_up = client.post("/api/video-clipper/projects/upload", files={"file": ("api_sample.mp4", f, "video/mp4")}, data={"title": "合成测试视频"})
    assert r_up.status_code == 200
    pid = r_up.json()["id"]

    try:
        # Inject synthetic transcript segments to test real ASS subtitle burn-in + SRT export
        with session_scope() as db:
            p = db.get(VideoProject, pid)
            p.transcript_segments = [
                {"start": 0.2, "end": 1.8, "text": "测试中文字幕烧录到9比16竖屏视频中。"},
                {"start": 2.0, "end": 3.5, "text": "第二段测试文案！"},
            ]

        for mode in ("original", "vertical_blur", "vertical_crop"):
            r_clip = client.post(
                f"/api/video-clipper/projects/{pid}/clips",
                json={"title": f"切片-{mode}", "start_sec": 0.2, "end_sec": 3.4, "aspect_mode": mode, "burn_subtitles": True, "subtitle_style": "classic_white"},
            )
            assert r_clip.status_code == 200
            cid = r_clip.json()["id"]

            r_ren = client.post(f"/api/video-clipper/clips/{cid}/render?sync=true")
            assert r_ren.status_code == 200
            clip_data = r_ren.json()["clip"]
            assert clip_data["status"] == "done"
            assert clip_data["output_url"].endswith(".mp4")
            assert clip_data["srt_url"].endswith(".srt")

            with session_scope() as db:
                c_row = db.get(VideoClip, cid)
                out_meta = probe.probe_video_meta(Path(c_row.output_path))
                if mode in ("vertical_blur", "vertical_crop"):
                    assert out_meta["width"] == 1080 and out_meta["height"] == 1920
                else:
                    assert out_meta["width"] == 1280 and out_meta["height"] == 720
    finally:
        r_del = client.delete(f"/api/video-clipper/projects/{pid}?confirm=true")
        assert r_del.status_code == 200


def test_ai_highlight_planner_and_fallback(monkeypatch):
    segs = [
        {"start": 0.0, "end": 12.0, "text": "今天分享一个用 AI 做自动切片的工具。"},
        {"start": 12.5, "end": 32.0, "text": "核心原理是 Whisper 识别加 FFmpeg 剪辑。"},
    ]
    monkeypatch.setattr(llm, "llm_available", lambda: True)
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *a, **kw: {
            "clips": [
                {
                    "title": "AI自动切片核心原理",
                    "start_sec": 12.0,
                    "end_sec": 32.0,
                    "score": 94,
                    "reason": "干货密度高",
                    "hook": "剪辑效率提升10倍",
                    "caption_copy": "用 Whisper + FFmpeg 搞定长视频自动切片。",
                    "hashtags": ["AI", "剪辑", "效率工具"],
                }
            ]
        },
    )
    out = analyzer.plan_clips_ai("测试视频", 40.0, segs, [12.2], min_sec=10, max_sec=60, target_clips=3)
    assert len(out) == 1
    assert out[0]["clip_source"] == "ai_highlight"
    assert out[0]["score"] == 94

    monkeypatch.setattr(llm, "llm_available", lambda: False)
    fb = analyzer.plan_clips_ai("测试视频", 40.0, segs, [15.0, 30.0], min_sec=10, max_sec=25, target_clips=3)
    assert len(fb) >= 2
    assert all(c["clip_source"] == "scene_cut" for c in fb)


def _make_video_with_silence(out_path: Path) -> None:
    """Create a 4.5s MP4: 0-1.5s tone + 1.5-3.0s silence + 3.0-4.5s tone."""
    ffmpeg = find_ffmpeg()
    assert ffmpeg
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "color=c=teal:s=1280x720:d=4.5:r=24",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.5",
        "-f", "lavfi", "-i", "sine=frequency=660:duration=1.5",
        "-filter_complex", "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]",
        "-map", "0:v", "-map", "[a]",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        str(out_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    assert r.returncode == 0 and out_path.is_file(), r.stderr


def test_v2_silence_detection_viral_breakdown_jianying_and_all_effects(tmp_path):
    vid = tmp_path / "silence_sample.mp4"
    _make_video_with_silence(vid)

    sils = probe.detect_silences(vid, noise_db=-30.0, min_silence_sec=0.4)
    assert len(sils) >= 1
    keeps = probe.compute_keep_intervals(4.5, sils)
    assert len(keeps) >= 2

    # Test timeline remapping with hook prepend + silence removal + speed
    segs = [
        {"start": 0.1, "end": 1.4, "text": "前半段干货内容"},
        {"start": 3.1, "end": 4.4, "text": "后半段金句总结"},
    ]
    pieces = [(3.1, 4.4), *keeps]
    mapped = renderer._remap_segments_timeline(segs, pieces, speed=1.1)
    assert len(mapped) >= 2
    assert mapped[0]["start"] == 0.0

    # Test built-in templates & reference video breakdown
    style_analyzer.ensure_builtin_templates()
    client = TestClient(app)
    r_tpls = client.get("/api/video-clipper/style-templates")
    assert r_tpls.status_code == 200
    assert len(r_tpls.json()) >= 3

    with session_scope() as db:
        tpl = VideoStyleTemplate(name="测试参考爆款", source_type="upload", video_path=str(vid), status="analyzing")
        db.add(tpl)
        db.flush()
        tid = tpl.id

    try:
        style_analyzer.analyze_reference_video(tid)
        with session_scope() as db:
            t_row = db.get(VideoStyleTemplate, tid)
            assert t_row.status == "ready"
            assert t_row.silence_ratio > 0.15
            assert t_row.avg_shot_sec > 0

        # Upload project & render clip with ALL V2 effects enabled simultaneously
        with vid.open("rb") as f:
            r_up = client.post("/api/video-clipper/projects/upload", files={"file": ("silence_sample.mp4", f, "video/mp4")}, data={"title": "V2全特效测试"})
        assert r_up.status_code == 200
        pid = r_up.json()["id"]

        try:
            with session_scope() as db:
                p = db.get(VideoProject, pid)
                p.transcript_segments = segs

            r_clip = client.post(
                f"/api/video-clipper/projects/{pid}/clips",
                json={
                    "title": "全特效切片",
                    "start_sec": 0.0,
                    "end_sec": 4.5,
                    "aspect_mode": "vertical_blur",
                    "burn_subtitles": True,
                    "subtitle_style": "highlight_yellow",
                },
            )
            assert r_clip.status_code == 200
            cid = r_clip.json()["id"]

            r_patch = client.patch(
                f"/api/video-clipper/clips/{cid}",
                json={
                    "hook_start_sec": 3.0,
                    "hook_end_sec": 4.4,
                    "prepend_hook": True,
                    "remove_silence": True,
                    "speed": 1.1,
                    "top_banner_text": "AI切片实战演示",
                },
            )
            assert r_patch.status_code == 200

            r_ren = client.post(f"/api/video-clipper/clips/{cid}/render?sync=true")
            assert r_ren.status_code == 200
            assert r_ren.json()["clip"]["status"] == "done"

            with session_scope() as db:
                c_row = db.get(VideoClip, cid)
                out_meta = probe.probe_video_meta(Path(c_row.output_path))
                assert out_meta["width"] == 1080 and out_meta["height"] == 1920
                assert out_meta["has_audio"] and out_meta["has_video"]

            # Test Jianying draft export
            r_jy = client.post(f"/api/video-clipper/projects/{pid}/export-jianying")
            assert r_jy.status_code == 200
            zp = Path(r_jy.json()["path"])
            assert zp.is_file()
            import zipfile
            with zipfile.ZipFile(zp, "r") as zf:
                names = zf.namelist()
                assert "draft_content.json" in names
                assert "draft_meta_info.json" in names
        finally:
            client.delete(f"/api/video-clipper/projects/{pid}?confirm=true")
    finally:
        with session_scope() as db:
            t_del = db.get(VideoStyleTemplate, tid)
            if t_del:
                db.delete(t_del)
