"""WeChat Official Account long-form Markdown writer and AI editorial assistant."""
from __future__ import annotations
import re

from backend.core.config import redact
from backend.database.session import session_scope
from backend.models.tables import AppSetting, Article, IntelligenceItem, Topic, WechatArticle
from backend.providers import llm_provider as llm
from backend.services.writing import writer as xhs_writer

WECHAT_STYLES: dict[str, tuple[str, str]] = {
    "deep_analysis": (
        "深度长文解读",
        "1400-2200字。结构：导语场景切入 → 事件/项目核心拆解（含关键数据）→ 技术或逻辑对比（可用 Markdown 表格）→ 局限与落地建议 → 结语思考提问。",
    ),
    "industry_brief": (
        "行业热点快评",
        "1000-1500字。结构：一句话核心判断 → 发生了什么（时间与关键数字）→ 对产业链/从业者的真实影响 → 独立观点总结。",
    ),
    "practical_guide": (
        "实战教程指南",
        "1200-2000字。结构：解决什么具体问题 → 准备工作 → 分步骤实操（含命令/配置要点）→ 常见避坑清单 → 适用人群建议。",
    ),
    "case_study": (
        "商业/爆款案例拆解",
        "1400-2200字。结构：案例结果与数据 → 为什么能跑通（关键动作拆解）→ 盈利/增长路径 → 普通人可复用的 3 个动作。",
    ),
    "tool_review": (
        "AI 工具深度测评",
        "1200-1800字。结构：痛点场景 → 核心能力与实测表现 → 方案对比表（优缺点）→ 适合谁与不适合谁 → 上手建议。",
    ),
}


def list_wechat_styles() -> list[dict]:
    return [{"key": k, "name": v[0], "desc": v[1]} for k, v in WECHAT_STYLES.items()]


def _default_author() -> str:
    with session_scope() as db:
        mp = db.get(AppSetting, "wechat_mp")
        if mp and isinstance(mp.value, dict) and mp.value.get("default_author"):
            return str(mp.value["default_author"]).strip()[:8]
        pers = db.get(AppSetting, "persona")
        if pers and isinstance(pers.value, dict) and pers.value.get("name"):
            return str(pers.value["name"]).strip()[:8]
    return "AI创作者"


def _wechat_system_prompt(style: str, pers: dict, topic_title: str) -> str:
    sname, sdesc = WECHAT_STYLES.get(style, WECHAT_STYLES["deep_analysis"])
    banned = list(dict.fromkeys(list(pers.get("banned_words", [])) + list(xhs_writer.AI_CLICHE_WORDS)))
    return (
        f"你是微信公众号深度专栏作者「{pers.get('name', 'AI 创作者')}」，账号定位：{pers.get('bio', '')}\n"
        f"目标读者：{pers.get('audience', '')}\n表达风格：{pers.get('tone', '理性、克制、有真人实战体感')}\n"
        f"禁用词（绝对不能出现，彻底去 AI 味）：{banned}\n"
        f"本篇公众号体裁：{sname}。{sdesc}\n"
        "硬性要求：\n"
        "1) 只能使用【素材】中真实存在的事实、项目名、链接和数字；没有的数据绝不编造，不确定就明确说明“公开资料未披露”；\n"
        "2) 真人手记口吻，长短句错落，有逻辑推进，严禁出现“📌/🔥/💡/🛠️”等段首 emoji 标记和营销号喊口号；\n"
        "3) Markdown 排版规范：\n"
        "   - 正文不要写 `# 一级标题`（标题单独输出），直接从导语开始；\n"
        "   - 用 `## 小节标题` 划分 3-5 个清晰章节；\n"
        "   - 用 `> 金句或核心结论` 提炼 1-2 个重点引用块；\n"
        "   - 有对比维度时可用 Markdown 表格（`| 维度 | ... |`）；列表保持精炼；\n"
        "4) 标题：给出 4 个公众号标题（≤32字，有信息密度与点击欲，不做低俗标题党）；摘要 digest ≤120字；\n"
        f"5) 当前选题：{topic_title}。\n"
        '输出紧凑合法的 JSON 对象（字符串内部换行使用 \\n，不要 Markdown 代码块包裹整个 JSON）：'
        '{"titles":[4个标题],"digest":"120字以内摘要","markdown_body":"完整Markdown正文"}。'
    )


def _wechat_template_fallback(topic_title: str, mats: dict, style: str) -> dict:
    title_base = (topic_title or "AI 深度观察").strip()
    if "：" in title_base and len(title_base.split("：", 1)[0]) < 60:
        head, tail = title_base.split("：", 1)
        short = head.split("/")[-1][:16]
        t0 = f"{short}：{tail.strip()[:14]}" if tail.strip() else short
    else:
        t0 = title_base[:30]

    summary = str(mats.get("摘要") or mats.get("已有正文") or "").strip()
    excerpt = str(mats.get("正文摘录") or "").strip()[:500]
    key_data = mats.get("关键数据") or []
    ai_notes = mats.get("AI解读") or {}
    source_name = str(mats.get("信源") or "").strip()

    lines = []
    if summary:
        lines.append(f"> {summary}\n")
    lines.append("## 一、发生了什么\n")
    if summary:
        lines.append(summary)
    if key_data:
        lines.append("\n关键数据一览：")
        for kd in key_data[:6]:
            lines.append(f"- {kd}")
    if source_name:
        lines.append(f"\n信息来源：{source_name}")

    lines.append("\n## 二、核心技术与逻辑拆解\n")
    tech = ai_notes.get("tech_interpretation") or ai_notes.get("core_facts") or ai_notes.get("background") or excerpt
    lines.append(str(tech or "当前暂无更多结构化拆解素材，可在左侧补充要点或配置大模型后点击「深化案例内容」。"))

    lines.append("\n## 三、实践参考与落地建议\n")
    dev_val = ai_notes.get("dev_value") or ai_notes.get("industry_impact")
    lines.append(str(dev_val or "建议结合团队当前工作流与实际场景，先在小范围验证效果后再考虑接入。"))
    lines.append("\n---\n\n你对这个方向有什么看法或实操经验？欢迎在评论区留言交流。")

    return {
        "titles": [t0, f"{t0[:20]}：核心脉络与实操观察", f"深度拆解｜{t0[:20]}", f"{t0[:18]}，普通人怎么用起来？"],
        "digest": (summary or title_base)[:118],
        "markdown_body": "\n".join(lines).strip(),
    }


def generate_wechat_article(
    topic_id: int | None = None,
    intelligence_id: int | None = None,
    source_article_id: int | None = None,
    custom_topic: str = "",
    style: str = "deep_analysis",
    theme: str = "tech_blue",
    wechat_article_id: int | None = None,
) -> int:
    """Generate or expand into a WeChat Official Account long-form Markdown article."""
    if style not in WECHAT_STYLES:
        style = "deep_analysis"

    pers = xhs_writer.get_persona()
    mats: dict = {}
    refs: list[dict] = []
    topic_title = (custom_topic or "").strip() or "AI 深度观察"
    resolved_topic_id = topic_id
    resolved_intel_id = intelligence_id

    with session_scope() as db:
        src_art = db.get(Article, source_article_id) if source_article_id else None
        if src_art:
            resolved_topic_id = resolved_topic_id or src_art.topic_id
            topic_title = src_art.title or topic_title
            mats["已有小红书标题"] = src_art.title
            mats["已有小红书正文"] = (src_art.body or "")[:2500]
            if isinstance(src_art.sections, dict) and src_art.sections.get("_viral_meta"):
                mats["爆款整合洞察"] = src_art.sections.get("_viral_meta")
            refs = list(src_art.references_json or [])

        topic = db.get(Topic, resolved_topic_id) if resolved_topic_id else None
        if topic:
            resolved_intel_id = resolved_intel_id or topic.intelligence_id
            if not src_art:
                topic_title = topic.title or topic_title
            mats["选题角度"] = topic.angle
            mats["推荐理由"] = topic.recommend_reason

        it = db.get(IntelligenceItem, resolved_intel_id) if resolved_intel_id else None
        if it:
            mats.update(xhs_writer._materials(it))
            if not refs:
                refs = xhs_writer.build_references(it)
            if topic_title == "AI 深度观察":
                topic_title = it.title_zh or it.title

    if custom_topic.strip() and not mats:
        mats["用户指定主题与要求"] = custom_topic.strip()
    elif custom_topic.strip():
        mats["补充要求"] = custom_topic.strip()

    data: dict | None = None
    gen_mode = "template"
    if llm.llm_available():
        try:
            out = llm.chat_json(
                _wechat_system_prompt(style, pers, topic_title),
                "【素材】\n" + str(mats),
                temperature=0.7,
                max_tokens=4000,
                retries=1,
                timeout=90,
            )
            if isinstance(out, dict) and str(out.get("markdown_body") or out.get("body") or "").strip():
                data = out
                gen_mode = "llm"
        except Exception:
            data = None

    if not data:
        data = _wechat_template_fallback(topic_title, mats, style)

    titles = [str(t).strip()[:64] for t in (data.get("titles") or []) if str(t).strip()][:4] or [topic_title[:64]]
    digest = str(data.get("digest") or "").strip()[:120]
    md_body = str(data.get("markdown_body") or data.get("body") or "").strip()
    # Strip leading H1 if model emitted one
    md_body = re.sub(r"^#\s+[^\n]+\n+", "", md_body).strip()

    author = _default_author()
    with session_scope() as db:
        wa = db.get(WechatArticle, wechat_article_id) if wechat_article_id else WechatArticle()
        if not wechat_article_id:
            db.add(wa)
        wa.source_article_id = source_article_id
        wa.topic_id = resolved_topic_id
        wa.intelligence_id = resolved_intel_id
        wa.title_candidates = titles
        wa.title = titles[0]
        wa.author = wa.author or author
        wa.digest = digest
        wa.markdown_body = md_body
        wa.theme = theme
        wa.style = style
        wa.references_json = refs
        wa.gen_mode = gen_mode
        wa.status = "draft"
        db.flush()
        wid = wa.id

    # Auto-generate an initial 900x383 cover if missing
    try:
        from backend.services.wechat.cover import generate_wechat_cover
        with session_scope() as db:
            has_cover = bool((db.get(WechatArticle, wid) or WechatArticle()).cover_path)
        if not has_cover:
            generate_wechat_cover(wid, mode="procedural")
    except Exception:
        pass

    return wid


def assist_wechat(wid: int, action: str, extra: str = "") -> dict:
    with session_scope() as db:
        wa = db.get(WechatArticle, wid)
        if not wa:
            raise ValueError("公众号文章不存在")
        title, digest, md_body = wa.title, wa.digest, wa.markdown_body

    if action == "de_ai_rewrite":
        if llm.llm_available():
            try:
                out = llm.chat_json(
                    "你是微信公众号资深编辑，专门把有 AI 套话、营销号腔调的文章改写成克制、有真人手记感的专业长文。\n"
                    f"禁用词：{list(xhs_writer.AI_CLICHE_WORDS)}。\n"
                    "要求：1) 保留所有真实事实、数字与 Markdown 结构（## 小标题、> 引用、表格、代码块）；"
                    "2) 删掉段首 emoji 标记和空洞口号，改成自然流畅的书面口语；\n"
                    '输出 JSON：{"markdown_body":"改写后完整Markdown","changes":["主要改动<=4条"]}。',
                    f"标题：{title}\n{extra}\n原文：\n{md_body}",
                    max_tokens=4000,
                    timeout=90,
                )
                rewritten = str(out.get("markdown_body") or out.get("body") or "").strip()
                if rewritten:
                    return {"action": action, "markdown_body": rewritten, "changes": out.get("changes", [])}
            except Exception:
                pass
        rewritten, changes = xhs_writer._rule_de_ai_rewrite(md_body)
        return {"action": action, "markdown_body": rewritten, "changes": changes}

    if not llm.llm_available():
        raise llm.LLMError("未配置可用大模型，无法使用 AI 助手（请到『模型与 API』配置）")

    if action == "optimize_title":
        out = llm.chat_json(
            "你是微信公众号主编。给出 5 个 ≤32 字、信息密度高、像真人分享、不做低俗标题党的公众号标题，以及 1 条 ≤120 字的精炼摘要。"
            '输出 JSON：{"titles":[5个标题],"digest":"摘要"}。',
            f"当前标题：{title}\n当前摘要：{digest}\n正文前1200字：\n{md_body[:1200]}",
            max_tokens=1200,
        )
        return {
            "action": action,
            "titles": [str(t).strip()[:64] for t in (out.get("titles") or []) if str(t).strip()][:5],
            "digest": str(out.get("digest") or digest).strip()[:120],
        }

    if action == "polish_structure":
        out = llm.chat_json(
            "你是微信公众号排版与结构编辑。在不编造任何新事实或数字的前提下，优化以下 Markdown 正文的结构层次：\n"
            "1) 确保有 3-5 个清晰的 `## 小节标题`；2) 提炼 1-2 个 `> 核心结论` 引用块；"
            "3) 对适合对比的信息整理为紧凑的 Markdown 表格或精炼列表；4) 段落保持呼吸感（每段不超过 3-4 句话）。\n"
            '输出 JSON：{"markdown_body":"优化后Markdown","changes":["主要改动<=4条"]}。',
            f"{extra}\n正文：\n{md_body}",
            max_tokens=4000,
            timeout=90,
        )
        return {
            "action": action,
            "markdown_body": str(out.get("markdown_body") or out.get("body") or md_body).strip(),
            "changes": out.get("changes", []),
        }

    if action == "expand_depth":
        out = llm.chat_json(
            "你是微信公众号深度专栏作者。在不编造未提供数字/事件的前提下，对以下长文进行深度扩写与论证增强：\n"
            "补足背景因果、行业对比视角与普通开发者/创作者可落地的操作建议，保持 Markdown 排版（##、>、表格），总长控制在 1500-2400 字。\n"
            '输出 JSON：{"markdown_body":"扩写后完整Markdown","changes":["主要改动<=4条"]}。',
            f"标题：{title}\n{extra}\n现有草稿：\n{md_body}",
            max_tokens=4000,
            timeout=90,
        )
        return {
            "action": action,
            "markdown_body": str(out.get("markdown_body") or out.get("body") or md_body).strip(),
            "changes": out.get("changes", []),
        }

    raise ValueError(f"unknown action: {action}")
