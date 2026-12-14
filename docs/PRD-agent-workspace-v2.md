# PRD & 技术架构设计文档：AI 智能体工作台 V2（企业级 3 栏任务控制台）

> **文档状态**：已评审定稿并落地实施  
> **适用范围**：AI Creator Studio（`/agent` 模块，Web 端 + Electron 桌面端同步）  
> **核心目标**：对标 GitHub 成熟企业级 Agent 工作台（OpenHands / OpenManus / LobeChat / Open WebUI），彻底修复控制栏换行、裸 Markdown 渲染与右侧产物区空置问题，建立**任务规划（Plan Checklist）→ 实时状态追踪（ReAct Timeline）→ 自动产物提取（Artifacts）**的完整企业级闭环。

---

## 1. 现状诊断与核心痛点（对照线上截图）

1. **顶部控制栏挤压换行（截图红框处）**：原中间栏仅占 `5/12` 栅格宽度，导致 `Claude Code CLI`、`工作区目录` 与 `只读安全` 控件被迫折行显示为两排，压缩对话区域高度且视觉失衡。
2. **对话流混排原始 Markdown**：模型输出的 `## 标题`、`**加粗**`、代码块及中间过程文字直接以 `whitespace-pre-wrap` 纯文本渲染，缺乏标题层级、代码块一键复制与过程/结论分层。
3. **缺少任务状态、任务规划与执行时间线**：运行过程中缺少直观的阶段状态徽章（规划中 / 执行中 / 已完成 / 失败）、可勾选的 Step-by-Step 计划清单与单步耗时统计。
4. **右侧交付面板在普通对话下长期空置**：仅 `daily_pipeline` 剧本会填充右侧「图文预览」，常规向 `Claude CLI / Codex CLI / HTTP LLM` 发起的文案创作、代码编写与策划任务，右侧一直显示空态提示。
5. **左侧历史任务会话能力单薄**：缺少关键词搜索、状态/产物筛选、按时间分组（今天 / 昨天 / 更早）、在线状态呼吸灯、行内重命名及消息数/产物徽章。
6. **SSE 流式请求鉴权缺口**：`sendMessage()` 原生 `fetch()` 未携带 `credentials: 'include'` 与 `Authorization: Bearer` 请求头，在启用 JWT 鉴权后存在被拦截风险。

---

## 2. GitHub 成熟企业级 Agent 项目调研与选型

| 开源标杆项目 | GitHub 仓库 | 核心交互与架构借鉴 |
| :--- | :--- | :--- |
| **OpenHands** | `All-Hands-AI/OpenHands` | 三栏控制台（会话历史 \| 执行流 \| 右侧 Inspector）、显式任务阶段状态徽章、实时 Plan 列表与工具调用时间线 |
| **OpenManus / Manus** | `mannaandpoem/OpenManus` | 结构化 `PlanningFlow` 步骤清单（`pending → running → done/error`）与每步耗时可视化 |
| **LobeChat** | `lobehub/lobe-chat` | 可搜索、按时间分组的历史会话列表、行内重命名、可折叠剧本面板与富文本/代码块复制 |
| **Open WebUI** | `open-webui/open-webui` | **Artifacts（交付产物）一等公民机制**：自动将对话中产出的长文/方案/代码提取到右侧独立预览与操作面板 |

### 二次开发落地策略
- 保留本项目 **WorkBuddy 风格本地 CLI Agent 引擎层**（`Claude Code CLI` / `Codex CLI` / `HTTP LLM`）与 `daily_pipeline` 一键成稿剧本的完全兼容性。
- 在 **SSE 协议层** 新增向后兼容的结构化生命周期事件（`phase`、`plan`、`plan_update`）与通用文本产物提取器（`artifacts.deliverable`）。
- 在 **前端工作台** 重构为三栏自适应 Flex 控制台（可折叠左右侧栏、单行永不换行的控制栏、Markdown 渲染器、三视图 Inspector）。

---

## 3. 企业级三栏布局与交互规格

| 区域 | 宽度与折叠 | 核心功能与体验升级 |
| :--- | :--- | :--- |
| **左侧栏：历史任务与剧本** | `264px` 固定宽度（支持一键收起/展开） | 1. 顶部 `+ 新建 Agent 任务` 主按钮<br>2. 可折叠「快捷创作剧本（Playbooks）」手风琴<br>3. 历史会话搜索框 + 状态筛选（全部 / 含产物 / 异常）<br>4. 按「今天 / 昨天 / 更早」分组，展示状态呼吸灯、引擎标识、消息数、产物徽章、相对时间与悬浮行内重命名/删除 |
| **中间栏：单行控制栏与对话流** | `flex-1 min-w-0` 自适应 | 1. **单行控制栏（`min-h-[48px] flex-nowrap`）**：左侧展示侧栏开关、可编辑会话标题与实时任务状态胶囊；右侧紧凑排列引擎选择、工作区、安全权限与 Inspector 开关<br>2. **置顶实时任务规划条**：显示当前阶段、`已完成 X/Y 步` 进度条与可展开步骤清单<br>3. **富文本对话流**：可折叠「任务规划与执行步骤」+ `<MarkdownRenderer />` 渲染 + 每条回复底部「复制正文 / 导入小红书 / 导入公众号 / 查看产物」 |
| **右侧栏：任务规划与产物 Inspector** | `370px / 400px`（支持折叠） | 1. **`任务规划`**：任务状态汇总卡 + 完整 Plan Checklist + 工具与思考时间线<br>2. **`交付产物`**：全流程时展示小红书手机预览与 6 图导出；普通对话自动提取结构化标题、字数、话题标签、正文与代码块，支持一键导入小红书/公众号<br>3. **`执行追踪`**：支持按「全部 / 工具 / 思考 / 规划 / 错误」过滤的事件卡片流与 JSON 一键复制 |

---

## 4. 后端任务状态机与 API 增强

1. **结构化 SSE 事件扩展**（`backend/services/agent/orchestrator.py`）：
   - `phase`: `planning` / `executing` / `synthesizing` / `completed` / `failed`
   - `plan`: 初始化步骤清单 `[{id, title, status, detail, duration_ms}]`
   - `plan_update`: 实时更新单个步骤状态与耗时
   - `_extract_deliverable(full_text)`: 自动从任意对话回复提取 `title`、`clean_body`、`hashtags`、`word_count`、`code_blocks`，存入 `artifacts["deliverable"]`
2. **会话与导入 API 增强**（`backend/api/agent.py`）：
   - `GET /api/agent/sessions?q=&status=`：单次批量聚合返回 `message_count`、`has_artifacts`、`last_duration_ms`、`last_preview`
   - `POST /api/agent/sessions/{sid}/import-to-wechat`：一键将智能体输出导入「公众号创作中心」生成 `WechatArticle`

---

## 5. 企业级验收清单

1. `tests/test_agent_cli.py`：验证 `phase`/`plan`/`plan_update`/`artifacts.deliverable` 事件流、会话搜索与元信息聚合、公众号导入接口，且全量 `pytest` 通过。
2. `npm run build`：`tsc --noEmit && vite build` 零报错。
3. **Playwright 真实浏览器验收**（`1280×800` 与 `1440×900` 双分辨率）：
   - 验证控制栏高度 `<= 58px` 永不换行；
   - 验证会话新建、行内重命名、搜索过滤；
   - 验证运行全流程后任务规划进度、Markdown 渲染、右侧「任务规划 / 交付产物 / 执行追踪」三栏切换与折叠；
   - 全程 0 `pageerror`、0 HTTP 500。
4. `scripts/check_release_safety.py --git` 零隐私风险，并完成 `scripts/sync_desktop.ps1` 双端同步打包。
