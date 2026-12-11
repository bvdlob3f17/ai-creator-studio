"""Idempotent defaults. NEVER seeds fake news / metrics / articles."""
from __future__ import annotations
from sqlalchemy.orm import Session
from backend.models.tables import Source, ContentTemplate, AppSetting, Workflow, ModelConfig, PublishAccount

SOURCES = [
    ("hackernews", "Hacker News · AI", "hackernews", "https://hn.algolia.com/api/v1/search_by_date", False, {"queries": ["AI", "LLM", "agent", "OpenAI", "Claude", "Gemini", "MCP", "RAG"]}),
    ("github_trending", "GitHub Trending", "github_trending", "https://github.com/trending?since=daily", False, {}),
    ("github_api", "GitHub Search API · AI 新项目", "github", "https://api.github.com/search/repositories", False, {"topics": ["llm", "ai-agent", "rag", "mcp", "agentic"]}),
    ("arxiv", "arXiv cs.AI / cs.CL", "arxiv", "http://export.arxiv.org/api/query", True, {"cats": ["cs.AI", "cs.CL", "cs.LG"]}),
    ("rss_openai", "OpenAI News", "rss", "https://openai.com/news/rss.xml", True, {}),
    ("rss_hf", "Hugging Face Blog", "rss", "https://huggingface.co/blog/feed.xml", True, {}),
    ("rss_google_ai", "Google AI Blog", "rss", "https://blog.google/technology/ai/rss/", True, {}),
    ("rss_deepmind", "Google DeepMind Blog", "rss", "https://deepmind.google/blog/rss.xml", True, {}),
    ("rss_techcrunch", "TechCrunch · AI", "rss", "https://techcrunch.com/category/artificial-intelligence/feed/", False, {}),
    ("rss_verge", "The Verge · AI", "rss", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", False, {}),
    ("google_news", "Google News · AI", "rss", "https://news.google.com/rss/search?q=artificial+intelligence+OR+LLM+when:1d&hl=en-US&gl=US&ceid=US:en", False, {}),
    ("tavily", "Tavily Search", "tavily", "https://api.tavily.com/search", False, {"queries": ["latest AI model release", "AI agent news", "open source LLM release"]}),
]

WRITING_TEMPLATES = [
    ("news_flash", "新闻快讯", "30秒讲清今天发生了什么：事件→关键数据→影响→一句判断。"),
    ("tech_deep_dive", "专业技术解读", "技术原理拆解 + 与旧方案对比 + 局限性，专业但不晦涩。"),
    ("tool_tutorial", "AI 工具实用教程", "步骤清晰、可复制的实操教程，附注意事项。"),
    ("github_recommend", "GitHub 项目推荐", "项目是什么、解决什么问题、怎么上手、适合谁。"),
    ("beginner_guide", "新手科普", "用类比和生活化语言解释概念，零基础可读。"),
    ("trend_analysis", "行业趋势分析", "信号→驱动因素→影响→我的判断，有独立观点。"),
]
VISUAL_TEMPLATES = [
    ("memo_note", "备忘录手记风（去AI味推荐）", "暖纸手记排版 + 荧光重点标记，贴近小红书真人笔记。"),
    ("editorial_paper", "极简白纸排版（杂志风）", "杂志级留白与细线排版，克制高级。"),
    ("news_flash", "AI 新闻快讯", "编辑部式大标题 + 珊瑚红强调 + 快讯角标。"),
    ("knowledge_card", "AI 技术知识卡片", "明亮网格 + 靛蓝高亮 + 结构化要点。"),
    ("github_project", "GitHub 开源项目推荐", "深色终端风 + 仓库指标条。"),
    ("tool_tutorial", "AI 工具教程", "步骤编号卡片 + 柔和标签。"),
    ("model_benchmark", "大模型对比测评", "对比卡片 + 进度条。"),
    ("trend_analysis", "AI 行业趋势分析", "杂志封面排版 + 洞察引用块。"),
    ("case_breakdown", "爆款案例拆解（暖纸版）", "多案例横向对比卡片，突出方向、做法、盈利模式与收益/门槛标签。"),
]

PERSONA = {
    "name": "AI 创作者",
    "avatar": "",
    "bio": "专业、懂技术、懂产品、关注前沿、注重实际落地的 AI 博主。",
    "niche": ["AI 行业资讯", "大模型", "AI Agent", "MCP / Skills", "AI 编程", "GitHub 开源", "AI 工作流"],
    "audience": "AI 技术爱好者、开发者、AI 产品经理、想用 AI 提效的普通人、AI 创业者",
    "content_mix": {"AI资讯": 30, "AI工具": 20, "AI教程": 20, "技术解读": 15, "开源项目": 10, "行业趋势": 5},
    "tone": "专业但不晦涩，有技术深度但通俗易懂；观点清晰，有独立判断；不制造技术焦虑。",
    "favorite_words": ["实测", "落地", "拆解", "划重点"],
    "banned_words": ["震惊", "史上最强", "颠覆一切", "全网独家", "99%的人都不知道", "必看", "秒杀"],
    "length_pref": "medium",
    "visual_style": "科技感、简洁、留白",
    "brand_color": "#6D5EF5",
    "accent_color": "#FF4D5E",
    "logo_text": "",
    "watermark": "",
    "font": "Noto Sans SC",
    "copyright": "",
}
PUBLISHING = {"daily_target": 1, "posts_per_week": 5, "default_time": "20:00", "image_width": 1080, "image_height": 1440, "max_images": 9, "title_max": 20, "body_max": 1000}
SYSTEM = {"theme_default": "light", "intel_window_hours": 24, "timezone": "Asia/Shanghai"}

WORKFLOWS = [
    ("daily_intelligence", "每日情报任务", "并行采集多个信源 → 去重 → 时间校验 → 可信度评估 → AI 摘要 → 入库", ["采集情报", "清洗去重", "时间校验", "可信度评估", "AI 摘要解读", "写入数据库"], "0 8 * * *"),
    ("daily_topics", "每日选题任务", "读取今日情报 → 评分 → 1 最优 + 2 备选 → 记录理由", ["读取情报", "筛选定位", "选题评分", "输出推荐"], "30 8 * * *"),
    ("article_generation", "文案任务", "选题 → 标题 → 正文 → 话题 → 信源 → 质检", ["获取选题", "生成标题", "生成正文", "话题与信源", "质量检查"], ""),
    ("image_generation", "图片任务", "大纲 → 视觉素材 → 中文排版 → 出图 → 质检", ["图片大纲", "视觉素材", "中文排版", "生成文件", "质量检查"], ""),
    ("publish_pipeline", "发布任务", "检查完整性 → 检查登录 → 填写 → 预览 → 等待确认 → 发布", ["完整性检查", "登录检查", "自动填写", "预览", "等待确认", "发布验证"], ""),
]


def seed_defaults(db: Session) -> None:
    for key, name, typ, url, official, cfg in SOURCES:
        if not db.query(Source).filter_by(key=key).first():
            db.add(Source(key=key, name=name, type=typ, url=url, is_official=official, config=cfg, enabled=(typ != "tavily")))
    for kind, rows in (("writing", WRITING_TEMPLATES), ("visual", VISUAL_TEMPLATES)):
        for key, name, desc in rows:
            if not db.query(ContentTemplate).filter_by(key=key, kind=kind).first():
                db.add(ContentTemplate(key=key, kind=kind, name=name, description=desc))
    for key, val in (("persona", PERSONA), ("publishing", PUBLISHING), ("system", SYSTEM)):
        existing = db.get(AppSetting, key)
        if not existing:
            db.add(AppSetting(key=key, value=val))
        elif key == "persona" and isinstance(existing.value, dict):
            pv = dict(existing.value)
            changed = False
            if pv.get("logo_text") in ("AI Creator", "AI创作者"):
                pv["logo_text"] = ""
                changed = True
            if pv.get("watermark") in ("@AI创作者", "AI创作者"):
                pv["watermark"] = ""
                changed = True
            if pv.get("copyright") == "原创内容，转载请注明出处":
                pv["copyright"] = ""
                changed = True
            if changed:
                existing.value = pv
    for key, name, desc, steps, cron in WORKFLOWS:
        if not db.query(Workflow).filter_by(key=key).first():
            db.add(Workflow(key=key, name=name, description=desc, steps=steps, cron=cron, enabled=False))
    if db.query(ModelConfig).count() == 0:
        db.add_all([
            ModelConfig(name="智谱 GLM（OpenAI 兼容）", kind="llm", provider="openai_compat", base_url="https://open.bigmodel.cn/api/paas/v4", model="glm-4-flash", api_key_env="GLM_API_KEY", is_default=True),
            ModelConfig(name="OpenAI", kind="llm", provider="openai_compat", base_url="https://api.openai.com/v1", model="gpt-4o-mini", api_key_env="OPENAI_API_KEY", enabled=False),
            ModelConfig(name="Claude", kind="llm", provider="anthropic", base_url="https://api.anthropic.com", model="claude-3-5-sonnet-latest", api_key_env="ANTHROPIC_API_KEY", enabled=False),
            ModelConfig(name="Tavily 搜索", kind="search", provider="tavily", base_url="https://api.tavily.com", api_key_env="TAVILY_API_KEY", is_default=True, enabled=False),
            ModelConfig(name="GitHub API", kind="search", provider="github", base_url="https://api.github.com", api_key_env="GITHUB_PERSONAL_ACCESS_TOKEN"),
            ModelConfig(name="智谱 CogView 图像", kind="image", provider="zhipu_image", base_url="https://open.bigmodel.cn/api/paas/v4", model="cogview-3-flash", api_key_env="GLM_API_KEY", is_default=True),
            ModelConfig(name="OpenAI Image", kind="image", provider="openai_image", base_url="https://api.openai.com/v1", model="gpt-image-1", api_key_env="OPENAI_API_KEY", enabled=False),
            ModelConfig(name="ComfyUI（本地）", kind="image", provider="comfyui", base_url="http://127.0.0.1:8188", model="", enabled=False),
            ModelConfig(name="Playwright 浏览器自动化", kind="automation", provider="playwright", base_url="", model="chromium"),
        ])
    # Idempotently ensure CLI Agent engines exist (WorkBuddy-style local CLI engine layer)
    for cname, cprov in (("Claude Code CLI（WorkBuddy 模式）", "claude_cli"), ("Codex CLI（WorkBuddy 模式）", "codex_cli")):
        if not db.query(ModelConfig).filter_by(kind="llm", provider=cprov).first():
            db.add(ModelConfig(name=cname, kind="llm", provider=cprov, base_url="", model="", api_key_env="", is_default=False, enabled=True))
    if db.query(PublishAccount).count() == 0:
        db.add(PublishAccount(platform="xiaohongshu", auth_mode="assisted_browser"))
    from backend.services.writing.template_library import seed_template_configs
    seed_template_configs(db)
