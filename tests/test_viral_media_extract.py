from __future__ import annotations
import subprocess
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.services.viral.media_extractor import (  # noqa: E402
    extract_video_content,
    find_ffmpeg,
    probe_media_streams,
)
from backend.services.viral.service import _download_video_candidates  # noqa: E402


def _make_slide(path: Path, bg: str, line1: str, line2: str):
    im = Image.new("RGB", (720, 960), bg)
    d = ImageDraw.Draw(im)
    f = None
    for fp in (
        "C:/Windows/Fonts/msyhbd.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ):
        if Path(fp).exists():
            try:
                f = ImageFont.truetype(fp, 36)
                break
            except Exception:
                pass
    if f is None:
        f = ImageFont.load_default()
    d.text((40, 120), line1, fill="#111111", font=f)
    d.text((40, 220), line2, fill="#E11D48", font=f)
    im.save(path)


def test_upload_image_and_aligned_speech_video_extraction(tmp_path: Path):
    ff = find_ffmpeg()
    assert ff is not None, "ffmpeg should be available"

    # 1. Create 2 distinct slides
    s1 = tmp_path / "slide1.png"
    s2 = tmp_path / "slide2.png"
    _make_slide(s1, "#FFFFFF", "第一步 用Cursor开发AI小程序", "三天完成基础页面与接口")
    _make_slide(s2, "#FEF3C7", "第二步 开通微信流量主广告", "激励视频实现月入5000元")

    # 2. Generate real spoken Chinese WAV via Windows SAPI
    wav_path = tmp_path / "speech.wav"
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$sp = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$sp.SetOutputToWaveFile('{wav_path}'); "
        "$sp.Speak('第一步，使用人工智能编程工具开发微信小程序。第二步，开通微信流量主广告实现月入五千元。'); "
        "$sp.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True, timeout=30)
    assert wav_path.exists() and wav_path.stat().st_size > 10_000

    # 3. Combine slide1 (first 4.5s) + slide2 (rest) with the spoken WAV into an MP4
    v1 = tmp_path / "v1.mp4"
    v2 = tmp_path / "v2.mp4"
    cat_txt = tmp_path / "cat.txt"
    vid_path = tmp_path / "aligned_demo.mp4"
    subprocess.run([ff, "-y", "-loop", "1", "-t", "4.5", "-i", str(s1), "-pix_fmt", "yuv420p", "-r", "15", str(v1)], check=True, capture_output=True)
    subprocess.run([ff, "-y", "-loop", "1", "-t", "6.0", "-i", str(s2), "-pix_fmt", "yuv420p", "-r", "15", str(v2)], check=True, capture_output=True)
    cat_txt.write_text(f"file '{v1.as_posix()}'\nfile '{v2.as_posix()}'\n", encoding="utf-8")
    subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(cat_txt), "-i", str(wav_path), "-c:v", "libx264", "-c:a", "aac", "-shortest", str(vid_path)], check=True, capture_output=True)

    with TestClient(app) as c:
        # Image case
        c1 = c.post("/api/viral/cases", json={"title": "图片案例测试", "raw_content": "正文较短", "auto_analyze": False}).json()
        with open(s1, "rb") as fh:
            up1 = c.post(f"/api/viral/cases/{c1['id']}/upload-media", files=[("files", ("slide1.png", fh, "image/png"))])
        assert up1.status_code == 200
        j1 = up1.json()
        assert j1["media_type"] == "image"
        assert "小程序" in j1["extracted_media_text"] or "Cursor" in j1["extracted_media_text"]

        # Video case with real speech + 2 distinct scene slides
        c2 = c.post("/api/viral/cases", json={"title": "视频帧语音对齐测试", "raw_content": "详见视频内容", "auto_analyze": False}).json()
        with open(vid_path, "rb") as fh:
            up2 = c.post(f"/api/viral/cases/{c2['id']}/upload-media", files=[("files", ("aligned_demo.mp4", fh, "video/mp4"))])
        assert up2.status_code == 200
        j2 = up2.json()
        vid = j2["media_assets"]["video"]
        assert j2["media_type"] == "video"
        assert vid["duration_sec"] >= 7.0
        assert vid["asr_mode"] == "faster_whisper"
        assert len(vid["keyframes"]) >= 2
        assert len(vid["timeline"]) >= 2
        assert any(any(w in row["speech_text"] for w in ("小程序", "微信", "广告", "五千", "人工智能", "开发")) for row in vid["timeline"])
        assert any(any(w in row["frame_text"] for w in ("Cursor", "小程序", "流量主", "5000")) for row in vid["timeline"])
        assert "【画面帧 ↔ 语音逐段对照】" in j2["extracted_media_text"]

        # Cleanup
        assert c.delete(f"/api/viral/cases/{c1['id']}?confirm=true").status_code == 200
        assert c.delete(f"/api/viral/cases/{c2['id']}?confirm=true").status_code == 200


def test_dash_split_stream_mux_and_parallel_extraction(tmp_path: Path):
    ff = find_ffmpeg()
    assert ff is not None, "ffmpeg should be available"

    s1 = tmp_path / "slide1.png"
    s2 = tmp_path / "slide2.png"
    _make_slide(s1, "#FFFFFF", "第一步 用Cursor开发AI小程序", "三天完成基础页面与接口")
    _make_slide(s2, "#FEF3C7", "第二步 开通微信流量主广告", "激励视频实现月入5000元")

    wav_path = tmp_path / "speech.wav"
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$sp = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$sp.SetOutputToWaveFile('{wav_path}'); "
        "$sp.Speak('第一步，使用人工智能编程工具开发微信小程序。第二步，开通微信流量主广告实现月入五千元。'); "
        "$sp.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True, timeout=30)

    v1 = tmp_path / "v1.mp4"
    v2 = tmp_path / "v2.mp4"
    cat_txt = tmp_path / "cat.txt"
    full_vid = tmp_path / "full.mp4"
    subprocess.run([ff, "-y", "-loop", "1", "-t", "4.5", "-i", str(s1), "-pix_fmt", "yuv420p", "-r", "15", str(v1)], check=True, capture_output=True)
    subprocess.run([ff, "-y", "-loop", "1", "-t", "6.0", "-i", str(s2), "-pix_fmt", "yuv420p", "-r", "15", str(v2)], check=True, capture_output=True)
    cat_txt.write_text(f"file '{v1.as_posix()}'\nfile '{v2.as_posix()}'\n", encoding="utf-8")
    subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(cat_txt), "-i", str(wav_path), "-c:v", "libx264", "-c:a", "aac", "-shortest", str(full_vid)], check=True, capture_output=True)

    video_only = tmp_path / "dash_video.mp4"
    audio_only = tmp_path / "dash_audio.mp4"
    subprocess.run([ff, "-y", "-i", str(full_vid), "-c:v", "copy", "-an", str(video_only)], check=True, capture_output=True)
    subprocess.run([ff, "-y", "-i", str(full_vid), "-vn", "-c:a", "copy", str(audio_only)], check=True, capture_output=True)

    assert probe_media_streams(ff, video_only) == (True, False)
    assert probe_media_streams(ff, audio_only) == (False, True)

    url_map = {
        "https://sns-video-bd.xhscdn.com/dash_video.mp4": video_only.read_bytes(),
        "https://sns-video-bd.xhscdn.com/dash_audio.mp4": audio_only.read_bytes(),
    }

    class _MockResp:
        def __init__(self, data: bytes | None):
            self.ok = data is not None
            self._data = data or b""

        def body(self) -> bytes:
            return self._data

    class _MockReq:
        def get(self, url: str, headers=None, timeout=None):
            return _MockResp(url_map.get(url))

    class _MockPg:
        request = _MockReq()

    case_dir = tmp_path / "case_dash"
    case_dir.mkdir(parents=True, exist_ok=True)
    muxed = _download_video_candidates(_MockPg(), case_dir, list(url_map.keys()))
    assert muxed is not None and muxed.exists()
    assert probe_media_streams(ff, muxed) == (True, True)

    res = extract_video_content(muxed, case_dir)
    assert res["has_video"] is True
    assert res["has_audio"] is True
    assert len(res["keyframes"]) >= 2
    assert len(res["segments"]) >= 1
    assert res["asr_mode"] == "faster_whisper"
    assert len(res["timeline"]) >= 2
