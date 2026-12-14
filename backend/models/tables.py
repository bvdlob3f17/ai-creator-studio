"""SQLAlchemy ORM models (SQLite). Timestamps are naive UTC."""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import Integer, String, Text, Float, Boolean, DateTime, JSON, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from backend.core.config import now_utc


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(32))  # hackernews|github|arxiv|rss|tavily
    url: Mapped[str] = mapped_column(Text, default="")
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    last_fetch_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(32), default="never")
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_count: Mapped[int] = mapped_column(Integer, default=0)


class IntelligenceItem(Base):
    __tablename__ = "intelligence_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(Text)
    title_zh: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_zh: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str] = mapped_column(Text, default="", index=True)
    source_key: Mapped[str] = mapped_column(String(64), default="")
    source_name: Mapped[str] = mapped_column(String(128), default="")
    source_type: Mapped[str] = mapped_column(String(32), default="")
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(32), default="AI应用")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    event_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    event_time_note: Mapped[str] = mapped_column(String(128), default="")
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, index=True)
    heat: Mapped[int] = mapped_column(Integer, default=0)  # points / stars
    key_data: Mapped[list] = mapped_column(JSON, default=list)
    other_sources: Mapped[list] = mapped_column(JSON, default=list)
    credibility: Mapped[float] = mapped_column(Float, default=0.5)
    virality: Mapped[float] = mapped_column(Float, default=0.5)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    suitable_xhs: Mapped[bool] = mapped_column(Boolean, default=True)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    enriched: Mapped[bool] = mapped_column(Boolean, default=False)
    enrich_mode: Mapped[str] = mapped_column(String(16), default="")  # llm|rule
    used_in_article: Mapped[bool] = mapped_column(Boolean, default=False)


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    intelligence_id: Mapped[int | None] = mapped_column(ForeignKey("intelligence_items.id"), nullable=True)
    title: Mapped[str] = mapped_column(Text)
    angle: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[float] = mapped_column(Float, default=0)
    score_detail: Mapped[dict] = mapped_column(JSON, default=dict)
    recommend_reason: Mapped[str] = mapped_column(Text, default="")
    target_audience: Mapped[str] = mapped_column(Text, default="")
    viral_value: Mapped[str] = mapped_column(Text, default="")
    suggested_structure: Mapped[list] = mapped_column(JSON, default=list)
    score_mode: Mapped[str] = mapped_column(String(16), default="rule")
    status: Mapped[str] = mapped_column(String(24), default="candidate")  # candidate|recommended|backup|created|published|dismissed
    priority: Mapped[int] = mapped_column(Integer, default=0)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    scheduled_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)
    rec_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    intelligence: Mapped["IntelligenceItem | None"] = relationship()


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"), nullable=True)
    title: Mapped[str] = mapped_column(Text, default="")
    title_candidates: Mapped[list] = mapped_column(JSON, default=list)
    hook: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    sections: Mapped[dict] = mapped_column(JSON, default=dict)  # hook/core/tech/practice/cta
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    references_json: Mapped[list] = mapped_column(JSON, default=list)
    style: Mapped[str] = mapped_column(String(32), default="tech_deep_dive")
    category: Mapped[str] = mapped_column(String(32), default="技术解读")
    status: Mapped[str] = mapped_column(String(24), default="draft")  # draft|review|ready|publishing|published
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    gen_mode: Mapped[str] = mapped_column(String(16), default="")  # llm|template|manual
    visual_template: Mapped[str] = mapped_column(String(32), default="knowledge_card")
    scheduled_at: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)
    topic: Mapped["Topic | None"] = relationship()


class ArticleVersion(Base):
    __tablename__ = "article_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    sections: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class ImageAsset(Base):
    __tablename__ = "images"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), nullable=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    role: Mapped[str] = mapped_column(String(24), default="content")  # cover|background|data|tech|practice|summary|cta
    template: Mapped[str] = mapped_column(String(32), default="knowledge_card")
    spec: Mapped[dict] = mapped_column(JSON, default=dict)  # title/subtitle/points/metric/font_scale/accent
    bg_path: Mapped[str] = mapped_column(Text, default="")
    bg_mode: Mapped[str] = mapped_column(String(24), default="procedural")  # procedural|ai_generated|uploaded
    file_path: Mapped[str] = mapped_column(Text, default="")
    width: Mapped[int] = mapped_column(Integer, default=1080)
    height: Mapped[int] = mapped_column(Integer, default=1440)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|failed
    error: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class ContentTemplate(Base):
    __tablename__ = "content_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))  # writing|visual
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class PublishAccount(Base):
    __tablename__ = "publish_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(24), default="xiaohongshu")
    auth_mode: Mapped[str] = mapped_column(String(24), default="assisted_browser")
    nickname: Mapped[str] = mapped_column(String(128), default="")
    avatar_url: Mapped[str] = mapped_column(Text, default="")
    login_status: Mapped[str] = mapped_column(String(24), default="logged_out")  # logged_out|logged_in|paused_security|unknown
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    browser_status: Mapped[str] = mapped_column(String(24), default="closed")
    note: Mapped[str] = mapped_column(Text, default="")


class PublishTask(Base):
    __tablename__ = "publish_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("publish_accounts.id"), nullable=True)
    title: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    image_paths: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="not_ready")
    # not_ready|pending_upload|uploading|pending_review|awaiting_confirmation|publishing|published|failed|paused_security
    preview_path: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)
    article: Mapped["Article"] = relationship()


class PublishRecord(Base):
    __tablename__ = "publish_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("publish_tasks.id"), nullable=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(24), default="xiaohongshu")
    mode: Mapped[str] = mapped_column(String(32), default="assisted_browser")
    result: Mapped[str] = mapped_column(String(16), default="success")  # success|failed|manual
    note_url: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class ArticleMetric(Base):
    __tablename__ = "article_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    favorites: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    followers_delta: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_source: Mapped[str] = mapped_column(String(24), default="manual")  # manual|imported_csv|official_api
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class Workflow(Base):
    __tablename__ = "workflows"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(48), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    cron: Mapped[str] = mapped_column(String(64), default="")  # "minute hour dom mon dow"
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="never")


class WorkflowLog(Base):
    __tablename__ = "workflow_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_key: Mapped[str] = mapped_column(String(48), index=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|success|failed|partial
    trigger: Mapped[str] = mapped_column(String(16), default="manual")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    log: Mapped[list] = mapped_column(JSON, default=list)  # [{t, level, msg}]
    error: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class ModelConfig(Base):
    __tablename__ = "model_configs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16))  # llm|search|image|automation
    provider: Mapped[str] = mapped_column(String(32))  # openai_compat|anthropic|tavily|openai_image|zhipu_image|comfyui|playwright
    base_url: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(128), default="")
    api_key_env: Mapped[str] = mapped_column(String(64), default="")  # env var NAME holding key
    api_key_local: Mapped[str] = mapped_column(Text, default="")  # local-only override (never returned to UI)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_msg: Mapped[str] = mapped_column(Text, default="")
    call_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class AgentSession(Base):
    __tablename__ = "agent_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), default="新建 Agent 任务")
    engine: Mapped[str] = mapped_column(String(32), default="claude_cli")  # claude_cli|codex_cli|http_llm|custom_cli
    cli_session_id: Mapped[str] = mapped_column(String(128), default="")
    workspace_dir: Mapped[str] = mapped_column(Text, default="")
    permission_mode: Mapped[str] = mapped_column(String(24), default="safe_readonly")  # safe_readonly|workspace_write
    status: Mapped[str] = mapped_column(String(24), default="idle")  # idle|running|done|error
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class AgentMessage(Base):
    __tablename__ = "agent_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("agent_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user|assistant
    content: Mapped[str] = mapped_column(Text, default="")
    events: Mapped[list] = mapped_column(JSON, default=list)
    artifacts: Mapped[dict] = mapped_column(JSON, default=dict)
    engine: Mapped[str] = mapped_column(String(32), default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="done")  # streaming|done|error|stopped
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class ViralCase(Base):
    __tablename__ = "viral_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    platform: Mapped[str] = mapped_column(String(24), default="xiaohongshu")
    keyword: Mapped[str] = mapped_column(String(128), default="")
    sort_by: Mapped[str] = mapped_column(String(24), default="manual")  # most_liked|most_commented|most_collected|manual
    capture_mode: Mapped[str] = mapped_column(String(24), default="manual_paste")  # browser_assist|manual_paste|batch_import
    note_id: Mapped[str] = mapped_column(String(64), default="")
    note_url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(128), default="")
    raw_content: Mapped[str] = mapped_column(Text, default="")
    likes: Mapped[int] = mapped_column(Integer, default=0)
    collects: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    cover_url: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    media_type: Mapped[str] = mapped_column(String(16), default="text")  # text|image|video
    media_assets: Mapped[dict] = mapped_column(JSON, default=dict)
    extracted_media_text: Mapped[str] = mapped_column(Text, default="")
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    analyzed: Mapped[bool] = mapped_column(Boolean, default=False)
    analyze_mode: Mapped[str] = mapped_column(String(16), default="")  # llm|rule
    used_article_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class WechatArticle(Base):
    __tablename__ = "wechat_articles"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"), nullable=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id", ondelete="SET NULL"), nullable=True)
    intelligence_id: Mapped[int | None] = mapped_column(ForeignKey("intelligence_items.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(Text, default="")
    title_candidates: Mapped[list] = mapped_column(JSON, default=list)
    author: Mapped[str] = mapped_column(String(64), default="")
    digest: Mapped[str] = mapped_column(Text, default="")
    markdown_body: Mapped[str] = mapped_column(Text, default="")
    theme: Mapped[str] = mapped_column(String(32), default="tech_blue")
    accent_color: Mapped[str] = mapped_column(String(16), default="")
    font_size: Mapped[int] = mapped_column(Integer, default=15)
    show_footnotes: Mapped[bool] = mapped_column(Boolean, default=True)
    style: Mapped[str] = mapped_column(String(32), default="deep_analysis")
    cover_path: Mapped[str] = mapped_column(Text, default="")
    cover_prompt: Mapped[str] = mapped_column(Text, default="")
    references_json: Mapped[list] = mapped_column(JSON, default=list)
    gen_mode: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(24), default="draft")  # draft|ready|pushed_draft|published
    wechat_media_id: Mapped[str] = mapped_column(String(128), default="")
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_push_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class VideoProject(Base):
    __tablename__ = "video_projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(24), default="upload")  # upload|url|viral_case
    source_url: Mapped[str] = mapped_column(Text, default="")
    viral_case_id: Mapped[int | None] = mapped_column(ForeignKey("viral_cases.id", ondelete="SET NULL"), nullable=True)
    video_path: Mapped[str] = mapped_column(Text, default="")
    thumb_path: Mapped[str] = mapped_column(Text, default="")
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    fps: Mapped[float] = mapped_column(Float, default=0.0)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    transcript_segments: Mapped[list] = mapped_column(JSON, default=list)
    asr_mode: Mapped[str] = mapped_column(String(24), default="")
    scene_cuts: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="uploaded")  # downloading|uploaded|analyzing|ready|rendering|error
    progress: Mapped[int] = mapped_column(Integer, default=0)
    progress_msg: Mapped[str] = mapped_column(String(200), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class VideoStyleTemplate(Base):
    __tablename__ = "video_style_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    source_type: Mapped[str] = mapped_column(String(24), default="upload")  # builtin|upload|url|viral_case
    source_url: Mapped[str] = mapped_column(Text, default="")
    video_path: Mapped[str] = mapped_column(Text, default="")
    thumb_path: Mapped[str] = mapped_column(Text, default="")
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    avg_shot_sec: Mapped[float] = mapped_column(Float, default=0.0)
    cut_count: Mapped[int] = mapped_column(Integer, default=0)
    speech_cpm: Mapped[int] = mapped_column(Integer, default=0)
    silence_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    hook_type: Mapped[str] = mapped_column(String(64), default="")
    hook_formula: Mapped[str] = mapped_column(Text, default="")
    pacing_label: Mapped[str] = mapped_column(String(64), default="")
    narrative_blocks: Mapped[list] = mapped_column(JSON, default=list)
    recommended_config: Mapped[dict] = mapped_column(JSON, default=dict)
    imitation_prompt: Mapped[str] = mapped_column(Text, default="")
    analysis_summary: Mapped[str] = mapped_column(Text, default="")
    raw_transcript: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="ready")  # analyzing|ready|error
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class VideoClip(Base):
    __tablename__ = "video_clips"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(Text, default="")
    hook: Mapped[str] = mapped_column(Text, default="")
    caption_copy: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[int] = mapped_column(Integer, default=80)
    score_detail: Mapped[dict] = mapped_column(JSON, default=dict)
    clip_source: Mapped[str] = mapped_column(String(24), default="manual")  # ai_highlight|style_imitation|scene_cut|manual
    style_template_id: Mapped[int | None] = mapped_column(ForeignKey("video_style_templates.id", ondelete="SET NULL"), nullable=True)
    start_sec: Mapped[float] = mapped_column(Float, default=0.0)
    end_sec: Mapped[float] = mapped_column(Float, default=15.0)
    hook_start_sec: Mapped[float] = mapped_column(Float, default=0.0)
    hook_end_sec: Mapped[float] = mapped_column(Float, default=0.0)
    prepend_hook: Mapped[bool] = mapped_column(Boolean, default=False)
    remove_silence: Mapped[bool] = mapped_column(Boolean, default=False)
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    top_banner_text: Mapped[str] = mapped_column(Text, default="")
    aspect_mode: Mapped[str] = mapped_column(String(24), default="vertical_blur")  # original|vertical_blur|vertical_crop
    burn_subtitles: Mapped[bool] = mapped_column(Boolean, default=True)
    subtitle_style: Mapped[str] = mapped_column(String(24), default="classic_white")  # classic_white|highlight_yellow|box_dark
    output_path: Mapped[str] = mapped_column(Text, default="")
    srt_path: Mapped[str] = mapped_column(Text, default="")
    thumb_path: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="planned")  # planned|rendering|done|failed
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64), default="")
    avatar_color: Mapped[str] = mapped_column(String(32), default="#6D5EF5")
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(24), default="member")  # admin|member
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_agent: Mapped[str] = mapped_column(String(256), default="")
    ip_addr: Mapped[str] = mapped_column(String(64), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AiExtension(Base):
    __tablename__ = "ai_extensions"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    ext_type: Mapped[str] = mapped_column(String(24), default="mcp")  # mcp|skill|http_tool|ai_tool
    transport: Mapped[str] = mapped_column(String(24), default="stdio")  # stdio|sse|http|markdown|builtin
    description: Mapped[str] = mapped_column(Text, default="")
    command: Mapped[str] = mapped_column(String(256), default="")
    args_json: Mapped[list] = mapped_column(JSON, default=list)
    env_json: Mapped[dict] = mapped_column(JSON, default=dict)
    endpoint_url: Mapped[str] = mapped_column(Text, default="")
    headers_json: Mapped[dict] = mapped_column(JSON, default=dict)
    skill_markdown: Mapped[str] = mapped_column(Text, default="")
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    attach_to_agent: Mapped[bool] = mapped_column(Boolean, default=True)
    attach_to_cs: Mapped[bool] = mapped_column(Boolean, default=False)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_msg: Mapped[str] = mapped_column(Text, default="")
    call_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    embedding_model: Mapped[str] = mapped_column(String(64), default="local-hybrid-384")
    chunk_size: Mapped[int] = mapped_column(Integer, default=420)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=64)
    attach_to_agent: Mapped[bool] = mapped_column(Boolean, default=True)
    attach_to_cs: Mapped[bool] = mapped_column(Boolean, default=True)
    doc_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(24), default="text")  # text|pdf|image|video|url
    modality: Mapped[str] = mapped_column(String(24), default="text")  # text|image|video
    source_uri: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    cleaned_text: Mapped[str] = mapped_column(Text, default="")
    media_path: Mapped[str] = mapped_column(Text, default="")
    thumb_path: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    pipeline_stats_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="indexed")  # indexed|dedup_skipped|failed
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    chunk_hash: Mapped[str] = mapped_column(String(64), index=True)
    content: Mapped[str] = mapped_column(Text)
    modality: Mapped[str] = mapped_column(String(24), default="text")
    media_path: Mapped[str] = mapped_column(Text, default="")
    thumb_path: Mapped[str] = mapped_column(Text, default="")
    timestamp_label: Mapped[str] = mapped_column(String(32), default="")
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    embedding_json: Mapped[list] = mapped_column(JSON, default=list)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class CsChannel(Base):
    __tablename__ = "cs_channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # xiaohongshu|douyin|xianyu|wechat|webhook
    name: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_reply: Mapped[bool] = mapped_column(Boolean, default=True)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.22)
    kb_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    handoff_keywords_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class CsConversation(Base):
    __tablename__ = "cs_conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), default="web_sandbox", index=True)
    external_user_id: Mapped[str] = mapped_column(String(80), default="")
    customer_name: Mapped[str] = mapped_column(String(80), default="访客用户")
    status: Mapped[str] = mapped_column(String(24), default="ai_active")  # ai_active|handoff_human|closed
    last_message: Mapped[str] = mapped_column(Text, default="")
    last_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    kb_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class CsMessage(Base):
    __tablename__ = "cs_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("cs_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(24), default="customer")  # customer|assistant|human_agent
    content: Mapped[str] = mapped_column(Text, default="")
    media_type: Mapped[str] = mapped_column(String(24), default="text")  # text|image|video|mixed
    media_urls_json: Mapped[list] = mapped_column(JSON, default=list)
    citations_json: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    handoff_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_model: Mapped[str] = mapped_column(String(80), default="")
    reply_source: Mapped[str] = mapped_column(String(32), default="")  # llm_rag|llm_chat|rag_kb_fallback|kb_media_dispatch|handoff
    intent: Mapped[str] = mapped_column(String(32), default="")  # greeting|product_qa|after_sales|handoff|out_of_scope
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


class CsEvalRun(Base):
    __tablename__ = "cs_eval_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="多模态智能客服基准评测")
    kb_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, default=0)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    mrr: Mapped[float] = mapped_column(Float, default=0.0)
    multimodal_hit_rate: Mapped[float] = mapped_column(Float, default=0.0)
    keyword_accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    refusal_accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    p50_ms: Mapped[int] = mapped_column(Integer, default=0)
    p95_ms: Mapped[int] = mapped_column(Integer, default=0)
    results_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)

