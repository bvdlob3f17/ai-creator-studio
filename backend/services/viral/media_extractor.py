"""Extract complete content from Xiaohongshu images & videos (scene keyframes <-> timestamped speech)."""
from __future__ import annotations
import base64
import io
import logging
import os
import re
import shutil
import subprocess
import time as _time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from PIL import Image, ImageChops

from backend.core.config import ASSETS_DIR, DATA_DIR, redact
from backend.providers import llm_provider as llm

log = logging.getLogger("viral.media")

def find_ffmpeg() -> str | None:
    env_ff = os.environ.get("FFMPEG_PATH", "").strip()
    if env_ff and Path(env_ff).is_file():
        return env_ff
    p = shutil.which("ffmpeg")
    if p:
        return p
    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for cand in winget_root.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
            if cand.is_file():
                return str(cand)
    return None


def _media_url(path: Path) -> str:
    try:
        rel = path.resolve().relative_to(DATA_DIR.resolve())
        return "/media/" + rel.as_posix()
    except Exception:
        return ""


def _fmt_ts(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def _vision_model(cfg: dict) -> tuple[str, str]:
    prov = cfg["provider"]
    base = (cfg.get("base_url") or "").lower()
    extra = cfg.get("extra") or {}
    if extra.get("vision_model"):
        return prov, extra["vision_model"]
    if "bigmodel.cn" in base:
        return prov, "glm-4v-flash"
    if "openai.com" in base:
        return prov, "gpt-4o-mini"
    if prov == "anthropic":
        return prov, cfg.get("model") or "claude-3-5-sonnet-latest"
    return prov, cfg.get("model") or "gpt-4o-mini"


def _encode_jpeg_b64(img_path: Path, max_side: int = 1280) -> str:
    with Image.open(img_path) as im:
        im = im.convert("RGB")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85)
        return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_image_via_vision(img_path: Path, prompt: str) -> str:
    cfg = llm.get_config("llm")
    if not cfg or not cfg.get("key") or cfg["provider"] in llm.CLI_PROVIDERS:
        raise RuntimeError("无可用的多模态视觉 HTTP API")
    prov, vmodel = _vision_model(cfg)
    b64 = _encode_jpeg_b64(img_path)
    if prov == "anthropic":
        r = httpx.post(
            cfg["base_url"].rstrip("/") + "/v1/messages",
            timeout=60,
            headers={"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
            json={
                "model": vmodel,
                "max_tokens": 900,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                        {"type": "text", "text": prompt},
                    ],
                }],
            },
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", [])).strip()

    for attempt in range(2):
        r = httpx.post(
            cfg["base_url"].rstrip("/") + "/chat/completions",
            timeout=60,
            headers={"Authorization": f"Bearer {cfg['key']}"},
            json={
                "model": vmodel,
                "temperature": 0.2,
                "max_tokens": 900,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                        {"type": "text", "text": prompt},
                    ],
                }],
            },
        )
        if r.status_code == 429 and attempt == 0:
            _time.sleep(2.5)
            continue
        r.raise_for_status()
        return (r.json()["choices"][0]["message"]["content"] or "").strip()
    return ""


_OCR_ENGINE = None


def _extract_image_via_ocr(img_path: Path) -> str:
    global _OCR_ENGINE
    from rapidocr_onnxruntime import RapidOCR
    if _OCR_ENGINE is None:
        _OCR_ENGINE = RapidOCR()
    res, _ = _OCR_ENGINE(str(img_path))
    if not res:
        return ""
    return "\n".join(str(line[1]).strip() for line in res if line and len(line) >= 2 and str(line[1]).strip())


def extract_image_text(img_path: Path, prompt: str = "", prefer_ocr: bool = False) -> tuple[str, str]:
    """Return (extracted_text, mode). Never raises on missing OCR/Vision."""
    if prefer_ocr:
        try:
            txt = _extract_image_via_ocr(img_path)
            if txt:
                return txt, "rapidocr"
        except Exception:
            pass

    q = prompt or (
        "请准确提取这张图片中的全部文字、数据截图、AI工具名称、产品界面信息及核心要点。"
        "只输出图片里真实存在的内容，用简洁中文分条整理；如果图片几乎没有文字，简要描述画面展示的核心内容。"
    )
    try:
        txt = _extract_image_via_vision(img_path, q)
        if txt:
            return txt, "vision_llm"
    except Exception as e:
        log.warning("vision extract failed for %s: %s", img_path.name, redact(str(e))[:160])

    if not prefer_ocr:
        try:
            txt = _extract_image_via_ocr(img_path)
            if txt:
                return txt, "rapidocr"
        except Exception:
            pass
    return "", "none"


def extract_images_content(image_paths: list[Path], max_images: int = 9) -> dict:
    items = []
    modes = set()
    texts = []
    for idx, p in enumerate(image_paths[:max_images], 1):
        if not p.exists():
            continue
        txt, mode = extract_image_text(p)
        modes.add(mode)
        items.append({"local_path": str(p), "media_url": _media_url(p), "text": txt})
        if txt:
            texts.append(f"[图片{idx}] {txt}")
    vmode = "vision_llm" if "vision_llm" in modes else ("rapidocr" if "rapidocr" in modes else "none")
    return {"items": items, "combined_text": "\n\n".join(texts), "vision_mode": vmode}


def _video_duration(ffmpeg_exe: str, video_path: Path) -> float:
    ffprobe = str(Path(ffmpeg_exe).with_name("ffprobe.exe" if ffmpeg_exe.endswith(".exe") else "ffprobe"))
    if Path(ffprobe).exists():
        try:
            r = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                capture_output=True, text=True, timeout=15,
            )
            if r.returncode == 0 and r.stdout.strip():
                return float(r.stdout.strip())
        except Exception:
            pass
    try:
        r = subprocess.run([ffmpeg_exe, "-i", str(video_path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def probe_media_streams(ffmpeg_exe: str, media_path: Path) -> tuple[bool, bool]:
    """Detect whether media_path contains video and/or audio streams -> (has_video, has_audio)."""
    if not media_path.exists() or media_path.stat().st_size == 0:
        return False, False
    ffprobe = str(Path(ffmpeg_exe).with_name("ffprobe.exe" if ffmpeg_exe.endswith(".exe") else "ffprobe"))
    if Path(ffprobe).exists():
        try:
            r = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)],
                capture_output=True, text=True, timeout=15,
            )
            if r.returncode == 0:
                types = {line.strip().lower() for line in (r.stdout or "").splitlines() if line.strip()}
                if types:
                    return ("video" in types), ("audio" in types)
        except Exception:
            pass
    try:
        r = subprocess.run([ffmpeg_exe, "-i", str(media_path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        err = r.stderr or ""
        has_v = bool(re.search(r"Stream #\d+:\d+.*?:\s*Video:", err))
        has_a = bool(re.search(r"Stream #\d+:\d+.*?:\s*Audio:", err))
        return has_v, has_a
    except Exception:
        return False, False


def _frame_thumb(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("L").resize((32, 32))


def _mean_diff(a: Image.Image, b: Image.Image) -> float:
    diff = ImageChops.difference(a, b)
    px = list(diff.get_flattened_data() if hasattr(diff, "get_flattened_data") else diff.getdata())
    return sum(px) / max(1, len(px))


def extract_video_keyframes_with_timestamps(ffmpeg_exe: str, video_path: Path, frames_dir: Path, duration_sec: float, max_frames: int = 30) -> tuple[list[dict], str]:
    """Extract scene-change + periodic keyframes with exact timestamps and OCR text."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in frames_dir.glob("frame_*.jpg"):
        old.unlink(missing_ok=True)

    # Scene change > 0.22 OR at least one frame every 8s
    vf = "select='eq(n,0)+gt(scene,0.22)+gte(t-prev_selected_t,8)',showinfo,scale='min(1280,iw)':-2"
    proc = subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(video_path), "-vf", vf, "-vsync", "vfr", "-q:v", "3", str(frames_dir / "frame_%03d.jpg")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    pts_times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", proc.stderr or "")]
    raw_files = sorted(frames_dir.glob("frame_*.jpg"))

    if not raw_files:
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(video_path), "-vf", "fps=1/5,scale='min(1280,iw)':-2", "-frames:v", str(max_frames), "-q:v", "3", str(frames_dir / "frame_%03d.jpg")],
            capture_output=True, timeout=60,
        )
        raw_files = sorted(frames_dir.glob("frame_*.jpg"))
        pts_times = [i * 5.0 for i in range(len(raw_files))]

    # Pair files with timestamps
    paired = []
    for idx, f in enumerate(raw_files):
        ts = pts_times[idx] if idx < len(pts_times) else (idx * (duration_sec / max(1, len(raw_files))))
        paired.append((ts, f))

    # Perceptual deduplication for static consecutive frames
    kept: list[tuple[float, Path]] = []
    last_thumb = None
    last_ts = -999.0
    for ts, f in paired:
        try:
            th = _frame_thumb(f)
            if last_thumb is not None and _mean_diff(last_thumb, th) < 4.5 and (ts - last_ts) < 12.0:
                f.unlink(missing_ok=True)
                continue
            last_thumb = th
            last_ts = ts
            kept.append((ts, f))
        except Exception:
            kept.append((ts, f))

    # Uniformly downsample if > max_frames while keeping first & last
    if len(kept) > max_frames:
        step = (len(kept) - 1) / (max_frames - 1)
        pick_idx = {round(i * step) for i in range(max_frames)}
        new_kept = []
        for i, item in enumerate(kept):
            if i in pick_idx:
                new_kept.append(item)
            else:
                item[1].unlink(missing_ok=True)
        kept = new_kept

    keyframes = []
    modes = set()
    for ts, f in kept:
        txt, mode = extract_image_text(f, prefer_ocr=True)
        modes.add(mode)
        keyframes.append({
            "timestamp_sec": round(ts, 2),
            "time_label": _fmt_ts(ts),
            "local_path": str(f),
            "media_url": _media_url(f),
            "text": txt,
        })
    vmode = "rapidocr" if "rapidocr" in modes else ("vision_llm" if "vision_llm" in modes else "none")
    return keyframes, vmode


_WHISPER_MODEL = None


def _get_whisper_model():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    from faster_whisper import WhisperModel
    model_name = os.environ.get("WHISPER_MODEL", "base")
    cache_dir = ASSETS_DIR / "models" / "whisper"
    cache_dir.mkdir(parents=True, exist_ok=True)
    _WHISPER_MODEL = WhisperModel(model_name, device="cpu", compute_type="int8", download_root=str(cache_dir))
    return _WHISPER_MODEL


def transcribe_video_audio(ffmpeg_exe: str, video_path: Path, audio_dir: Path) -> tuple[list[dict], str, str]:
    """Return (segments[{start, end, time, text}], full_transcript, asr_mode)."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    for old in audio_dir.glob("*"):
        if old.is_file():
            old.unlink(missing_ok=True)

    full_wav = audio_dir / "full.wav"
    subprocess.run(
        [ffmpeg_exe, "-y", "-t", "900", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", str(full_wav)],
        capture_output=True, timeout=90,
    )
    if not full_wav.exists() or full_wav.stat().st_size < 1000:
        return [], "", "none"

    # 1. Local faster-whisper (timestamped, zero 429) — pass numpy float32 PCM to bypass PyAV open()
    try:
        import wave
        import numpy as np
        with wave.open(str(full_wav), "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
        audio_arr = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        model = _get_whisper_model()
        segs_iter, _ = model.transcribe(
            audio_arr,
            language="zh",
            vad_filter=True,
            beam_size=3,
            initial_prompt="以下是普通话AI产品、编程开发与商业变现案例分享，包含标点符号。",
        )
        segments = []
        for s in segs_iter:
            txt = (s.text or "").strip()
            if txt:
                segments.append({
                    "start": round(float(s.start), 2),
                    "end": round(float(s.end), 2),
                    "time": f"{_fmt_ts(s.start)}-{_fmt_ts(s.end)}",
                    "text": txt,
                })
        transcript = "\n".join(f"[{sg['time']}] {sg['text']}" for sg in segments)
        return segments, transcript, "faster_whisper"
    except Exception as e:
        log.warning("faster-whisper failed, falling back to HTTP ASR: %s", redact(str(e))[:200])

    # 2. Fallback: HTTP ASR in 55s chunks
    subprocess.run(
        [ffmpeg_exe, "-y", "-t", "330", "-i", str(full_wav), "-f", "segment", "-segment_time", "55", str(audio_dir / "chunk_%02d.wav")],
        capture_output=True, timeout=60,
    )
    chunks = sorted(audio_dir.glob("chunk_*.wav"))[:6]
    cfg = llm.get_config("llm")
    if not cfg or not cfg.get("key") or cfg["provider"] in llm.CLI_PROVIDERS or cfg["provider"] == "anthropic":
        return [], "", "none"
    base = cfg["base_url"].rstrip("/")
    asr_model = "glm-asr-2512" if "bigmodel.cn" in base.lower() else "whisper-1"
    segments = []
    for idx, ch in enumerate(chunks):
        try:
            with open(ch, "rb") as fh:
                r = httpx.post(base + "/audio/transcriptions", timeout=90, headers={"Authorization": f"Bearer {cfg['key']}"}, data={"model": asr_model}, files={"file": (ch.name, fh, "audio/wav")})
            r.raise_for_status()
            t = (r.json().get("text") or "").strip()
            if t:
                st, en = idx * 55.0, (idx + 1) * 55.0
                segments.append({"start": st, "end": en, "time": f"{_fmt_ts(st)}-{_fmt_ts(en)}", "text": t})
        except Exception as e:
            log.warning("ASR chunk %s failed: %s", ch.name, redact(str(e))[:160])
    transcript = "\n".join(f"[{sg['time']}] {sg['text']}" for sg in segments)
    return segments, transcript, ("asr_api" if segments else "none")


def align_frames_and_speech(keyframes: list[dict], segments: list[dict], duration_sec: float) -> list[dict]:
    """Pair each keyframe time window [t_i, t_{i+1}) with the spoken segments occurring in it."""
    if not keyframes and not segments:
        return []
    if not keyframes:
        return [{
            "index": 1,
            "start_sec": 0.0,
            "end_sec": round(duration_sec, 2),
            "time_label": f"00:00 - {_fmt_ts(duration_sec)}",
            "frame_media_url": "",
            "frame_text": "",
            "speech_text": " ".join(s["text"] for s in segments),
            "speech_segments": segments,
        }]

    timeline = []
    for i, kf in enumerate(keyframes):
        start_s = float(kf["timestamp_sec"])
        end_s = float(keyframes[i + 1]["timestamp_sec"]) if i + 1 < len(keyframes) else max(duration_sec, start_s + 1.0)
        matched = []
        for sg in segments:
            mid = (sg["start"] + sg["end"]) / 2.0
            in_win = (start_s <= mid < end_s) or (i == len(keyframes) - 1 and mid >= start_s) or (i == 0 and mid < start_s)
            if in_win:
                matched.append(sg)
        timeline.append({
            "index": i + 1,
            "start_sec": round(start_s, 2),
            "end_sec": round(end_s, 2),
            "time_label": f"{_fmt_ts(start_s)} - {_fmt_ts(end_s)}",
            "frame_media_url": kf["media_url"],
            "frame_text": kf["text"],
            "speech_text": " ".join(s["text"] for s in matched),
            "speech_segments": matched,
        })
    return timeline


def extract_video_content(video_path: Path, out_dir: Path) -> dict:
    """Extract scene keyframes + timestamped Chinese speech + aligned storyboard timeline."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ff = find_ffmpeg()
    if not ff:
        return {
            "local_path": str(video_path),
            "media_url": _media_url(video_path),
            "duration_sec": 0,
            "has_video": False,
            "has_audio": False,
            "transcript": "",
            "segments": [],
            "keyframes": [],
            "timeline": [],
            "combined_text": "",
            "asr_mode": "none",
            "vision_mode": "none",
            "error": "未找到 ffmpeg",
        }

    dur = _video_duration(ff, video_path)
    has_video, has_audio = probe_media_streams(ff, video_path)

    keyframes: list[dict] = []
    vmode = "none"
    segments: list[dict] = []
    transcript = ""
    asr_mode = "none"

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_v = (
            pool.submit(extract_video_keyframes_with_timestamps, ff, video_path, out_dir / "keyframes", dur)
            if has_video
            else None
        )
        fut_a = (
            pool.submit(transcribe_video_audio, ff, video_path, out_dir / "audio")
            if has_audio
            else None
        )
        if fut_v is not None:
            keyframes, vmode = fut_v.result()
        if fut_a is not None:
            segments, transcript, asr_mode = fut_a.result()

    timeline = align_frames_and_speech(keyframes, segments, dur)

    lines = [f"【视频时长】{_fmt_ts(dur)}（共提取 {len(keyframes)} 个关键画面帧，{len(segments)} 段语音，ASR={asr_mode}，画面={vmode}）"]
    if timeline:
        lines.append("【画面帧 ↔ 语音逐段对照】")
        for item in timeline:
            lines.append(f"[{item['time_label']}]")
            if item["frame_text"]:
                lines.append(f"  画面文字：{item['frame_text'].replace(chr(10), ' / ')}")
            if item["speech_text"]:
                lines.append(f"  口播内容：{item['speech_text']}")
    if transcript:
        lines.append(f"【完整口播逐字稿】\n{transcript}")

    return {
        "local_path": str(video_path),
        "media_url": _media_url(video_path),
        "duration_sec": round(dur, 1),
        "has_video": has_video,
        "has_audio": has_audio,
        "transcript": transcript,
        "segments": segments,
        "keyframes": keyframes,
        "timeline": timeline,
        "combined_text": "\n\n".join(lines),
        "asr_mode": asr_mode,
        "vision_mode": vmode,
        "error": "" if (has_video or has_audio) else "视频文件不包含有效画面或音频流",
    }
