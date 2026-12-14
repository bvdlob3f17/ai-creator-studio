# PRD & 企业级架构设计文档：AI 工具库（MCP/Skill Hub）+ 多模态 RAG 知识库 + 全渠道多模态智能客服

> **文档状态**：已评审定稿并落地实施  
> **适用范围**：AI Creator Studio（Web 端 + Electron 桌面端全栈同步）  
> **核心目标**：完成「情报中心 → AI 工具库」自主扩展改造、「情报中心 → 知识库」多模态 ETL + RAG + 微调双出口链路建设，以及「账号运营 → 智能客服」多模态回复、多平台接入与自动化评测闭环。

---

## 1. GitHub 成熟开源方案调研与选型对比

| 模块 | 对标 GitHub 开源项目 | 借鉴的核心设计 | 本项目本地化落地策略 |
| :--- | :--- | :--- | :--- |
| **AI 工具库 (`/tools`)** | `mcp-skill-hub`、`lobehub/lobe-chat`、`langgenius/dify` | 统一注册 **MCP Server (`stdio`/`sse`/`http`)**、**Agent Skill (`SKILL.md`)**、**HTTP 工具** 与 **AI 工具**；支持模板市场一键安装、连通性校验、独立挂载开关 | 落地为本地零外部依赖的扩展注册中心 `AiExtension`，直接注入 `AI 智能体` 与 `智能客服` 上下文 |
| **多模态知识库 (`/knowledge`)** | `infiniflow/ragflow`、`laipz/FastGPT`、`ConardLi/easy-dataset`、`hiyouga/LLaMA-Factory` | **DeepDoc 多模态解析 + 清洗去重切分 + 向量存储 + 微调语料合成导出（Alpaca / ShareGPT / LLaVA）** | 复用本机 RapidOCR + FFmpeg + faster-whisper + `pypdf`，构建 6 步可视化 ETL + 384 维混合向量检索 + 双出口（RAG + JSONL） |
| **全渠道智能客服 (`/customer-service`)** | `chatwoot/chatwoot`、`chatwiki/chatwiki`、`explodinggradients/ragas` | 全渠道消息标准化接入、多模态图文/视频回复、置信度低/投诉自动转人工、**RAGAS 风格自动化评测** | 接入小红书/抖音/闲鱼/公众号/Webhook 标准化适配器 + 12 用例多模态评测基准中心 |

---

## 2. 数据库模型设计（8 张核心表）

1. **`ai_extensions` (`AiExtension`)**：`slug`（唯一）、`name`、`ext_type`（`mcp|skill|http_tool|ai_tool`）、`transport`（`stdio|sse|http|markdown|builtin`）、`command`、`args_json`、`env_json`、`endpoint_url`、`headers_json`、`skill_markdown`、`enabled`、`attach_to_agent`、`attach_to_cs`、`last_test_ok`、`last_test_msg`、`call_count`。
2. **`knowledge_bases` (`KnowledgeBase`)**：`name`、`description`、`embedding_model`、`chunk_size`、`chunk_overlap`、`attach_to_agent`、`attach_to_cs`、`doc_count`、`chunk_count`。
3. **`knowledge_documents` (`KnowledgeDocument`)**：`kb_id`（FK CASCADE）、`title`、`source_type`（`text|pdf|image|video|url`）、`modality`（`text|image|video`）、`content_hash`（去重校验）、`raw_text`、`cleaned_text`、`media_path`、`thumb_path`、`metadata_json`、`pipeline_stats_json`、`status`。
4. **`knowledge_chunks` (`KnowledgeChunk`)**：`kb_id`、`doc_id`（FK CASCADE）、`chunk_index`、`chunk_hash`、`content`、`modality`、`media_path`、`thumb_path`、`timestamp_label`、`metadata_json`、`embedding_json`、`token_count`。
5. **`cs_channels` (`CsChannel`)**：`platform`（`xiaohongshu|douyin|xianyu|wechat|webhook`）、`name`、`enabled`、`auto_reply`、`confidence_threshold`、`kb_ids_json`、`config_json`、`handoff_keywords_json`。
6. **`cs_conversations` (`CsConversation`)**：`platform`、`external_user_id`、`customer_name`、`status`（`ai_active|handoff_human|closed`）、`last_message`、`last_confidence`、`kb_ids_json`。
7. **`cs_messages` (`CsMessage`)**：`conversation_id`（FK CASCADE）、`role`（`customer|assistant|human_agent`）、`content`、`media_type`（`text|image|video|mixed`）、`media_urls_json`、`citations_json`、`confidence`、`latency_ms`、`handoff_triggered`。
8. **`cs_eval_runs` (`CsEvalRun`)**：`name`、`kb_id`、`total_cases`、`overall_score`、`recall_at_k`、`mrr`、`multimodal_hit_rate`、`keyword_accuracy`、`refusal_accuracy`、`p50_ms`、`p95_ms`、`results_json`。

---

## 3. 多模态 RAG 六步流水线与双出口设计

1. **多模态采集解析**：
   - 文本 / Markdown / JSON / CSV 直接读取；PDF 使用 `pypdf` 逐页抽取；
   - 图片保存至 `data/assets/kb/{kb_id}/`，调用 `extract_image_text(..., prefer_ocr=True)` 提取文字描述；
   - 视频保存至 `data/assets/kb/{kb_id}/`，FFmpeg 提取封面帧并调用 `extract_video_content()` 同步提取画面关键帧文字 + Whisper 语音口播；
   - 网页 URL 通过 `httpx` + `BeautifulSoup` 提取正文。
2. **数据清洗**：去噪、统一换行与空白、剔除控制字符与过短无效行。
3. **两级去重**：文档级 `SHA-256` 查重 + 分块级 `SHA-256` 查重。
4. **智能切分**：按段落/标题/时间轴边界切分（可配 `chunk_size` 与 `chunk_overlap`）。
5. **Metadata 提取**：自动提取关键词、摘要、模态标签、`media_url`、`thumb_url`、`timestamp_label`。
6. **向量化与双出口**：
   - 384 维 L2 归一化稠密向量（支持 OpenAI 兼容 `/embeddings` 或本地确定性词/双字 n-gram 签名向量）存入 `knowledge_chunks`；
   - **出口 A（RAG 混合检索）**：余弦相似度 + BM25/CJK-bigram 词法得分通过 **RRF** 融合，直接服务 `AI 智能体` 与 `智能客服`；
   - **出口 B（模型微调 SFT 数据集）**：一键清洗导出 **Alpaca**、**ShareGPT**、**Multimodal LLaVA** 三种标准 `.jsonl` 训练文件。

---

## 4. 全渠道多模态智能客服与评测标准

- **多模态理解与回复**：客户发送图片/视频时自动 OCR/抽帧转写；检索绑定知识库后同时返回**文本解答 + 匹配的图文/视频素材卡片 + 引用溯源 + 置信度**；命中 `转人工 / 投诉 / 退款纠纷` 或低于置信度阈值自动切换 `handoff_human`。
- **多平台扩展能力**：内置 **小红书、抖音、闲鱼、公众号、通用 Webhook** 五大渠道适配器，支持标准 Webhook 入站测试与出站格式转换。
- **多模态评测中心（12 用例基准）**：自动构建涵盖文本政策、OCR 图片海报、FFmpeg 视频教程与越界转人工的 12 条多模态测评集，量化输出 `Recall@K`、`MRR`、`Multimodal Hit Rate`、`Keyword Accuracy`、`Refusal Accuracy`、`P50/P95` 延迟与综合分。
