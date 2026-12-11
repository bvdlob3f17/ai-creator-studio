# DATABASE_SCHEMA.md — 数据库设计

数据库文件位于 `data/database/ai_creator_studio.db`（SQLite WAL 模式，开启外键）。共 15 张核心表：

1. `sources`：情报源配置与最近抓取状态（`key`, `name`, `type`, `url`, `is_official`, `enabled`, `config`, `last_fetch_at`, `last_status`, `last_error`, `last_count`）。
2. `intelligence_items`：采集去重后的 AI 情报（`fingerprint`, `title`, `title_zh`, `summary`, `summary_zh`, `content`, `url`, `canonical_url`, `source_key`, `source_name`, `source_type`, `is_official`, `category`, `published_at`, `event_time`, `event_time_note`, `collected_at`, `heat`, `key_data`, `other_sources`, `credibility`, `virality`, `importance`, `suitable_xhs`, `analysis`, `enriched`, `enrich_mode`, `used_in_article`）。
3. `topics`：选题库与 6 维评分详情（`intelligence_id`, `title`, `angle`, `score`, `score_detail`, `recommend_reason`, `target_audience`, `viral_value`, `suggested_structure`, `score_mode`, `status`, `priority`, `favorite`, `scheduled_date`, `manual`, `rec_date`）。
4. `articles`：创作作品（`topic_id`, `title`, `title_candidates`, `hook`, `body`, `sections`, `hashtags`, `references_json`, `style`, `category`, `status`, `quality`, `gen_mode`, `visual_template`, `scheduled_at`）。
5. `article_versions`：文案修改历史快照（`article_id`, `version_no`, `title`, `body`, `hashtags`, `sections`, `note`, `created_at`）。
6. `images`：生成的 1080×1440 图文页面（`article_id`, `position`, `role`, `template`, `spec`, `bg_path`, `bg_mode`, `file_path`, `width`, `height`, `status`, `error`, `version`）。
7. `content_templates`：内置写作与视觉模板元数据。
8. `publish_accounts`：小红书发布账号状态（`platform`, `auth_mode`, `nickname`, `avatar_url`, `login_status`, `last_login_at`, `last_check_at`, `browser_status`, `note`）。
9. `publish_tasks`：发布任务与预览截图（`article_id`, `account_id`, `title`, `body`, `hashtags`, `image_paths`, `status`, `preview_path`, `error`）。
10. `publish_records`：发布结果审计记录（`task_id`, `article_id`, `platform`, `mode`, `result`, `note_url`, `detail`, `published_at`）。
11. `article_metrics`：运营效果数据（`article_id`, `views`, `likes`, `favorites`, `comments`, `shares`, `followers_delta`, `data_source`, `recorded_at`）。
12. `workflows`：工作流定义与定时 cron 配置。
13. `workflow_logs`：每次工作流运行的起止时间、状态、结构化日志与错误。
14. `model_configs`：大模型、图像模型、搜索服务配置（仅存环境变量名或本地覆盖密钥，接口永不回显明文）。
15. `app_settings`：博主人设（`persona`）、发布参数（`publishing`）、系统设置（`system`）。
