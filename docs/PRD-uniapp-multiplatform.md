# PRD & 企业级多端架构设计文档：AI Creator Studio 跨端适配（UniApp：微信小程序 + App + H5）

> **文档状态**：已评审定稿并落地实施  
> **工程目录**：`mobile/`（与现有 `frontend/` PC Web 端、`desktop/` Electron 桌面端、`backend/` FastAPI 共享同一套业务后端）  
> **核心目标**：基于 GitHub 成熟开源 `unibest` / `vitesse-uni-app` 企业级架构范式，通过一套 Vue 3 + TypeScript + Vite 代码库同时编译输出 **移动端 H5（`/m/`）**、**微信小程序（`mp-weixin`）**、**iOS / Android App（`app`）** 以及支付宝/抖音小程序。

---

## 1. GitHub 成熟开源方案调研与技术选型

| 开源方案 | GitHub 仓库 | 核心能力与架构特点 | 本项目落地选型 |
| :--- | :--- | :--- | :--- |
| **unibest** | `unibest-tech/unibest` | 企业级 UniApp + Vue 3 + TypeScript + Vite 5 + Pinia + 请求拦截器 + 原子化样式，脱离 HBuilderX 重绑定 | **主参考蓝本**：采用 Vue 3.4 + Vite 5.2 + Pinia + TypeScript + 标准 `uni.request` 拦截器与条件编译 |
| **vitesse-uni-app** | `uni-helper/vitesse-uni-app` | 轻量模块化目录规范、清晰的 `pages.json` / `manifest.json` 跨端配置 | 借鉴目录分层与零冗余依赖打包策略 |
| **官方 `@dcloudio/*` Vue 3** | `dcloudio/uni-app` | `@dcloudio/vite-plugin-uni@vue3` 官方 CLI 编译管线，一套源码输出 `h5` / `mp-weixin` / `app` / `mp-toutiao` | 锁定 `3.0.0-5030920261208003` + `vite@5.2.8` + `vue@3.4.21` 稳定兼容矩阵 |

---

## 2. 跨端架构与后端适配设计

### 2.1 条件编译与动态服务端地址（`mobile/src/utils/env.ts`）
- **H5 端（`#ifdef H5`）**：默认复用同域相对路径 `''`（由 FastAPI 直接托管于 `/m/`），也支持手动覆盖测试环境地址。
- **微信小程序（`#ifdef MP-WEIXIN`）与 App 端（`#ifdef APP-PLUS`）**：默认指向本地/局域网或云端部署地址（如 `http://127.0.0.1:8000`），并在登录页与「我的」页面提供可视化**后端服务器地址配置与连通性检测**，无需改代码即可连接局域网 PC 或线上服务器。

### 2.2 跨端 JWT 鉴权与媒体文件安全访问
- **HTTP 请求**：`mobile/src/utils/request.ts` 封装 `uni.request`，自动注入 `Authorization: Bearer <access_token>`，遇到 `401` 时并发锁合并调用 `POST /api/auth/refresh` 刷新并持久化轮换后的双 Token，失效时自动跳转 `/pages/login/index`。
- **多媒体资源安全加载（`<image>` / `<video>`）**：微信小程序与原生 App 的 `<image>` / `<video>` 标签无法自定义 `Authorization` 请求头，因此后端 `backend/core/auth.py` 在 `GET /media/*` 路径上安全支持 `?token=<jwt>` 查询参数鉴权（同样经过 `HS256` 签名与 `token_version` 严格校验）。
- **CORS 预检放行**：`backend/main.py` 中间件显式放行 `OPTIONS` 预检请求并扩展 H5 开发端口白名单。

---

## 3. 移动端 5 大 Tab 与核心业务闭环

| 页面路径 | Tab / 类型 | 核心业务能力 |
| :--- | :--- | :--- |
| `pages/login/index` | 独立登录页 | JWT 登录 / 注册切换、记住登录态、折叠式「服务器地址配置」 |
| `pages/index/index` | Tab 1 · 工作台 | 4 项运营 KPI、快捷功能宫格、近期作品列表与多端运行环境标识 |
| `pages/intelligence/index` | Tab 2 · 情报 | 全球 AI 情报、爆款商业拆解、多模态知识库 RAG 混合检索（三段切换） |
| `pages/create/index` | Tab 3 · 创作 | 作品管理与快速新建草稿、AI 智能体对话与剧本触发、MCP / Skill 扩展开关与测试 |
| `pages/service/index` | Tab 4 · 客服 | 实时 LLM 状态、一键加载示例商品库、拍照/选图上传、多气泡图文与 `<video>` 视频回复 |
| `pages/mine/index` | Tab 5 · 我的 | 个人信息、多端打包环境说明、后端地址配置与健康检测、活跃会话与全部设备下线 |
| `pages/article-detail/index` | 二级详情页 | 1080×1440 组图 `<swiper>` 滑动预览、`uni.previewImage` 大图保存、一键复制文案发小红书 |

---

## 4. 三端构建与上线交付指引

1. **移动端 H5（已内嵌于后端 `/m/`）**：
   - 构建：`cd mobile && npm run build:h5`
   - 访问：启动后端后直接用手机或浏览器访问 `http://<服务器IP>:8000/m/`。
2. **微信小程序（`mp-weixin`）**：
   - 构建：`cd mobile && npm run build:mp-weixin`
   - 使用「微信开发者工具」导入 `mobile/dist/build/mp-weixin`（测试阶段勾选「不校验合法域名」，上线时在微信公众平台配置 `request`/`uploadFile` 合法域名并在 `manifest.json` 填入你的 `appid`）。
3. **iOS / Android 原生 App（`app`）**：
   - 构建：`cd mobile && npm run build:app`
   - 使用 HBuilderX 导入 `mobile` 或基于 `mobile/dist/build/app` 执行云打包/离线打包生成 APK / IPA。
