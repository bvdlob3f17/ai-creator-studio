"""FFmpeg video slicing, jump-cut silence removal, hook prepend, speed pacing, top banner, and ASS subtitles."""
from __future__ import annotations
import os
import subprocess
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from backend.core.config import PROJECTS_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import VideoClip, VideoProject
from backend.services.video_clipper import probe
from backend.services.viral.media_extractor import find_ffmpeg

ASPECT_MODES = [
    {"key": "original", "name": "原视频比例", "desc": "保持原画幅无裁剪"},
    {"key": "vertical_blur", "name": "9:16 竖屏（模糊背景）", "desc": "横屏居中不裁内容，上下填充高斯模糊背景"},
    {"key": "vertical_crop", "name": "9:16 竖屏（居中裁剪）", "desc": "满屏 1080×1920 竖屏居中裁剪"},
]

SUBTITLE_STYLES = {
    "classic_white": {
        "key": "classic_white",
        "name": "经典白字黑边",
        "primary": "&H00FFFFFF",
        "outline": "&H00000000",
        "back": "&H80000000",
        "border_style": 1,
        "outline_w": 3,
    },
    "highlight_yellow": {
        "key": "highlight_yellow",
        "name": "爆款醒目黄字",
        "primary": "&H0000E5FF",
        "outline": "&H00111111",
        "back": "&H80000000",
        "border_style": 1,
        "outline_w": 3,
    },
    "box_dark": {
        "key": "box_dark",
        "name": "暗底字幕条",
        "primary": "&H00FFFFFF",
        "outline": "&H00000000",
        "back": "&HAA111827",
        "border_style": 3,
        "outline_w": 6,
    },
}

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]


def _load_font(size: int):
    for p in _FONT_CANDIDATES:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _fmt_srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h = ms_total // 3600000
    m = (ms_total % 3600000) // 60000
    s = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_ts(sec: float) -> str:
    cs_total = max(0, int(round(sec * 100)))
    h = cs_total // 360000
    m = (cs_total % 360000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _remap_segments_timeline(
    segments: list[dict],
    pieces: list[tuple[float, float]],
    speed: float = 1.0,
) -> list[dict]:
    """Map original transcript timestamps across concatenated pieces & speed multiplier."""
    spd = max(0.5, min(2.0, float(speed or 1.0)))
    out: list[dict] = []
    out_cursor = 0.0
    for p_start, p_end in pieces:
        p_dur = max(0.0, p_end - p_start)
        if p_dur <= 0.05:
            continue
        for sg in segments or []:
            st = float(sg.get("start", 0.0))
            en = float(sg.get("end", 0.0))
            txt = str(sg.get("text") or "").strip()
            if not txt or en <= p_start or st >= p_end:
                continue
            ov_st = max(p_start, st)
            ov_en = min(p_end, en)
            if ov_en - ov_st < 0.15:
                continue
            rel_st = out_cursor + (ov_st - p_start) / spd
            rel_en = out_cursor + (ov_en - p_start) / spd
            out.append({"start": round(rel_st, 3), "end": round(rel_en, 3), "text": txt})
        out_cursor += p_dur / spd
    return out


def _slice_segments(segments: list[dict], start_sec: float, end_sec: float) -> list[dict]:
    return _remap_segments_timeline(segments, [(start_sec, end_sec)], speed=1.0)


def _format_srt(mapped_segments: list[dict]) -> str:
    lines: list[str] = []
    for idx, sg in enumerate(mapped_segments, 1):
        lines.append(f"{idx}\n{_fmt_srt_ts(sg['start'])} --> {_fmt_srt_ts(sg['end'])}\n{sg['text']}\n")
    return "\n".join(lines).strip()


def build_srt(segments: list[dict], start_sec: float, end_sec: float) -> str:
    return _format_srt(_slice_segments(segments, start_sec, end_sec))


def _format_ass(
    mapped_segments: list[dict],
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    style_key: str = "classic_white",
) -> str:
    st_cfg = SUBTITLE_STYLES.get(style_key) or SUBTITLE_STYLES["classic_white"]
    is_vertical = play_res_y > play_res_x
    font_size = max(24, int(play_res_y * (0.032 if is_vertical else 0.048)))
    margin_v = int(play_res_y * (0.14 if is_vertical else 0.08))
    wrap_chars = 15 if is_vertical else 24

    ass_font = "Microsoft YaHei" if os.name == "nt" else "WenQuanYi Zen Hei"
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{ass_font},{font_size},{st_cfg['primary']},&H000000FF,{st_cfg['outline']},{st_cfg['back']},"
        f"-1,0,0,0,100,100,1,0,{st_cfg['border_style']},{st_cfg['outline_w']},1,2,36,36,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = []
    for sg in mapped_segments:
        clean_txt = sg["text"].replace("\n", " ").replace("{", "(").replace("}", ")")
        wrapped = r"\N".join(textwrap.wrap(clean_txt, width=wrap_chars) or [clean_txt])
        events.append(f"Dialogue: 0,{_fmt_ass_ts(sg['start'])},{_fmt_ass_ts(sg['end'])},Default,,0,0,0,,{wrapped}")
    return header + "\n".join(events) + "\n"


def build_ass(
    segments: list[dict],
    start_sec: float,
    end_sec: float,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    style_key: str = "classic_white",
) -> str:
    return _format_ass(_slice_segments(segments, start_sec, end_sec), play_res_x, play_res_y, style_key)


def _render_top_banner_png(title_text: str, out_path: Path, width: int = 1080) -> Path:
    """Render a crisp RGBA Chinese headline banner for viral 9:16 top framing."""
    height = 220
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im, "RGBA")
    pad_x = 64
    draw.rounded_rectangle([(pad_x, 16), (width - pad_x, height - 16)], radius=24, fill=(15, 23, 42, 205), outline=(250, 204, 21, 220), width=3)

    clean = " ".join((title_text or "").split())
    lines = textwrap.wrap(clean, width=13)[:2] or [""]
    font = _load_font(50 if len(lines) == 1 else 44)
    y = 74 if len(lines) == 1 else 48
    for ln in lines:
        bbox = draw.textbbox((0, 0), ln, font=font)
        tw = bbox[2] - bbox[0]
        x = max(pad_x + 24, (width - tw) // 2)
        draw.text((x, y), ln, font=font, fill=(250, 204, 21, 255))
        y += 62
    im.save(out_path, format="PNG")
    return out_path


def render_clip(clip_id: int) -> dict:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未检测到 FFmpeg")

    with session_scope() as db:
        clip = db.get(VideoClip, clip_id)
        if not clip:
            raise ValueError("切片不存在")
        proj = db.get(VideoProject, clip.project_id)
        if not proj or not Path(proj.video_path).is_file():
            raise ValueError("源视频文件不存在")
        clip.status = "rendering"
        clip.error = ""
        project_id = proj.id
        video_path = Path(proj.video_path)
        segments = list(proj.transcript_segments or [])
        src_w = proj.width or 1920
        src_h = proj.height or 1080
        start_sec = max(0.0, float(clip.start_sec or 0.0))
        end_sec = max(start_sec + 0.5, float(clip.end_sec or 15.0))
        hook_st = max(0.0, float(clip.hook_start_sec or 0.0))
        hook_en = max(0.0, float(clip.hook_end_sec or 0.0))
        prepend_hook = bool(clip.prepend_hook) and (1.2 <= (hook_en - hook_st) <= 6.5)
        remove_silence = bool(clip.remove_silence)
        speed = max(0.5, min(2.0, float(clip.speed or 1.0)))
        top_banner_text = (clip.top_banner_text or "").strip()
        aspect_mode = clip.aspect_mode or "vertical_blur"
        burn_subs = bool(clip.burn_subtitles)
        sub_style = clip.subtitle_style or "classic_white"

    meta = probe.probe_video_meta(video_path)
    has_audio = bool(meta.get("has_audio", True))

    out_dir = PROJECTS_DIR / f"video_{project_id}" / "clips"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / f"clip_{clip_id}.mp4"
    out_srt = out_dir / f"clip_{clip_id}.srt"
    out_thumb = out_dir / f"clip_{clip_id}_thumb.jpg"
    tmp_ass_name = f"sub_{clip_id}.ass"
    tmp_ass = out_dir / tmp_ass_name
    tmp_banner_name = f"banner_{clip_id}.png"
    tmp_banner = out_dir / tmp_banner_name

    try:
        # Build timeline pieces: optional golden-3s hook + optional silence-removed speech spans
        pieces: list[tuple[float, float]] = []
        if prepend_hook:
            pieces.append((round(hook_st, 3), round(hook_en, 3)))

        if remove_silence and has_audio:
            sils = probe.detect_silences(video_path, start_sec=start_sec, end_sec=end_sec)
            keeps = probe.compute_keep_intervals(end_sec - start_sec, sils)
            for ks, ke in keeps:
                pieces.append((round(start_sec + ks, 3), round(start_sec + ke, 3)))
        else:
            pieces.append((round(start_sec, 3), round(end_sec, 3)))

        mapped_segs = _remap_segments_timeline(segments, pieces, speed=speed)
        srt_text = _format_srt(mapped_segs)
        if srt_text:
            out_srt.write_text(srt_text, encoding="utf-8")
            srt_saved = str(out_srt)
        else:
            srt_saved = ""

        if aspect_mode in ("vertical_blur", "vertical_crop"):
            res_x, res_y = 1080, 1920
        else:
            res_x = max(2, (src_w // 2) * 2)
            res_y = max(2, (src_h // 2) * 2)

        ass_filter = ""
        if burn_subs and mapped_segs:
            ass_text = _format_ass(mapped_segs, play_res_x=res_x, play_res_y=res_y, style_key=sub_style)
            tmp_ass.write_text(ass_text, encoding="utf-8")
            ass_filter = f",ass={tmp_ass_name}"

        use_banner = bool(top_banner_text)
        if use_banner:
            _render_top_banner_png(top_banner_text, tmp_banner, width=min(1080, res_x))

        multi_piece = len(pieces) > 1
        cmd = [ffmpeg, "-y"]
        filter_parts: list[str] = []

        if not multi_piece:
            dur = max(0.5, pieces[0][1] - pieces[0][0])
            cmd.extend(["-ss", f"{pieces[0][0]:.3f}", "-t", f"{dur:.3f}", "-i", str(video_path.resolve())])
            v_src = "0:v"
            a_src = "0:a" if has_audio else ""
        else:
            cmd.extend(["-i", str(video_path.resolve())])
            concat_inputs: list[str] = []
            for idx, (ps, pe) in enumerate(pieces):
                filter_parts.append(f"[0:v]trim=start={ps:.3f}:end={pe:.3f},setpts=PTS-STARTPTS[vseg{idx}]")
                concat_inputs.append(f"[vseg{idx}]")
                if has_audio:
                    filter_parts.append(f"[0:a]atrim=start={ps:.3f}:end={pe:.3f},asetpts=PTS-STARTPTS[aseg{idx}]")
                    concat_inputs.append(f"[aseg{idx}]")
            if has_audio:
                filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(pieces)}:v=1:a=1[vcat][acat]")
                v_src, a_src = "vcat", "acat"
            else:
                filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(pieces)}:v=1:a=0[vcat]")
                v_src, a_src = "vcat", ""

        if use_banner:
            cmd.extend(["-i", tmp_banner_name])

        # Speed adjustment
        if abs(speed - 1.0) > 0.01:
            filter_parts.append(f"[{v_src}]setpts=PTS/{speed:.3f}[vspd]")
            v_src = "vspd"
            if has_audio and a_src:
                filter_parts.append(f"[{a_src}]atempo={speed:.3f},loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
                a_src = "aout"
        elif has_audio and a_src:
            filter_parts.append(f"[{a_src}]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
            a_src = "aout"

        # Aspect ratio framing
        if aspect_mode == "vertical_blur":
            filter_parts.append(
                f"[{v_src}]split=2[bg][fg];"
                "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=28,eq=brightness=-0.08[bgb];"
                "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fgb];"
                "[bgb][fgb]overlay=(W-w)/2:(H-h)/2[vframed]"
            )
            v_src = "vframed"
        elif aspect_mode == "vertical_crop":
            filter_parts.append(f"[{v_src}]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920[vframed]")
            v_src = "vframed"
        else:
            filter_parts.append(f"[{v_src}]scale=trunc(iw/2)*2:trunc(ih/2)*2[vframed]")
            v_src = "vframed"

        # Optional top title banner overlay
        if use_banner:
            banner_y = 110 if aspect_mode in ("vertical_blur", "vertical_crop") else 24
            filter_parts.append(f"[{v_src}][1:v]overlay=(W-w)/2:{banner_y}[vban]")
            v_src = "vban"

        # Optional ASS subtitles
        if ass_filter:
            filter_parts.append(f"[{v_src}]null{ass_filter}[vout]")
        else:
            filter_parts.append(f"[{v_src}]null[vout]")

        cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[vout]"])
        if has_audio and a_src:
            cmd.extend(["-map", f"[{a_src}]", "-c:a", "aac", "-b:a", "128k"])
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4.resolve())])

        proc = subprocess.run(
            cmd, cwd=str(out_dir), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300
        )
        if proc.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size == 0:
            raise RuntimeError((proc.stderr or "FFmpeg 渲染失败")[-350:])

        out_meta = probe.probe_video_meta(out_mp4)
        probe.extract_thumbnail(out_mp4, out_thumb, at_sec=min(1.0, max(0.0, (out_meta["duration_sec"] or 1.0) * 0.3)))
        with session_scope() as db:
            clip = db.get(VideoClip, clip_id)
            if clip:
                clip.output_path = str(out_mp4)
                clip.srt_path = srt_saved
                clip.thumb_path = str(out_thumb) if out_thumb.exists() else ""
                clip.status = "done"
                clip.error = ""
        return {"ok": True, "clip_id": clip_id, "output_path": str(out_mp4)}
    except Exception as e:
        err = redact(str(e))[:350]
        with session_scope() as db:
            clip = db.get(VideoClip, clip_id)
            if clip:
                clip.status = "failed"
                clip.error = err
        raise
    finally:
        tmp_ass.unlink(missing_ok=True)
        tmp_banner.unlink(missing_ok=True)


def render_all_clips(pid: int) -> None:
    with session_scope() as db:
        proj = db.get(VideoProject, pid)
        if not proj:
            return
        proj.status = "rendering"
        proj.progress = 5
        proj.progress_msg = "准备批量渲染切片…"
        clip_ids = [c.id for c in db.query(VideoClip).filter_by(project_id=pid).order_by(VideoClip.position, VideoClip.id).all()]

    total = max(1, len(clip_ids))
    try:
        for idx, cid in enumerate(clip_ids, 1):
            with session_scope() as db:
                proj = db.get(VideoProject, pid)
                if proj:
                    proj.progress = int((idx - 1) / total * 95)
                    proj.progress_msg = f"正在渲染第 {idx}/{total} 个切片…"
            try:
                render_clip(cid)
            except Exception:
                pass
    finally:
        with session_scope() as db:
            proj = db.get(VideoProject, pid)
            if proj:
                proj.status = "ready"
                proj.progress = 100
                proj.progress_msg = f"已完成 {total} 个切片渲染"
