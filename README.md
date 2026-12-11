# AI Creator Studio —— AI 博主智能内容创作与运营工作台

面向 AI 技术创作者与自媒体团队的端到端智能内容生产平台，覆盖 **全球 AI 情报采集 → 爆款分析与拆解 → 小红书图文创作 → 微信公众号长文排版 → 短视频智能切片剪辑 → 发布辅助与数据分析**。
链接：https://ai-creator-studio-production-1458fc0d.up.railway.app/settings/system
---

## 核心功能模块

1. **全球 AI 情报中心 & 热点选题引擎**
   - 并行采集 Hacker News、GitHub Trending、GitHub API、arXiv、主流 AI 官方博客与媒体 RSS、Google News、Tavily。
   - 多维度加权评分（真实性、时效性、技术价值、用户价值、传播力、视觉化潜力），支持实时进度追踪。
2. **爆款分析与整合**
   - 提取爆款图文/视频内容（FFmpeg 音视频分离 + `faster-whisper` 语音转写 + 关键帧提取），提纯核心论点并一键整合进入创作中心。
3. **小红书创作中心 & AI 视觉工坊**
   - 去 AI 味写作引擎、版本快照、合规与禁用词检测；内置备忘录手记风、极简杂志风、技术知识卡片等多套 `1080×1440` 模板，支持程序化背景与 AI 生图。
4. **微信公众号创作中心**
   - 支持从已有小红书作品一键扩写、选题/情报生成或 Markdown 自由创作；内置 6 套微信内联 CSS 主题与手机端实时预览。
   - 支持 **一键复制微信富文本**（直接 `Ctrl+V` 粘贴到公众号后台不丢格式）以及可选 **公众号草稿箱 API 直推**，并自动生成 `900×383` 头条封面。
5. **视频切片工坊（V2）**
   - 支持本地视频上传、链接导入（`yt-dlp`）及爆款库视频导入；本地 `faster-whisper` 字幕识别 + FFmpeg 镜头切点检测 + AI 高光选段。
   - 支持 **爆款视频拉片拆解与模仿剪辑**、**自动去气口（Jump-Cut）**、**黄金 3 秒前置**、**倍速与响度均衡**、**9:16 竖屏（模糊背景/居中裁剪）**、**中文 ASS 字幕烧录** 以及 **剪映草稿包导出**。

---

## 技术栈

- **前端**：React 18 + TypeScript + Vite + Tailwind CSS + TanStack Query
- **后端**：Python 3.12+ + FastAPI + SQLAlchemy (SQLite) + APScheduler
- **桌面端**：Electron（同步提供 Windows 桌面端与 Web 端）
- **音视频 / 排版引擎**：FFmpeg + `faster-whisper` + `yt-dlp` + Pillow + Playwright

---

## 快速开始

### 方式一：Docker 一键运行（推荐用于服务器）

```bash
cp .env.example .env
# 按需填写 APP_ACCESS_PASSWORD 与大模型 API Key
docker compose up -d --build
```

启动后访问 `http://127.0.0.1:8000`（健康检查接口：`/api/health`）。所有数据库与媒体资产持久化在 `./data` 目录。

### 方式二：本地源码运行

1. **后端**
   ```bash
   python -m venv backend/.venv
   # Windows: backend\.venv\Scripts\activate
   # Linux/macOS: source backend/.venv/bin/activate
   pip install -r backend/requirements.txt
   uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
2. **前端**
   ```bash
   cd frontend
   npm install
   npm run build
   ```
   构建产物位于 `frontend/dist`，后端会自动托管 SPA 页面。

---

## 云平台一键部署（Railway / Render / Zeabur）

仓库根目录已内置生产级多阶段 `Dockerfile`、`railway.toml` 与 `render.yaml`，支持动态 `$PORT` 绑定与 `/api/health` 健康检查：

1. 将本仓库 Fork 或推送到你的 GitHub 仓库（`.gitignore` 已严格屏蔽 `data/`、`.env`、本地数据库与构建产物）。
2. 在 **Railway** / **Render** / **Zeabur** 中选择 **Deploy from GitHub Repo**（自动识别 `Dockerfile`）。
3. 挂载持久化磁盘到 `/app/data`（保留 SQLite 数据库与生成的图片/视频）。
4. 配置环境变量：
   - **`APP_ACCESS_PASSWORD`（强烈建议公网设置）**：设置后将自动开启单用户密码登录门禁，防止陌生人访问或消耗 API 额度；本地留空则免密直进。
   - `GLM_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `TAVILY_API_KEY`（也可登录网页后在「系统设置 → 模型与 API」配置）。

---

## 安全与隐私说明

- 所有密钥仅读取环境变量或本地 SQLite，接口响应一律脱敏掩码。
- 运行 `python scripts/check_release_safety.py` 可在提交前自动扫描隐私路径、本地数据与硬编码密钥。
- 小红书发布模块采用本地可见浏览器辅助模式，不绕过验证码或风控，最终发布须经人工显式确认。

## License

[MIT](./LICENSE)
