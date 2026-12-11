"""AI highlight detection, viral style imitation planning, and scene-cut planning."""
from __future__ import annotations
from pathlib import Path

from backend.core.config import PROJECTS_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import VideoClip, VideoProject, VideoStyleTemplate
from backend.providers import llm_provider as llm
from backend.services.video_clipper import probe
from backend.services.viral import media_extractor


def _update_project(pid: int, **kwargs) -> None:
    with session_scope() as db:
        p = db.get(VideoProject, pid)
        if p:
            for k, v in kwargs.items():
                setattr(p, k, v)


def _fmt_ts(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def _snap_to_sentence_boundaries(
    st: float, en: float, segments: list[dict], duration: float
) -> tuple[float, float]:
    """Snap AI timestamps to nearest Whisper speech boundaries so sentences aren't clipped."""
    dur = max(1.0, float(duration or 0.0))
    if not segments:
        return round(max(0.0, st), 2), round(min(dur, en), 2)

    best_st = st
    best_st_diff = 1.8
    best_en = en
    best_en_diff = 1.8
    for sg in segments:
        s_st = float(sg.get("start", 0.0))
        s_en = float(sg.get("end", 0.0))
        if abs(s_st - st) < best_st_diff:
            best_st_diff = abs(s_st - st)
            best_st = max(0.0, s_st - 0.12)
        if abs(s_en - en) < best_en_diff:
            best_en_diff = abs(s_en - en)
            best_en = min(dur, s_en + 0.18)

    if best_en - best_st < 2.0:
        return round(max(0.0, st), 2), round(min(dur, en), 2)
    return round(best_st, 2), round(best_en, 2)


def _fallback_plan_clips(
    duration_sec: float,
    segments: list[dict],
    scene_cuts: list[float],
    min_sec: int,
    max_sec: int,
    target_clips: int,
    style_template: dict | None = None,
) -> list[dict]:
    dur = max(1.0, float(duration_sec or 0.0))
    if dur <= min_sec:
        return [{
            "title": "完整高光片段",
            "top_banner_text": "高能干货分享",
            "start_sec": 0.0,
            "end_sec": round(dur, 2),
            "hook_start_sec": 0.0,
            "hook_end_sec": round(min(3.0, dur), 2),
            "score": 80,
            "score_detail": {"hook": 78, "value": 82, "pacing": 80, "structure": 80},
            "reason": "视频总时长较短，保留完整片段",
            "hook": "",
            "caption_copy": "",
            "hashtags": ["AI", "短视频", "干货分享"],
            "clip_source": "style_imitation" if style_template else "scene_cut",
        }]

    boundaries = [0.0] + [t for t in sorted(scene_cuts or []) if 1.5 < t < dur - 1.5] + [dur]
    raw_spans: list[tuple[float, float]] = []
    cur_start = boundaries[0]
    for b in boundaries[1:]:
        span = b - cur_start
        if span >= min_sec:
            if span <= max_sec:
                raw_spans.append((cur_start, b))
            else:
                t = cur_start
                while t < b - 2.0:
                    nxt = min(b, t + max_sec)
                    if nxt - t >= max(4.0, min_sec * 0.5):
                        raw_spans.append((t, nxt))
                    t = nxt
            cur_start = b

    if not raw_spans:
        step = max(float(min_sec), min(float(max_sec), dur / max(1, target_clips)))
        t = 0.0
        while t < dur - 2.0 and len(raw_spans) < target_clips:
            nxt = min(dur, t + step)
            raw_spans.append((t, nxt))
            t = nxt

    clips: list[dict] = []
    for idx, (st, en) in enumerate(raw_spans[:target_clips], 1):
        st, en = _snap_to_sentence_boundaries(st, en, segments, dur)
        seg_texts = [
            sg.get("text", "") for sg in (segments or [])
            if float(sg.get("end", 0)) > st and float(sg.get("start", 0)) < en
        ]
        snippet = " ".join(seg_texts).strip()
        title = (snippet[:16] + "…") if len(snippet) > 16 else (snippet or f"精彩片段 {idx}（{_fmt_ts(st)}）")
        clips.append({
            "title": title,
            "top_banner_text": title[:14],
            "start_sec": round(st, 2),
            "end_sec": round(en, 2),
            "hook_start_sec": round(st, 2),
            "hook_end_sec": round(min(en, st + 3.0), 2),
            "score": 78,
            "score_detail": {"hook": 76, "value": 80, "pacing": 78, "structure": 78},
            "reason": f"基于「{style_template['name']}」节奏与镜头切点切分" if style_template else "基于画面镜头切点与时间窗口自动切分",
            "hook": snippet[:40],
            "caption_copy": snippet[:120],
            "hashtags": ["AI", "短视频", "干货切片"],
            "clip_source": "style_imitation" if style_template else "scene_cut",
        })
    return clips


def plan_clips_ai(
    title: str,
    duration_sec: float,
    segments: list[dict],
    scene_cuts: list[float],
    min_sec: int = 15,
    max_sec: int = 75,
    target_clips: int = 5,
    style_template: dict | None = None,
) -> list[dict]:
    dur = max(1.0, float(duration_sec or 0.0))
    if segments and llm.llm_available():
        transcript_lines = "\n".join(
            f"[{sg.get('start', 0):.1f}s - {sg.get('end', 0):.1f}s] {sg.get('text', '')}"
            for sg in segments[:180]
        )
        cuts_str = ", ".join(f"{c:.1f}s" for c in (scene_cuts or [])[:40]) or "无"

        imitation_block = ""
        if style_template:
            rec_dur = (style_template.get("recommended_config") or {}).get("target_duration_sec")
            imitation_block = (
                f"\n【爆款模仿目标模板：{style_template.get('name', '')}】\n"
                f"- 钩子公式：{style_template.get('hook_type', '')} —— {style_template.get('hook_formula', '')}\n"
                f"- 目标节奏：{style_template.get('pacing_label', '')}（建议单段约 {rec_dur or max_sec} 秒）\n"
                f"- 模仿要求：{style_template.get('imitation_prompt', '')}\n"
            )

        sys_prompt = (
            "你是资深短视频剪辑总监（借鉴 AutoClip + 爆款拉片方法论），擅长从长视频口播字幕中挑选高完播、高转发的高光金句片段。\n"
            f"视频总时长：{dur:.1f} 秒；期望切片数量：最多 {target_clips} 个；单段建议时长：{min_sec}-{max_sec} 秒。\n"
            f"{imitation_block}"
            "要求：\n"
            "1) 严格基于给定字幕时间戳选择完整语义的起止秒数（start_sec, end_sec），绝不在半句话处切断；\n"
            "2) 在每个片段内部，挑选最具冲击力的 2.0-4.0 秒金句作为黄金前3秒前置钩子（hook_start_sec, hook_end_sec，需在 [start_sec, end_sec] 内）；\n"
            "3) 给出 4 维评分 score_detail: {hook, value, pacing, structure}（0-100），总分 score，"
            "竖屏顶部醒目标题条 top_banner_text（≤14字，信息密度高），标题 title（≤20字），推荐理由 reason，配文 caption_copy（≤140字），话题 hashtags（3-5个）；\n"
            '输出紧凑合法的 JSON 对象：{"clips":[{"title":"...","top_banner_text":"...","start_sec":12.0,"end_sec":48.5,'
            '"hook_start_sec":22.0,"hook_end_sec":25.0,"score":92,"score_detail":{"hook":94,"value":90,"pacing":92,"structure":90},'
            '"reason":"...","hook":"...","caption_copy":"...","hashtags":["AI","效率工具"]}]}。'
        )
        user_prompt = f"视频标题：{title}\n镜头切点：{cuts_str}\n\n带时间戳口播字幕：\n{transcript_lines[:9000]}"
        try:
            res = llm.chat_json(sys_prompt, user_prompt, temperature=0.4, max_tokens=3000, retries=1, timeout=75)
            raw_clips = res.get("clips") if isinstance(res, dict) else (res if isinstance(res, list) else [])
            valid: list[dict] = []
            for c in (raw_clips or [])[:target_clips]:
                if not isinstance(c, dict):
                    continue
                try:
                    raw_st = max(0.0, float(c.get("start_sec", 0)))
                    raw_en = min(dur, float(c.get("end_sec", 0)))
                except Exception:
                    continue
                st, en = _snap_to_sentence_boundaries(raw_st, raw_en, segments, dur)
                if en - st < 2.0:
                    continue
                try:
                    hst = max(st, float(c.get("hook_start_sec", st)))
                    hen = min(en, float(c.get("hook_end_sec", min(en, st + 3.0))))
                except Exception:
                    hst, hen = st, min(en, st + 3.0)
                if hen - hst < 1.2 or hen - hst > 6.0:
                    hst, hen = st, min(en, st + 3.0)

                sd = c.get("score_detail") if isinstance(c.get("score_detail"), dict) else {}
                title_clean = str(c.get("title") or "高光片段").strip()[:30]
                valid.append({
                    "title": title_clean,
                    "top_banner_text": str(c.get("top_banner_text") or title_clean).strip()[:18],
                    "start_sec": st,
                    "end_sec": en,
                    "hook_start_sec": round(hst, 2),
                    "hook_end_sec": round(hen, 2),
                    "score": max(0, min(100, int(c.get("score") or 85))),
                    "score_detail": {
                        "hook": int(sd.get("hook", 85)),
                        "value": int(sd.get("value", 85)),
                        "pacing": int(sd.get("pacing", 85)),
                        "structure": int(sd.get("structure", 85)),
                    },
                    "reason": str(c.get("reason") or "").strip()[:200],
                    "hook": str(c.get("hook") or "").strip()[:100],
                    "caption_copy": str(c.get("caption_copy") or "").strip()[:200],
                    "hashtags": [str(h).lstrip("#").strip() for h in (c.get("hashtags") or []) if str(h).strip()][:5],
                    "clip_source": "style_imitation" if style_template else "ai_highlight",
                })
            if valid:
                return valid
        except Exception:
            pass

    return _fallback_plan_clips(dur, segments, scene_cuts, min_sec, max_sec, target_clips, style_template=style_template)


def analyze_project(
    pid: int,
    run_asr: bool = True,
    run_scenes: bool = True,
    run_ai_plan: bool = True,
    min_clip_sec: int = 15,
    max_clip_sec: int = 75,
    target_clips: int = 5,
    style_template_id: int | None = None,
) -> None:
    try:
        tpl_dict: dict | None = None
        with session_scope() as db:
            p = db.get(VideoProject, pid)
            if not p:
                return
            video_path = Path(p.video_path)
            title = p.title
            duration_sec = p.duration_sec
            segments = list(p.transcript_segments or [])
            scene_cuts = list(p.scene_cuts or [])
            if style_template_id:
                tpl = db.get(VideoStyleTemplate, style_template_id)
                if tpl:
                    tpl_dict = {
                        "id": tpl.id,
                        "name": tpl.name,
                        "hook_type": tpl.hook_type,
                        "hook_formula": tpl.hook_formula,
                        "pacing_label": tpl.pacing_label,
                        "imitation_prompt": tpl.imitation_prompt,
                        "recommended_config": dict(tpl.recommended_config or {}),
                    }

        if not video_path.is_file():
            _update_project(pid, status="error", error="源视频文件不存在")
            return

        _update_project(pid, status="analyzing", progress=10, progress_msg="读取视频元信息…", error="")
        meta = probe.probe_video_meta(video_path)
        duration_sec = meta["duration_sec"] or duration_sec
        _update_project(
            pid,
            duration_sec=duration_sec,
            width=meta["width"],
            height=meta["height"],
            fps=meta["fps"],
            file_size=meta["file_size"],
        )

        if run_asr and meta.get("has_audio", True) and not segments:
            _update_project(pid, progress=25, progress_msg="正在本地 Whisper 语音识别（生成时间戳字幕）…")
            ffmpeg = media_extractor.find_ffmpeg()
            if ffmpeg:
                audio_dir = PROJECTS_DIR / f"video_{pid}" / "audio"
                segs, _txt, asr_mode = media_extractor.transcribe_video_audio(ffmpeg, video_path, audio_dir)
                segments = segs
                _update_project(pid, transcript_segments=segments, asr_mode=asr_mode)

        if run_scenes:
            _update_project(pid, progress=60, progress_msg="正在检测视频画面镜头切点…")
            scene_cuts = probe.detect_scene_cuts(video_path)
            _update_project(pid, scene_cuts=scene_cuts)

        if run_ai_plan:
            msg_plan = (
                f"正在按「{tpl_dict['name']}」爆款模板模仿选段…"
                if tpl_dict else "AI 正在分析高光片段并生成推荐标题…"
            )
            _update_project(pid, progress=80, progress_msg=msg_plan)
            planned = plan_clips_ai(
                title=title,
                duration_sec=duration_sec,
                segments=segments,
                scene_cuts=scene_cuts,
                min_sec=min_clip_sec,
                max_sec=max_clip_sec,
                target_clips=target_clips,
                style_template=tpl_dict,
            )
            rec = (tpl_dict or {}).get("recommended_config") or {}
            def_aspect = rec.get("aspect_mode") or "vertical_blur"
            def_sub_style = rec.get("subtitle_style") or "classic_white"
            def_rem_sil = bool(rec.get("remove_silence", False))
            def_speed = float(rec.get("speed", 1.0) or 1.0)
            def_prepend_hook = bool(rec.get("prepend_hook", False))
            use_banner = bool(rec.get("top_banner", False))

            with session_scope() as db:
                old_auto = (
                    db.query(VideoClip)
                    .filter(
                        VideoClip.project_id == pid,
                        VideoClip.clip_source.in_(["ai_highlight", "style_imitation", "scene_cut"]),
                        VideoClip.status != "done",
                    )
                    .all()
                )
                for oc in old_auto:
                    db.delete(oc)
                db.flush()
                base_pos = db.query(VideoClip).filter_by(project_id=pid).count()
                for idx, c in enumerate(planned):
                    db.add(VideoClip(
                        project_id=pid,
                        position=base_pos + idx,
                        title=c["title"],
                        hook=c["hook"],
                        caption_copy=c["caption_copy"],
                        hashtags=c["hashtags"],
                        reason=c["reason"],
                        score=c["score"],
                        score_detail=c.get("score_detail") or {},
                        clip_source=c["clip_source"],
                        style_template_id=(tpl_dict["id"] if tpl_dict else None),
                        start_sec=c["start_sec"],
                        end_sec=c["end_sec"],
                        hook_start_sec=c.get("hook_start_sec", c["start_sec"]),
                        hook_end_sec=c.get("hook_end_sec", min(c["end_sec"], c["start_sec"] + 3.0)),
                        prepend_hook=def_prepend_hook,
                        remove_silence=def_rem_sil,
                        speed=def_speed,
                        top_banner_text=(c.get("top_banner_text") or "") if use_banner else "",
                        aspect_mode=def_aspect,
                        burn_subtitles=bool(segments),
                        subtitle_style=def_sub_style,
                        status="planned",
                    ))

        _update_project(pid, status="ready", progress=100, progress_msg="解析完成，可微调起止时间与剪辑参数并渲染成片")
    except Exception as e:
        _update_project(pid, status="error", error=redact(str(e))[:400], progress_msg="解析失败")


def plan_clips_from_scenes(pid: int, min_sec: float = 8.0, max_sec: float = 60.0) -> int:
    with session_scope() as db:
        p = db.get(VideoProject, pid)
        if not p:
            raise ValueError("视频工程不存在")
        dur = p.duration_sec or 0.0
        cuts = list(p.scene_cuts or [])
        segs = list(p.transcript_segments or [])
    if not cuts and Path(p.video_path).is_file():
        cuts = probe.detect_scene_cuts(Path(p.video_path))
        _update_project(pid, scene_cuts=cuts)
    planned = _fallback_plan_clips(dur, segs, cuts, int(min_sec), int(max_sec), target_clips=8)
    with session_scope() as db:
        base_pos = db.query(VideoClip).filter_by(project_id=pid).count()
        for idx, c in enumerate(planned):
            db.add(VideoClip(
                project_id=pid,
                position=base_pos + idx,
                title=c["title"],
                hook=c["hook"],
                caption_copy=c["caption_copy"],
                hashtags=c["hashtags"],
                reason=c["reason"],
                score=c["score"],
                score_detail=c.get("score_detail") or {},
                clip_source="scene_cut",
                start_sec=c["start_sec"],
                end_sec=c["end_sec"],
                hook_start_sec=c.get("hook_start_sec", c["start_sec"]),
                hook_end_sec=c.get("hook_end_sec", min(c["end_sec"], c["start_sec"] + 3.0)),
                aspect_mode="vertical_blur",
                burn_subtitles=bool(segs),
                subtitle_style="classic_white",
                status="planned",
            ))
    return len(planned)
