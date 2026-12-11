"""Viral reference video breakdown & style imitation template engine (NarratoAI / AutoClip inspired)."""
from __future__ import annotations
from pathlib import Path

from backend.core.config import PROJECTS_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import VideoStyleTemplate
from backend.providers import llm_provider as llm
from backend.services.video_clipper import probe
from backend.services.viral import media_extractor

BUILTIN_TEMPLATES = [
    {
        "name": "快节奏口播干货（抖音/小红书爆款）",
        "source_type": "builtin",
        "avg_shot_sec": 3.2,
        "speech_cpm": 255,
        "silence_ratio": 0.04,
        "hook_type": "反常识痛点提问 + 结果前置",
        "hook_formula": "前3秒直接抛出反常识结果或数字冲击，紧接「其实90%的人都做错了」引出核心方法。",
        "pacing_label": "快节奏强干货（自动去气口 + 1.08x 提速）",
        "narrative_blocks": [
            {"stage": "黄金3秒钩子", "pct": 10, "desc": "抛结果/反常识结论抓住停留"},
            {"stage": "痛点共鸣", "pct": 20, "desc": "点出常见误区或低效做法"},
            {"stage": "核心干货拆解", "pct": 55, "desc": "1-2-3 可复制步骤与案例"},
            {"stage": "互动收尾", "pct": 15, "desc": "引导点赞收藏或评论区领资料"},
        ],
        "recommended_config": {
            "aspect_mode": "vertical_blur",
            "subtitle_style": "highlight_yellow",
            "remove_silence": True,
            "speed": 1.08,
            "prepend_hook": True,
            "top_banner": True,
            "target_duration_sec": 45,
        },
        "imitation_prompt": "优先挑选有明确反常识结论、数字对比或实操步骤的片段，开头3秒必须先声夺人，单段控制在 30-55 秒内，节奏紧凑。",
        "analysis_summary": "适合知识干货、AI 工具分享、效率方法论类口播；通过高潮前置 + 消除气口留白显著提升前5秒完播率。",
    },
    {
        "name": "深度工具实操演示（科技博主风）",
        "source_type": "builtin",
        "avg_shot_sec": 6.5,
        "speech_cpm": 205,
        "silence_ratio": 0.08,
        "hook_type": "场景效果展示 + 效率对比",
        "hook_formula": "直接展示工具跑通后的惊艳效果，对比「以前要2小时，现在30秒搞定」。",
        "pacing_label": "稳健演示节奏（保留操作画面 + 1.05x）",
        "narrative_blocks": [
            {"stage": "效果演示开场", "pct": 15, "desc": "先看最终成品或跑通结果"},
            {"stage": "工具与原理", "pct": 25, "desc": "介绍工具定位与核心能力"},
            {"stage": "关键步骤实操", "pct": 45, "desc": "拆解核心配置或操作动作"},
            {"stage": "避坑与总结", "pct": 15, "desc": "说明适用人群与注意事项"},
        ],
        "recommended_config": {
            "aspect_mode": "original",
            "subtitle_style": "classic_white",
            "remove_silence": True,
            "speed": 1.05,
            "prepend_hook": False,
            "top_banner": False,
            "target_duration_sec": 65,
        },
        "imitation_prompt": "保留完整操作逻辑链与关键步骤演示，避免把操作过程切碎；重点提取「演示结果 → 关键操作 → 避坑结论」完整片段。",
        "analysis_summary": "适合录屏教程、开源项目实测、软件工作流演示，保持原画幅清晰度并配合经典白字字幕。",
    },
    {
        "name": "高密度金句切片（访谈/播客爆款）",
        "source_type": "builtin",
        "avg_shot_sec": 4.0,
        "speech_cpm": 230,
        "silence_ratio": 0.05,
        "hook_type": "情绪金句/争议观点前置",
        "hook_formula": "截取嘉宾最有态度的一句判断前置到0:00，再回放完整论证过程。",
        "pacing_label": "紧凑对话流（居中竖屏 + 暗底字幕条）",
        "narrative_blocks": [
            {"stage": "金句冷启动", "pct": 12, "desc": "高能量观点前置吸睛"},
            {"stage": "背景铺垫", "pct": 23, "desc": "快速交代讨论前提"},
            {"stage": "观点交锋/论证", "pct": 50, "desc": "具体案例与逻辑支撑"},
            {"stage": "余韵金句收束", "pct": 15, "desc": "留出思考空间引发评论"},
        ],
        "recommended_config": {
            "aspect_mode": "vertical_crop",
            "subtitle_style": "box_dark",
            "remove_silence": True,
            "speed": 1.05,
            "prepend_hook": True,
            "top_banner": True,
            "target_duration_sec": 40,
        },
        "imitation_prompt": "重点捕捉观点鲜明、带个人实战判断或情绪张力的连续发言段，确保观点起承转合完整，并挑出其中最具传播力的 2-4 秒金句作为前置钩子。",
        "analysis_summary": "适合播客、圆桌对谈、直播切片；居中竖屏突出演讲者情绪，暗底字幕条提升信息可读性。",
    },
]


def ensure_builtin_templates() -> None:
    with session_scope() as db:
        existing = db.query(VideoStyleTemplate).filter_by(source_type="builtin").count()
        if existing > 0:
            return
        for tpl in BUILTIN_TEMPLATES:
            db.add(VideoStyleTemplate(**tpl, status="ready"))


def _update_template(tid: int, **kwargs) -> None:
    with session_scope() as db:
        t = db.get(VideoStyleTemplate, tid)
        if t:
            for k, v in kwargs.items():
                setattr(t, k, v)


def analyze_reference_video(tid: int) -> None:
    """Quantitatively break down a viral reference video into reusable editing DNA."""
    try:
        with session_scope() as db:
            t = db.get(VideoStyleTemplate, tid)
            if not t:
                return
            video_path = Path(t.video_path)
            cur_name = t.name

        if not video_path.is_file():
            _update_template(tid, status="error", error="参考视频文件不存在")
            return

        _update_template(tid, status="analyzing", error="")
        meta = probe.probe_video_meta(video_path)
        dur = max(1.0, float(meta["duration_sec"] or 1.0))
        w, h = meta["width"], meta["height"]

        thumb = probe.extract_thumbnail(video_path, PROJECTS_DIR / f"style_{tid}" / "thumb.jpg", at_sec=min(1.0, dur * 0.2))
        cuts = probe.detect_scene_cuts(video_path, threshold=0.28, min_gap_sec=1.2)
        avg_shot = round(dur / max(1, len(cuts) + 1), 2)

        silences = probe.detect_silences(video_path, min_silence_sec=0.4) if meta.get("has_audio", True) else []
        total_sil = sum(max(0.0, e - s) for s, e in silences)
        silence_ratio = round(min(1.0, total_sil / dur), 3)

        segments: list[dict] = []
        raw_transcript = ""
        ffmpeg = media_extractor.find_ffmpeg()
        if ffmpeg and meta.get("has_audio", True):
            audio_dir = PROJECTS_DIR / f"style_{tid}" / "audio"
            segments, raw_transcript, _ = media_extractor.transcribe_video_audio(ffmpeg, video_path, audio_dir)

        total_chars = sum(len(str(sg.get("text") or "").strip()) for sg in segments)
        speech_cpm = int(round(total_chars / max(0.1, dur / 60.0))) if total_chars else 0

        rec_cfg = {
            "aspect_mode": "vertical_crop" if h > w else "vertical_blur",
            "subtitle_style": "highlight_yellow" if avg_shot <= 4.0 else "classic_white",
            "remove_silence": bool(silence_ratio < 0.14),
            "speed": 1.08 if speech_cpm >= 230 else (1.05 if speech_cpm >= 180 else 1.0),
            "prepend_hook": bool(dur >= 25),
            "top_banner": bool(h >= w or avg_shot <= 4.5),
            "target_duration_sec": int(max(20, min(90, round(dur)))),
        }

        pacing_label = (
            f"{'快节奏高密' if avg_shot <= 4.0 else '中稳节奏'}（均镜 {avg_shot}s · 语速 {speech_cpm or '未知'}字/分）"
        )
        hook_type = "前3秒强结论 / 视觉切入"
        hook_formula = "开场 3 秒内直接交代核心结果或痛点问题，随后展开具体演示与总结。"
        narrative_blocks = [
            {"stage": "黄金开场", "pct": 12, "desc": "3秒内抛出核心看点"},
            {"stage": "核心展开", "pct": 68, "desc": "干货拆解或案例演示"},
            {"stage": "收尾引导", "pct": 20, "desc": "金句总结与互动引导"},
        ]
        summary = (
            f"该参考视频总长 {dur:.1f}s，共检测到 {len(cuts)} 次镜头切换（平均镜头 {avg_shot}s），"
            f"静音占比 {silence_ratio * 100:.1f}%，语速约 {speech_cpm} 字/分。"
        )
        imitation_prompt = (
            f"模仿该爆款视频的剪辑节奏：目标单段约 {rec_cfg['target_duration_sec']}s，"
            f"{'开启自动去气口使表达紧凑，' if rec_cfg['remove_silence'] else ''}"
            "前3秒优先选取最具情绪张力或反常识结论的句子。"
        )
        final_name = cur_name

        if llm.llm_available() and segments:
            transcript_lines = "\n".join(
                f"[{sg.get('start', 0):.1f}s-{sg.get('end', 0):.1f}s] {sg.get('text', '')}"
                for sg in segments[:120]
            )
            sys_prompt = (
                "你是短视频爆款拉片分析师。请根据参考视频的量化节奏指标与带时间戳口播文本，拆解出可被直接模仿复用的「剪辑风格 DNA」。\n"
                '输出紧凑合法的 JSON：{"name":"简短风格名(<=16字)","hook_type":"钩子类型","hook_formula":"前3秒钩子公式",'
                '"pacing_label":"节奏标签","narrative_blocks":[{"stage":"阶段","pct":占比整数,"desc":"做法说明"}],'
                '"analysis_summary":"为什么能火的拉片总结(<=140字)","imitation_prompt":"给切片AI的模仿指令(<=180字)"}。'
            )
            user_prompt = (
                f"原名称：{cur_name}\n量化指标：时长 {dur:.1f}s，画幅 {w}x{h}，镜头切换 {len(cuts)} 次(平均 {avg_shot}s/镜)，"
                f"静音占比 {silence_ratio * 100:.1f}%，语速 {speech_cpm} 字/分。\n"
                f"口播字幕：\n{transcript_lines[:6000]}"
            )
            try:
                out = llm.chat_json(sys_prompt, user_prompt, temperature=0.4, max_tokens=1600, retries=1, timeout=60)
                if isinstance(out, dict):
                    if (not cur_name or cur_name.startswith("参考视频")) and out.get("name"):
                        final_name = str(out["name"]).strip()[:60]
                    hook_type = str(out.get("hook_type") or hook_type).strip()[:64]
                    hook_formula = str(out.get("hook_formula") or hook_formula).strip()[:300]
                    pacing_label = str(out.get("pacing_label") or pacing_label).strip()[:64]
                    if isinstance(out.get("narrative_blocks"), list) and out["narrative_blocks"]:
                        narrative_blocks = out["narrative_blocks"][:6]
                    summary = str(out.get("analysis_summary") or summary).strip()[:500]
                    imitation_prompt = str(out.get("imitation_prompt") or imitation_prompt).strip()[:500]
            except Exception:
                pass

        _update_template(
            tid,
            name=final_name or f"爆款模板 #{tid}",
            thumb_path=thumb,
            duration_sec=dur,
            width=w,
            height=h,
            avg_shot_sec=avg_shot,
            cut_count=len(cuts),
            speech_cpm=speech_cpm,
            silence_ratio=silence_ratio,
            hook_type=hook_type,
            hook_formula=hook_formula,
            pacing_label=pacing_label,
            narrative_blocks=narrative_blocks,
            recommended_config=rec_cfg,
            imitation_prompt=imitation_prompt,
            analysis_summary=summary,
            raw_transcript=raw_transcript[:10000],
            status="ready",
            error="",
        )
    except Exception as e:
        _update_template(tid, status="error", error=redact(str(e))[:400])
