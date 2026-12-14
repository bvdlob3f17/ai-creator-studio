"""Unified registry & runtime bridge for MCP Servers, Agent Skills, HTTP Tools, and AI Tools."""
from __future__ import annotations
import shutil
from typing import Any

import httpx
from sqlalchemy.orm import Session

from backend.models.tables import AiExtension

EXTENSION_TEMPLATES: list[dict[str, Any]] = [
    {
        "slug": "mcp-filesystem",
        "name": "Filesystem MCP Server",
        "ext_type": "mcp",
        "transport": "stdio",
        "description": "官方标准本地文件系统 MCP，赋予智能体安全读写工作区目录与文件检索能力。",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],
        "env": {},
        "tags": ["MCP", "文件系统", "官方"],
        "attach_to_agent": True,
        "attach_to_cs": False,
    },
    {
        "slug": "mcp-fetch",
        "name": "Web Fetch MCP Server",
        "ext_type": "mcp",
        "transport": "stdio",
        "description": "网页正文抓取与 Markdown 转换 MCP，支持采集外部文档、产品页与公告。",
        "command": "uvx",
        "args": ["mcp-server-fetch"],
        "env": {},
        "tags": ["MCP", "网页抓取", "官方"],
        "attach_to_agent": True,
        "attach_to_cs": False,
    },
    {
        "slug": "mcp-playwright",
        "name": "Playwright Browser MCP",
        "ext_type": "mcp",
        "transport": "stdio",
        "description": "浏览器自动化与页面快照 MCP，用于实测网页交互、截屏与竞品数据采集。",
        "command": "npx",
        "args": ["@playwright/mcp@latest"],
        "env": {},
        "tags": ["MCP", "浏览器", "自动化"],
        "attach_to_agent": True,
        "attach_to_cs": False,
    },
    {
        "slug": "skill-xhs-humanize",
        "name": "小红书去 AI 味爆款写作 Skill",
        "ext_type": "skill",
        "transport": "markdown",
        "description": "内置小红书真人笔记口吻规范、禁用 AI 套话词库与情绪钩子结构模板。",
        "skill_markdown": (
            "# 小红书去 AI 味爆款写作规范\n"
            "- 开头前两行直接抛痛点、反常识结论或真实踩坑经历，禁止「随着AI发展」「总而言之」。\n"
            "- 禁用词：底层逻辑、闭环、赋能、抓手、降维打击、保姆级、一文看懂。\n"
            "- 段落保持 1-3 句短节奏，口语化自然过渡，结尾留轻度互动问题。\n"
        ),
        "tags": ["Skill", "小红书", "去AI味"],
        "attach_to_agent": True,
        "attach_to_cs": False,
    },
    {
        "slug": "skill-wechat-deep",
        "name": "公众号深度长文排版 Skill",
        "ext_type": "skill",
        "transport": "markdown",
        "description": "微信公众号技术深度解析写作框架：背景钩子 → 原理拆解 → 实测对比 → 落地建议。",
        "skill_markdown": (
            "# 微信公众号深度长文创作规范\n"
            "- 标题突出具体收益或反差数据，正文分 3-4 个二级小标题展开。\n"
            "- 关键结论使用引用块（>），技术方案附带清晰步骤或表格对比。\n"
        ),
        "tags": ["Skill", "公众号", "长文"],
        "attach_to_agent": True,
        "attach_to_cs": False,
    },
    {
        "slug": "skill-cs-empathy",
        "name": "高情商电商客服话术 Skill",
        "ext_type": "skill",
        "transport": "markdown",
        "description": "面向小红书/抖音/闲鱼买家的客服回复规范：先共情确认诉求，再结合知识库精准解答。",
        "skill_markdown": (
            "# 全渠道智能客服回复规范\n"
            "- 先礼貌回应客户关切，严格依据检索到的知识库文档作答，严禁编造价格、运费或售后承诺。\n"
            "- 当客户发来截图或视频时，优先结合图像/视频识别内容逐项解答。\n"
            "- 若遇到投诉、退款纠纷或低置信度问题，立即礼貌引导转接人工客服。\n"
        ),
        "tags": ["Skill", "智能客服", "话术"],
        "attach_to_agent": False,
        "attach_to_cs": True,
    },
    {
        "slug": "tool-http-webhook",
        "name": "自定义 HTTP API / Webhook 工具",
        "ext_type": "http_tool",
        "transport": "http",
        "description": "将外部企业内部 API、ERP 订单查询或工作流 Webhook 接入智能体与客服。",
        "endpoint_url": "http://127.0.0.1:8000/api/health",
        "headers": {"Content-Type": "application/json"},
        "tags": ["HTTP", "Webhook", "订单查询"],
        "attach_to_agent": True,
        "attach_to_cs": True,
    },
    {
        "slug": "ai-tool-rag-bridge",
        "name": "本地多模态 RAG 检索工具",
        "ext_type": "ai_tool",
        "transport": "builtin",
        "description": "内置向量+BM25混合知识库检索工具，自动将已挂载知识库的图文/视频片段注入推理上下文。",
        "tags": ["AI工具", "RAG", "多模态"],
        "attach_to_agent": True,
        "attach_to_cs": True,
    },
]


def ensure_default_extensions(db: Session) -> None:
    """Seed 4 clean starter extensions only when the registry table is empty."""
    if db.query(AiExtension.id).first() is not None:
        return
    starter_slugs = {"mcp-filesystem", "skill-xhs-humanize", "skill-cs-empathy", "ai-tool-rag-bridge"}
    for tpl in EXTENSION_TEMPLATES:
        if tpl["slug"] not in starter_slugs:
            continue
        db.add(
            AiExtension(
                slug=tpl["slug"],
                name=tpl["name"],
                ext_type=tpl["ext_type"],
                transport=tpl["transport"],
                description=tpl["description"],
                command=tpl.get("command", ""),
                args_json=tpl.get("args", []),
                env_json=tpl.get("env", {}),
                endpoint_url=tpl.get("endpoint_url", ""),
                headers_json=tpl.get("headers", {}),
                skill_markdown=tpl.get("skill_markdown", ""),
                tags_json=tpl.get("tags", []),
                enabled=True,
                attach_to_agent=tpl.get("attach_to_agent", True),
                attach_to_cs=tpl.get("attach_to_cs", False),
            )
        )
    db.flush()


def test_extension(ext: AiExtension) -> tuple[bool, str]:
    """Verify binary availability for stdio MCP, HTTP reachability for endpoints, or content for Skills."""
    if ext.transport == "stdio":
        cmd = (ext.command or "").strip()
        if not cmd:
            return False, "未配置启动命令（command）"
        resolved = shutil.which(cmd)
        if resolved:
            return True, f"本地可执行命令就绪：{resolved}"
        return False, f"未在 PATH 中找到命令 `{cmd}`（请安装对应运行时或改为 HTTP/SSE 传输）"

    if ext.transport in ("http", "sse"):
        url = (ext.endpoint_url or "").strip()
        if not url.startswith(("http://", "https://")):
            return False, "请填写有效的 http:// 或 https:// 接口地址"
        try:
            r = httpx.get(url, headers=ext.headers_json or {}, timeout=6.0, follow_redirects=True)
            if r.status_code < 500:
                return True, f"接口连通正常（HTTP {r.status_code}）"
            return False, f"服务端返回异常状态码 HTTP {r.status_code}"
        except Exception as exc:
            return False, f"网络探测失败：{str(exc)[:140]}"

    if ext.transport == "markdown":
        body = (ext.skill_markdown or "").strip()
        if len(body) >= 12:
            return True, f"Skill 规范校验通过（{len(body)} 字符）"
        return False, "Skill Markdown 内容过短，请补充操作指令"

    return True, "内置工具就绪"


def get_active_extensions_context(target: str = "agent", db: Session | None = None) -> str:
    """Return formatted system context of enabled extensions attached to 'agent' or 'cs'."""
    from backend.database.session import session_scope

    def _query(s: Session) -> list[AiExtension]:
        q = s.query(AiExtension).filter(AiExtension.enabled == True)  # noqa: E712
        if target == "cs":
            q = q.filter(AiExtension.attach_to_cs == True)  # noqa: E712
        else:
            q = q.filter(AiExtension.attach_to_agent == True)  # noqa: E712
        return q.order_by(AiExtension.id.asc()).all()

    if db is not None:
        rows = _query(db)
    else:
        with session_scope() as s:
            rows = _query(s)

    if not rows:
        return ""

    lines = ["\n当前已挂载的外部工具与技能扩展："]
    for r in rows[:12]:
        lines.append(f"- [{r.ext_type.upper()}/{r.transport}] {r.name}：{r.description}")
        if r.skill_markdown:
            snippet = " ".join(ln.strip() for ln in r.skill_markdown.splitlines() if ln.strip())[:240]
            lines.append(f"  技能指令：{snippet}")
    return "\n".join(lines)
