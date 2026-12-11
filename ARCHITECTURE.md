# ARCHITECTURE.md — 系统架构设计

## 1. 总体架构
采用前后端分离 + 单机轻量部署架构（生产模式下由 FastAPI 直接托管 `frontend/dist` 与 `/media` 静态资源）：

- **前端**：React 18 + TypeScript + Vite + Tailwind CSS + TanStack React Query + Zustand + Recharts + Lucide Icons
- **后端**：Python + FastAPI + SQLAlchemy 2.0 + SQLite（WAL 模式 + 外键约束）+ APScheduler
- **浏览器引擎**：Playwright Chromium（用于 1080×1440 中文图片渲染与小红书本地可见辅助发布）

## 2. 核心业务链路与目录职责
- `backend/providers/llm_provider.py`：统一 OpenAI 兼容接口与 Anthropic Claude 接口；包含密钥脱敏与 401 熔断器。
- `backend/providers/image_provider.py`：OpenAI Image、智谱 CogView、ComfyUI 本地 API 适配器。
- `backend/services/intelligence/`：`collectors.py` 并行采集多信源；`pipeline.py` 完成 URL 规范化、指纹与标题相似度去重、分类、规则/AI 摘要与 10 段深度分析。
- `backend/services/topic_engine/scorer.py`：6 维加权选题评分、今日最优/备选推荐、自然语言选题助手。
- `backend/services/writing/writer.py`：读取博主人设，生成 6 种风格小红书文案、多版本历史快照、数字溯源与禁用词质检。
- `backend/services/image_generation/`：`templates.py` 定义 6 套 1080×1440 中文视觉模板；`renderer.py` 负责大纲拆解、溢出自动缩放字号、PNG 渲染与 ZIP 打包。
- `backend/services/publishing/xhs_publisher.py`：专用线程管理持久化浏览器上下文（`data/browser_profile/xiaohongshu`），实现登录检测、自动填充预览、安全暂停与确认发布门禁。
- `backend/workflows/`：`runner.py` 记录每次任务的开始/结束/日志/错误；`scheduler.py` 托管每日定时任务。
