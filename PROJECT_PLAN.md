# PROJECT_PLAN.md — AI Creator Studio

## 1. Phase 0 环境审查报告

| 检查项 | 结果 | 备注 |
|---|---|---|
| 工作目录 | `ai-creator-studio` | 端到端独立工作区 |
| Python | `3.12+` | 使用 `backend/.venv` 管理虚拟环境依赖 |
| Node.js / npm | `20+` | 用于前端构建与 Electron 桌面端打包 |
| 浏览器 | Chrome / Edge / Playwright Chromium | 用于 1080×1440 中文排版渲染与小红书辅助发布 |
| 中文字体 | `Noto Sans SC` / `Microsoft YaHei` / `WenQuanYi Zen Hei` | 支持 Windows 与 Linux 容器精确渲染中文图文 |
| 环境变量 | `.env`（由 `.env.example` 复制） | 所有密钥均通过环境变量或界面配置，支持规则/模板兜底 |

### 小红书发布工具 / MCP 审查结论
- 调研 `xpzouying/xiaohongshu-mcp`（Apache 2.0）与 `iyuenan3/xiaohongshu-tool`（MIT）：两者均因小红书未开放个人图文发布官方接口，采用本地浏览器自动化 + 持久化登录态。
- 决定：采用原生可审计的 Python Playwright **本地可见浏览器辅助发布器**（`backend/services/publishing/xhs_publisher.py`），严格遵守：
  1. 仅使用用户本地可见浏览器扫码/短信登录，不采集密码、不上传 Cookie。
  2. 遇到验证码或安全风控立即暂停（`paused_security`），绝不绕过或伪造指纹。
  3. 界面显著标注 **「当前为本地可见浏览器辅助发布模式（非小红书官方 API）」**。
  4. 最终发布必须经用户在确认弹窗点击 `confirmed=true` 后才执行。

## 2. 阶段式开发计划与验收标准
- **Phase 1（UI/UX 与项目骨架）**：React + TypeScript + Tailwind + Vite，参考 Linear/Notion 及设计参考图，完成 5 组导航、驾驶舱、全页面路由与深浅色主题。
- **Phase 2（全球 AI 情报中心）**：并行采集 Hacker News、GitHub Trending、GitHub API、arXiv、官方/媒体 RSS、Google News、Tavily；URL/标题去重；时间校验；10 段式情报详情。
- **Phase 3（热点选题与 AI 创作中心）**：6 维加权评分（真实性 25% / 时效 20% / 技术价值 20% / 用户价值 15% / 传播 15% / 视觉 5%）；AI 选题助手；三栏创作编辑器；6 种写作风格；版本历史与事实/禁用词检查。
- **Phase 4（AI 视觉工坊）**：6 套 1080×1440（3:4）HTML/CSS+SVG 模板；Playwright Chromium 本地中文排版渲染（Pillow 兜底）；OpenAI Image / Zhipu CogView / ComfyUI / 程序化背景；单页重绘、换图、排序、ZIP 导出与手机预览。
- **Phase 5（小红书发布工作台）**：账号状态检查、完整性校验、自动填充与预览截图、本地演练模式、强制人工确认发布、发布记录。
- **Phase 6（日历、任务调度、数据分析）**：APScheduler 定时任务与运行日志；内容日历拖拽排期；严格区分来源的运营数据看板（无真实数据时显示空状态）。
