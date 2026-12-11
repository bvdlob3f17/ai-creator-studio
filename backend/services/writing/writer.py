"""Article generation, AI assistance and quality checks. Never overwrites user text silently."""
from __future__ import annotations
import re
from datetime import datetime

from backend.core.config import redact, now_utc
from backend.database.session import session_scope
from backend.models.tables import Article, ArticleVersion, IntelligenceItem, Topic, AppSetting, ContentTemplate
from backend.providers import llm_provider as llm

STYLES = {
    "news_flash": ("新闻快讯", "AI资讯", "结构：①一句话结论钩子 ②发生了什么（含关键数据）③为什么重要 ④对读者的影响 ⑤一句独立判断。节奏快、句子短，300-500字。"),
    "tech_deep_dive": ("专业技术解读", "技术解读", "结构：①钩子 ②事件概述 ③技术原理拆解（与旧方案对比）④局限与风险 ⑤对开发者的意义。专业但通俗，500-800字。"),
    "tool_tutorial": ("AI 工具实用教程", "AI教程", "结构：①解决什么痛点 ②准备工作 ③分步骤操作（编号）④避坑提示 ⑤适用人群。步骤可复制，400-700字。"),
    "github_recommend": ("GitHub 项目推荐", "开源项目", "结构：①项目一句话 ②解决的问题 ③核心亮点（3点）④上手方式 ⑤适合谁/不适合谁。400-600字。"),
    "beginner_guide": ("新手科普", "AI教程", "结构：①生活化类比开头 ②这是什么 ③为什么重要 ④普通人能怎么用 ⑤一个小结。零基础可读，400-600字，少用术语。"),
    "trend_analysis": ("行业趋势分析", "行业趋势", "结构：①信号 ②驱动因素 ③影响（短期/长期）④我的判断（有立场）⑤给读者的建议。500-800字。"),
}

AI_CLICHE_WORDS = (
    "底层逻辑", "闭环", "赋能", "抓手", "杠杆", "SOP", "赛道", "痛点",
    "一文看懂", "干货满满", "流量密码", "熬夜拆完", "熬夜整理", "建议先收藏",
    "防走丢", "降维打击", "破局", "红利期", "矩阵", "爆款公式", "天花板",
    "保姆级", "全网最全",
)

_EMOJI_HEADER_PAT = re.compile(r"(?:🔥|📌|💡|🛠️|⚠️|👇|✅|1️⃣|2️⃣|3️⃣)")
_RIGID_BULLET_PAT = re.compile(r"(?:^|\n)\s*[•·\-📌💡🛠️]\s*[^：\n]{2,10}：")

_DE_AI_REPLACEMENTS = (
    ("底层逻辑", "背后的原因"),
    ("闭环", "跑通一整个流程"),
    ("赋能", "帮上忙"),
    ("抓手", "切入点"),
    ("杠杆", "放大效果"),
    ("SOP", "步骤清单"),
    ("痛点", "具体麻烦"),
    ("赛道", "方向"),
    ("流量密码", "容易火的原因"),
    ("熬夜拆完", "这几天翻完了"),
    ("熬夜整理", "这几天顺手整理了"),
    ("建议先收藏", "觉得有用可以留着备用"),
    ("防走丢", ""),
    ("干货满满", "挺实在的"),
    ("一文看懂", "顺一遍"),
    ("保姆级", "手把手"),
    ("天花板", "上限"),
    ("降维打击", "省事很多"),
    ("破局", "打开局面"),
    ("红利期", "好时机"),
    ("爆款公式", "常见的写法"),
)


def detect_ai_taste(title: str, body: str) -> dict:
    """Detect AI-slop clichés, template emoji headers, and rigid bullet structure."""
    full = f"{title or ''}\n{body or ''}"
    cliche_hits = [w for w in AI_CLICHE_WORDS if w in full]
    emoji_header_count = len(_EMOJI_HEADER_PAT.findall(full))
    rigid_bullet_count = len(_RIGID_BULLET_PAT.findall(body or ""))
    score = min(
        100,
        len(cliche_hits) * 12
        + max(0, emoji_header_count - 2) * 8
        + max(0, rigid_bullet_count - 2) * 10,
    )
    level = "low" if score < 25 else ("medium" if score < 55 else "high")
    tips: list[str] = []
    if cliche_hits:
        tips.append(f"含高频 AI/营销套话：{'、'.join(cliche_hits[:5])}")
    if emoji_header_count > 2:
        tips.append(f"模板化 emoji 标记偏多（{emoji_header_count} 处），建议去掉段首图标")
    if rigid_bullet_count > 2:
        tips.append(f"工整对称「小标题：内容」列表偏多（{rigid_bullet_count} 条），建议改成自然口语段落")
    if not tips:
        tips.append("语言较自然，发布前可再顺手加 1-2 句个人真实感受")
    return {
        "score": score,
        "level": level,
        "cliche_hits": cliche_hits,
        "emoji_header_count": emoji_header_count,
        "rigid_bullet_count": rigid_bullet_count,
        "tips": tips,
    }


def _rule_de_ai_rewrite(body: str) -> tuple[str, list[str]]:
    """Deterministic humanizer: strip clichés, emoji headers, and rigid section wrappers."""
    txt = body or ""
    changes: list[str] = []
    replaced_words: list[str] = []
    for src, dst in _DE_AI_REPLACEMENTS:
        if src in txt:
            txt = txt.replace(src, dst)
            replaced_words.append(src)
    if replaced_words:
        changes.append("替换 AI 套话：" + "、".join(replaced_words[:5]))

    new_lines: list[str] = []
    stripped_emoji = False
    stripped_brackets = False
    for ln in txt.splitlines():
        s = ln.rstrip()
        before = s
        s = re.sub(r"^\s*(?:🔥|📌|💡|🛠️|⚠️|👇|✅)\s*", "", s)
        s = re.sub(r"(?:👇|🔥|📌|💡|🛠️)\s*$", "", s)
        s = re.sub(r"[1-3]️⃣\s*", "", s)
        if s != before:
            stripped_emoji = True
        before_b = s
        s = re.sub(r"【([^】]{2,12})】\s*", r"\1：", s)
        if s != before_b:
            stripped_brackets = True
        s = re.sub(r"^\s*[•·]\s*", "- ", s)
        new_lines.append(s)

    if stripped_emoji:
        changes.append("去掉段首/段尾模板化 emoji 标记")
    if stripped_brackets:
        changes.append("去掉生硬的【】结构标签，改为自然衔接")
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(new_lines)).strip()
    if not changes:
        changes.append("精简空行与标点，保持口语分段")
    return out, changes


def get_persona() -> dict:
    with session_scope() as db:
        r = db.get(AppSetting, "persona")
        return dict(r.value) if r else {}


def add_version(db, art: Article, note: str) -> ArticleVersion:
    n = (db.query(ArticleVersion).filter_by(article_id=art.id).count()) + 1
    v = ArticleVersion(article_id=art.id, version_no=n, title=art.title, body=art.body, hashtags=list(art.hashtags or []), sections=dict(art.sections or {}), note=note)
    db.add(v)
    return v


def assemble_body(sec: dict) -> str:
    parts = [
        sec.get("hook", ""),
        sec.get("viral_common", ""),
        sec.get("core", ""),
        sec.get("tech", ""),
        sec.get("practice", ""),
        sec.get("cta", ""),
    ]
    return "\n\n".join(str(p).strip() for p in parts if isinstance(p, str) and p.strip())


def _materials(it: IntelligenceItem) -> dict:
    ana = it.analysis or {}
    return {
        "标题": it.title_zh or it.title, "原标题": it.title, "摘要": it.summary_zh or it.summary, "分类": it.category,
        "信源": it.source_name + ("（官方）" if it.is_official else ""), "发布时间": str(it.published_at), "事件时间": f"{it.event_time or '未知'}（{it.event_time_note}）",
        "关键数据": it.key_data, "正文摘录": (it.content or "")[:2500], "AI解读": {k: ana.get(k) for k in ("background", "core_facts", "tech_interpretation", "industry_impact", "dev_value") if ana.get(k)},
        "其他来源": [o.get("name") for o in (it.other_sources or [])][:5],
    }


def build_references(it: IntelligenceItem | None) -> list[dict]:
    if not it:
        return []
    refs = [{"name": it.source_name, "url": it.url, "type": "official" if it.is_official else "primary", "published_at": str(it.published_at)}]
    for o in (it.other_sources or [])[:6]:
        refs.append({"name": o.get("name"), "url": o.get("url"), "type": "other", "published_at": o.get("published_at")})
    return refs


def _prompt_system(style: str, pers: dict, topic_title: str) -> str:
    name, _, tpl = STYLES[style]
    custom_rules = ""
    try:
        with session_scope() as db:
            ct = db.query(ContentTemplate).filter_by(kind="writing", key=style).first()
            if ct and isinstance(ct.config, dict) and ct.config.get("customized") and ct.config.get("prompt_rules"):
                custom_rules = f"\n自定义模板要求：{ct.config['prompt_rules']}\n"
    except Exception:
        pass
    length = {"short": "偏短", "medium": "中等", "long": "偏长"}.get(pers.get("length_pref", "medium"), "中等")
    banned_all = list(dict.fromkeys(list(pers.get("banned_words", [])) + list(AI_CLICHE_WORDS)))
    return (
        f"你是小红书真实分享型博主「{pers.get('name', 'AI 创作者')}」，账号定位：{pers.get('bio', '')}\n"
        f"目标读者：{pers.get('audience', '')}\n表达风格：{pers.get('tone', '')}\n常用词（自然使用，勿堆砌）：{pers.get('favorite_words', [])}\n"
        f"禁用表达（绝对不能出现，去 AI 味）：{banned_all}\n篇幅偏好：{length}\n"
        f"本篇风格：{name}。{tpl}{custom_rules}\n"
        "硬性规则：\n"
        "1) 像真人发笔记一样用第一人称聊天分享，长短句错落，多用具体生活化比喻，严禁使用“📌/🔥/💡/🛠️”这类段首图标和工整对称的八股文小标题；\n"
        "2) 只能使用【素材】里存在的事实与数字，没有的不要写，不确定就写“原文没提”；\n"
        "3) 不制造焦虑，不夸大，不用感叹号堆叠，整篇最多保留 0-1 个克制的 emoji；\n"
        "4) 标题≤20个汉字，平实有信息量，不像营销号；正文总长≤900字，短段落；\n"
        "5) 话题 5-8 个，不带#号，含“AI”相关；\n"
        f"6) 选题方向：{topic_title}。\n"
        "输出紧凑合法的 JSON 对象（字符串内部换行使用 \\n，不要 Markdown 代码块）：{\"titles\":[4个候选标题],\"hook\":开头钩子(1-2句),\"core\":核心内容,\"tech\":技术解读,\"practice\":实际应用/可操作建议,\"cta\":互动引导(提问式),\"hashtags\":[话题]}。"
    )


def _clean_section(val) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return "\n".join(str(x).strip() for x in val if str(x).strip())
    if isinstance(val, dict):
        return "\n".join(f"{k}：{v}" for k, v in val.items() if str(v).strip())
    return str(val).strip()


def _template_fallback(it: IntelligenceItem | None, topic_title: str, style: str) -> dict:
    facts: list[str] = []
    ana = (it.analysis or {}) if it else {}
    summary = ""
    content_excerpt = ""
    if it:
        summary = (it.summary_zh or it.summary or "").strip()
        if summary:
            facts.append(summary)
        core_facts = _clean_section(ana.get("core_facts"))
        if core_facts:
            facts.append(core_facts)
        for x in (it.key_data or []):
            sx = str(x).strip()
            if sx:
                facts.append(f"关键数据：{sx}")
        content_excerpt = (it.content or "").strip()[:350]
        if len(summary) < 40 and content_excerpt and content_excerpt not in summary:
            facts.append(content_excerpt)
    t = (topic_title or "AI 动态")
    desc = ""
    if "：" in t and len(t.split("：", 1)[0]) < 60:  # "owner/repo：description" style GitHub titles
        head, desc = t.split("：", 1)
        t = head.split("/")[-1][:12] + " 项目速递"
    t = t[:20]
    tech_text = _clean_section(ana.get("tech_interpretation") or ana.get("background"))
    practice_text = _clean_section(ana.get("dev_value") or ana.get("industry_impact")) or "建议先对照原项目文档和核心指标评估是否贴合自己的场景，再决定是否接入试用。"
    return {
        "titles": [t, f"{t[:14]}｜核心亮点", f"{t[:14]}上手看点", f"{t[:12]}值不值得用"],
        "hook": (desc.strip()[:80] if desc.strip() else f"最近刷到一个值得留意的 AI 项目：{t}。"),
        "core": "\n".join(f for f in facts if f) or "（暂无足够情报摘要，请先采集或补充素材后重新生成。）",
        "tech": tech_text,
        "practice": practice_text,
        "cta": "你最近有在关注这类工具或方案吗？欢迎评论区交流～",
        "hashtags": ["AI", "人工智能", "AI资讯", "大模型", "开源项目"],
    }


def banned_hits(text: str, pers: dict) -> list[str]:
    return [w for w in pers.get("banned_words", []) if w and w in text]


def generate_article(topic_id: int | None = None, intelligence_id: int | None = None, style: str | None = None, article_id: int | None = None, rl=None) -> int:
    """Create (or fill an existing empty) article. Returns article id."""
    if rl and hasattr(rl, "step_start"):
        rl.step_start(0, "读取选题与情报素材...")
    pers = get_persona()
    with session_scope() as db:
        topic = db.get(Topic, topic_id) if topic_id else None
        it = db.get(IntelligenceItem, intelligence_id or (topic.intelligence_id if topic else None) or -1)
        style = style or (topic.angle if topic and topic.angle in STYLES else "tech_deep_dive")
        if style not in STYLES:
            style = "tech_deep_dive"
        topic_title = topic.title if topic else (it.title_zh or it.title if it else "AI 动态")
        mats = _materials(it) if it else {}
        refs = build_references(it)
    if rl:
        rl.info(f"选题：{topic_title}；风格：{STYLES[style][0]}")
        if hasattr(rl, "step_done"):
            rl.step_done(0, topic_title[:30])
    if rl and hasattr(rl, "step_start"):
        rl.step_start(1, "生成候选标题与正文...")
    data, mode = None, "template"
    if llm.llm_available():
        try:
            data = llm.chat_json(_prompt_system(style, pers, topic_title), "【素材】\n" + str(mats), temperature=0.7, max_tokens=3200, retries=1, timeout=75)
            if isinstance(data, list) and data and isinstance(data[0], dict):
                data = data[0]
            if not isinstance(data, dict):
                data = None
            else:
                probe_sec = {k: _clean_section(data.get(k)) for k in ("hook", "core", "tech", "practice", "cta")}
                if not probe_sec["core"] and data.get("body"):
                    probe_sec["core"] = _clean_section(data.get("body"))
                    data["core"] = probe_sec["core"]
                if len(assemble_body(probe_sec)) < 20:
                    data = None
                    if rl:
                        rl.warn("大模型返回内容过短，已回退模板")
                else:
                    mode = "llm"
                    if rl:
                        rl.info("大模型生成完成")
        except Exception as e:
            if rl:
                rl.warn(f"大模型生成失败，已回退模板：{redact(str(e))[:200]}")
    else:
        if rl:
            rl.warn("未配置可用大模型，使用模板模式")
    if not isinstance(data, dict):
        data = _template_fallback(it, topic_title, style)
    titles = [str(t).strip() for t in (data.get("titles") or []) if str(t).strip()][:4] or [topic_title[:20]]
    sec = {k: _clean_section(data.get(k)) for k in ("hook", "core", "tech", "practice", "cta")}
    if not sec["core"] and data.get("body"):
        sec["core"] = _clean_section(data.get("body"))
    tags = [str(h).lstrip("#").strip() for h in (data.get("hashtags") or []) if str(h).strip()][:8]
    if rl and hasattr(rl, "step_done"):
        rl.step_done(1, f"生成 {len(titles)} 个候选标题")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(2, "组装正文段落...")
    with session_scope() as db:
        art = db.get(Article, article_id) if article_id else Article()
        if not article_id:
            db.add(art)
        if article_id and (art.title or art.body):  # never overwrite existing text silently: snapshot first
            add_version(db, art, "AI 重新生成前的自动快照")
        art.topic_id = topic_id
        art.title_candidates = titles
        art.title = titles[0]
        art.sections = sec
        art.hook = sec["hook"]
        art.body = assemble_body(sec)
        art.hashtags = tags
        art.references_json = refs
        art.style = style
        art.category = STYLES[style][1]
        art.gen_mode = mode
        art.status = "draft"
        art.visual_template = {"news_flash": "news_flash", "tech_deep_dive": "knowledge_card", "tool_tutorial": "tool_tutorial", "github_recommend": "github_project", "beginner_guide": "knowledge_card", "trend_analysis": "trend_analysis"}[style]
        db.flush()
        add_version(db, art, "AI 初稿" if mode == "llm" else "模板初稿")
        if topic_id:
            t = db.get(Topic, topic_id)
            if t:
                t.status = "created"
        if it:
            row = db.get(IntelligenceItem, it.id)
            row.used_in_article = True
        aid = art.id
    if rl and hasattr(rl, "step_done"):
        rl.step_done(2, f"正文已组装（{mode}）")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(3, "关联话题与可溯源信源...")
    if rl and hasattr(rl, "step_done"):
        rl.step_done(3, f"{len(tags)} 个话题，{len(refs)} 条信源")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(4, "执行AI味与合规检查...")
    try:
        quality_check(aid)
    except Exception as e:
        if rl:
            rl.warn(f"质量检查失败：{redact(str(e))[:150]}")
    if rl:
        rl.info(f"文案已保存，作品 ID={aid}")
        if hasattr(rl, "step_done"):
            rl.step_done(4, f"作品 #{aid} 质检完成")
    return aid


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def quality_check(article_id: int) -> dict:
    pers = get_persona()
    with session_scope() as db:
        art = db.get(Article, article_id)
        it = db.get(IntelligenceItem, art.topic.intelligence_id) if art.topic and art.topic.intelligence_id else None
        title, body, tags = art.title, art.body, list(art.hashtags or [])
        src_text = ""
        if it:
            src_text = " ".join([it.title, it.title_zh, it.summary, it.summary_zh, it.content or "", " ".join(it.key_data or []), str((it.analysis or {}).get("core_facts", ""))])
    risks: list[dict] = []
    hits = banned_hits(title + body, pers)
    if hits:
        risks.append({"level": "high", "msg": "含账号禁用表达：" + "、".join(hits)})
    if len(title) > 20:
        risks.append({"level": "medium", "msg": f"标题 {len(title)} 字，超过小红书 20 字上限"})
    if len(body) > 1000:
        risks.append({"level": "medium", "msg": f"正文 {len(body)} 字，超过 1000 字上限"})
    if not tags:
        risks.append({"level": "low", "msg": "未设置话题"})
    for w in ("最强", "第一", "绝对", "100%", "稳赚", "加微信"):
        if w in title + body:
            risks.append({"level": "medium", "msg": f"广告法/平台敏感词：「{w}」，请确认有依据"})
    unsupported = []
    if src_text:
        src_nums = set(_NUM.findall(src_text))
        for n in set(_NUM.findall(body)):
            if n not in src_nums and len(n) >= 2 and n not in ("20", "2024", "2025", "2026"):
                unsupported.append(n)
    if unsupported:
        risks.append({"level": "high", "msg": "正文数字在素材中找不到出处，请核对：" + "、".join(sorted(unsupported)[:8])})
    ai_taste = detect_ai_taste(title, body)
    if ai_taste["score"] >= 40:
        risks.append({
            "level": "medium",
            "msg": f"AI 味偏重（{ai_taste['score']}分）：{'；'.join(ai_taste['tips'][:2])}。建议点击「去 AI 味改写」并补充 1-2 句个人真实经历。",
        })
    q = {"risks": risks, "unsupported_numbers": sorted(unsupported), "ai_taste": ai_taste, "title_len": len(title), "body_len": len(body), "checked_at": str(now_utc()), "mode": "rule"}
    n_chars = len(body)
    paras = [p for p in body.split("\n") if p.strip()]
    avg_para = n_chars / max(1, len(paras))
    q["readability"] = max(40, min(95, int(100 - max(0, avg_para - 60) * 0.6)))
    q["fact"] = max(30, 92 - 12 * len(unsupported)) if src_text else None
    q["professional"] = None
    q["viral"] = None
    if llm.llm_available() and body:
        try:
            out = llm.chat_json(
                "你是严格的内容审核编辑。对比【素材事实】与【文案】，输出 JSON：{\"professional\":0-100专业性,\"fact\":0-100事实准确性（文案出现素材未支持的断言要扣分）,"
                "\"viral\":0-100传播力,\"readability\":0-100可读性,\"issues\":[具体问题，指出原句],\"suggestions\":[改进建议<=3条]}",
                f"【素材事实】\n{src_text[:3000]}\n\n【文案】\n标题：{title}\n{body}", max_tokens=1200)
            for k in ("professional", "fact", "viral", "readability"):
                if k in out:
                    q[k] = int(out[k])
            q["issues"] = out.get("issues", [])
            q["suggestions"] = out.get("suggestions", [])
            q["mode"] = "llm"
        except Exception as e:
            q["llm_error"] = redact(str(e))[:150]
    with session_scope() as db:
        db.get(Article, article_id).quality = q
    return q


def assist(article_id: int, action: str, extra: str = "") -> dict:
    """Return suggestions only — the caller decides whether to apply (no silent overwrite)."""
    pers = get_persona()
    with session_scope() as db:
        art = db.get(Article, article_id)
        title, body = art.title, art.body
    if action == "quality_check":
        return {"action": action, "quality": quality_check(article_id)}
    if action == "de_ai_rewrite":
        if llm.llm_available():
            try:
                out = llm.chat_json(
                    "你是小红书真实分享型创作者，专门把有明显“AI 生成味/营销号模板味”的稿子改写成真人手记。\n"
                    f"禁用词：{list(AI_CLICHE_WORDS)}。\n"
                    "要求：1) 保留所有真实事实与数字，绝不编造；2) 彻底删掉段首 emoji 图标（📌/🔥/💡/🛠️/⚠️/👇）和工整对称的八股文小标题；"
                    "3) 改成第一人称随手记录的聊天口吻，句式有长有短，不端着、不喊口号，整篇不超过 1 个 emoji；4) 总长≤900字。\n"
                    "输出 JSON {\"body\":改写后正文,\"changes\":[主要改动<=4条]}。",
                    f"标题：{title}\n{extra or ''}\n原文：\n{body}",
                )
                rewritten = str(out.get("body", "")).strip()
                if rewritten:
                    return {"action": action, "body": rewritten, "changes": out.get("changes", [])}
            except Exception:
                pass
        rewritten, changes = _rule_de_ai_rewrite(body)
        return {"action": action, "body": rewritten, "changes": changes}
    if not llm.llm_available():
        raise llm.LLMError("未配置可用大模型，无法使用 AI 助手（请到『模型与 API』配置）")
    rules = f"禁用表达：{list(dict.fromkeys(list(pers.get('banned_words', [])) + list(AI_CLICHE_WORDS)))}；语气：{pers.get('tone', '')}"
    if action == "optimize_title":
        out = llm.chat_json("你是小红书真实分享型作者。给出 5 个≤20字、像普通人聊天但有信息量、不标题党、不含“一文看懂/干货/底层逻辑/保姆级”的标题，输出 JSON {\"titles\":[..]}。" + rules, f"当前标题：{title}\n正文：{body[:900]}")
        return {"action": action, "titles": [str(t) for t in out.get("titles", [])][:5]}
    if action == "polish_body":
        out = llm.chat_json(
            "你是小红书真实分享型作者。在不改变真实事实与数字的前提下把正文改得更像真人发笔记：去掉 AI 套话和段首图标（📌/🔥/💡/🛠️），保留「自然开头 → 核心干货经验 → 可上手步骤 → 随口提问」节奏，长短句结合，总长≤900字。输出 JSON {\"body\":润色后全文,\"changes\":[主要改动<=4条]}。" + rules,
            f"{extra or ''}\n正文：\n{body}",
        )
        return {"action": action, "body": str(out.get("body", "")), "changes": out.get("changes", [])}
    raise ValueError("unknown action")


def sources_footer(refs: list[dict]) -> str:
    names = []
    for r in refs[:3]:
        if r.get("name") and r["name"] not in names:
            names.append(r["name"])
    return "信息来源：" + "、".join(names) if names else ""
