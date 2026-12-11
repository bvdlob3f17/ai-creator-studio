"""FFmpeg/FFprobe metadata probing, scene cut detection, thumbnail extraction, and yt-dlp URL download."""
from __future__ import annotations
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx

from backend.services.viral.media_extractor import find_ffmpeg


def find_ffprobe() -> str | None:
    ff = find_ffmpeg()
    if ff:
        cand = Path(ff).with_name("ffprobe.exe" if ff.endswith(".exe") else "ffprobe")
        if cand.exists():
            return str(cand)
    return shutil.which("ffprobe")


def check_env() -> dict:
    return {
        "ffmpeg": bool(find_ffmpeg()),
        "ffprobe": bool(find_ffprobe()),
        "faster_whisper": bool(importlib.util.find_spec("faster_whisper")),
        "yt_dlp": bool(importlib.util.find_spec("yt_dlp")),
    }


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 2) if d else 0.0
        except Exception:
            return 0.0
    try:
        return round(float(rate_str), 2)
    except Exception:
        return 0.0


def probe_video_meta(video_path: Path) -> dict:
    """Return {duration_sec, width, height, fps, file_size, has_video, has_audio}."""
    if not video_path.exists():
        raise FileNotFoundError(f"视频文件不存在: {video_path}")
    file_size = video_path.stat().st_size
    ffprobe = find_ffprobe()
    duration = 0.0
    width = 0
    height = 0
    fps = 0.0
    has_video = False
    has_audio = False

    if ffprobe:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(video_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            fmt = data.get("format") or {}
            try:
                duration = round(float(fmt.get("duration") or 0.0), 2)
            except Exception:
                duration = 0.0
            for st in data.get("streams") or []:
                ctype = st.get("codec_type")
                if ctype == "video" and not has_video:
                    has_video = True
                    width = int(st.get("width") or 0)
                    height = int(st.get("height") or 0)
                    fps = _parse_fps(st.get("r_frame_rate") or st.get("avg_frame_rate") or "")
                    if not duration and st.get("duration"):
                        try:
                            duration = round(float(st["duration"]), 2)
                        except Exception:
                            pass
                elif ctype == "audio":
                    has_audio = True

    return {
        "duration_sec": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "file_size": file_size,
        "has_video": has_video,
        "has_audio": has_audio,
    }


def extract_thumbnail(video_path: Path, out_path: Path, at_sec: float = 1.0) -> str:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未检测到 FFmpeg")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-ss", f"{max(0.0, at_sec):.2f}", "-i", str(video_path),
        "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-q:v", "3", str(out_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    if not out_path.exists() and at_sec > 0:
        cmd[3] = "0.00"
        subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    return str(out_path) if out_path.exists() else ""


def detect_scene_cuts(video_path: Path, threshold: float = 0.32, min_gap_sec: float = 2.5) -> list[float]:
    """Detect visual scene change timestamps (seconds) using FFmpeg scene filter."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未检测到 FFmpeg")
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path), "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
    )
    raw_times = [round(float(x), 2) for x in re.findall(r"pts_time:([\d.]+)", proc.stderr or "")]
    cuts: list[float] = []
    for t in raw_times:
        if t <= 0.4:
            continue
        if not cuts or (t - cuts[-1]) >= min_gap_sec:
            cuts.append(t)
    return cuts


def download_video_from_url(url: str, out_dir: Path) -> tuple[Path, str]:
    """Download video via direct stream or yt-dlp. Returns (file_path, title)."""
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        raise ValueError("请输入以 http:// 或 https:// 开头的有效视频链接")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Direct media file URL
    if re.search(r"\.(?:mp4|mov|mkv|webm)(?:\?.*)?$", u, re.I):
        ext = re.search(r"\.(mp4|mov|mkv|webm)", u, re.I).group(1).lower()
        target = out_dir / f"source.{ext}"
        with httpx.stream("GET", u, timeout=180, follow_redirects=True) as r:
            r.raise_for_status()
            with target.open("wb") as f:
                for chunk in r.iter_bytes(chunk_size=1024 * 256):
                    f.write(chunk)
        return target, u.rsplit("/", 1)[-1].split("?")[0] or "在线视频"

    import yt_dlp

    ffmpeg = find_ffmpeg()
    ydl_opts = {
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if ffmpeg:
        ydl_opts["ffmpeg_location"] = str(Path(ffmpeg).parent)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(u, download=True)
        title = str((info or {}).get("title") or "在线导入视频")
        downloaded = Path(ydl.prepare_filename(info))
        if not downloaded.exists():
            mp4_cand = out_dir / "source.mp4"
            if mp4_cand.exists():
                downloaded = mp4_cand
            else:
                files = [p for p in out_dir.glob("source.*") if p.is_file()]
                if not files:
                    raise RuntimeError("视频下载完成但未找到输出文件")
                downloaded = files[0]
        return downloaded, title


def detect_silences(
    video_path: Path,
    noise_db: float = -32.0,
    min_silence_sec: float = 0.45,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> list[tuple[float, float]]:
    """Detect silent audio intervals [(start, end), ...] relative to the analyzed span."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return []
    cmd = [ffmpeg, "-hide_banner"]
    span_dur = None
    if start_sec is not None and end_sec is not None and end_sec > start_sec:
        span_dur = end_sec - start_sec
        cmd.extend(["-ss", f"{start_sec:.3f}", "-t", f"{span_dur:.3f}"])
    cmd.extend(["-i", str(video_path), "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_sec}", "-f", "null", "-"])
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    err = proc.stderr or ""

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in err.splitlines():
        m_st = re.search(r"silence_start:\s*([\d.]+)", line)
        if m_st:
            cur_start = float(m_st.group(1))
            continue
        m_en = re.search(r"silence_end:\s*([\d.]+)", line)
        if m_en and cur_start is not None:
            en = float(m_en.group(1))
            if en > cur_start:
                silences.append((round(cur_start, 3), round(en, 3)))
            cur_start = None
    if cur_start is not None and span_dur is not None and span_dur > cur_start:
        silences.append((round(cur_start, 3), round(span_dur, 3)))
    return silences


def compute_keep_intervals(
    duration: float,
    silences: list[tuple[float, float]],
    pad_sec: float = 0.12,
    min_cut_sec: float = 0.35,
) -> list[tuple[float, float]]:
    """Convert silent spans into kept speech intervals with natural breathing pads."""
    dur = max(0.5, float(duration or 0.0))
    if not silences:
        return [(0.0, dur)]

    cuts: list[tuple[float, float]] = []
    for s, e in sorted(silences):
        cs = max(0.0, s + pad_sec)
        ce = min(dur, e - pad_sec)
        if ce - cs >= min_cut_sec:
            if cuts and cs <= cuts[-1][1]:
                cuts[-1] = (cuts[-1][0], max(cuts[-1][1], ce))
            else:
                cuts.append((cs, ce))

    if not cuts:
        return [(0.0, dur)]

    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for cs, ce in cuts:
        if cs - cursor >= 0.2:
            keeps.append((round(cursor, 3), round(cs, 3)))
        cursor = ce
    if dur - cursor >= 0.2:
        keeps.append((round(cursor, 3), round(dur, 3)))
    return keeps or [(0.0, dur)]
