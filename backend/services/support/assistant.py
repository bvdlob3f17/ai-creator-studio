"""Hybrid workbench concierge assistant: grounded catalog retrieval + strict boundary refusal + optional LLM polish."""
from __future__ import annotations
import logging
import re
from typing import Any

from backend.core.config import now_bj, to_bj_iso, now_utc
from backend.database.session import session_scope
from backend.models.tables import AppSetting
from backend.providers import llm_provider as llm
from backend.services.support.catalog import (
    FEATURE_CATALOG,
    PROMPT_CARDS,
    UNSUPPORTED_CAPABILITIES,
)

log = logging.getLogger("support")

_GREETING_EXACT = {
    "你好", "您好", "hi", "hello", "hey", "在吗", "哈喽", "你好呀", "早", "早上好", "下午好", "晚上好",
}
_OVERVIEW_HINTS = (
    "有哪些功能", "有什么功能", "你能做什么", "你能干嘛", "怎么用", "功能介绍",
    "你是谁", "工作台介绍", "所有功能", "功能列表", "导航", "能帮我做什么",
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip().lower())


def _cjk_bigrams(text: str) -> set[str]:
    clean = re.sub(r"[^\u4e00-\u9fa5a-z0-9]", "", text.lower())
    if len(clean) < 2:
        return {clean} if clean else set()
    return {clean[i : i + 2] for i in range(len(clean) - 1)}


def _score_entry(query_norm: str, query_bigrams: set[str], keywords: list[str], title: str, summary: str) -> float:
    score = 0.0
    title_norm = _normalize(title)
    if title_norm and title_norm in query_norm:
        score += 12.0
    for kw in keywords:
        kn = _normalize(kw)
        if not kn:
            continue
        if kn in query_norm:
            score += 4.5 + min(len(kn), 8) * 0.45
        elif len(kn) >= 3 and query_norm in kn and len(query_norm) >= 2:
            score += 3.0

    # Bigram overlap across title + summary + keywords
    corpus = title + " " + summary + " " + " ".join(keywords)
    c_bi = _cjk_bigrams(corpus)
    if query_bigrams and c_bi:
        overlap = len(query_bigrams & c_bi)
        score += overlap * 0.65
    return score


def _time_greeting() -> str:
    h = now_bj().hour
    if h < 6:
        return "夜深了，辛苦还在打磨内容！"
    if h < 12:
        return "早上好！"
    if h < 14:
        return "中午好！"
    if h < 18:
        return "下午好！"
    return "晚上好！"


def _find_route_feature(current_route: str) -> dict | None:
    clean = (current_route or "/").split("?")[0] or "/"
    # Exact match first (including query string)
    for item in FEATURE_CATALOG:
        if item["route"] == current_route:
            return item
    for item in FEATURE_CATALOG:
        if item["route"].split("?")[0] == clean:
            return item
    return None


def get_support_config(current_route: str = "/") -> dict[str, Any]:
    cur = _find_route_feature(current_route)
    greet_prefix = _time_greeting()
    if cur:
        greeting = (
            f"{greet_prefix}我是「小创 · 工作台导航顾问」。"
            f"你当前位于【{cur['name']}】，有任何功能定位、操作步骤或能力边界问题，随时问我；"
            "工作台暂未支持的功能我也会直接告诉你。"
        )
        nudge = f"在「{cur['name']}」遇到问题？点我快速定位功能或查看操作步骤"
    else:
        greeting = (
            f"{greet_prefix}我是「小创 · 工作台导航顾问」。"
            "告诉我你想完成的创作或运营目标，我帮你秒级定位入口与操作步骤；暂未开发的功能也会如实告知。"
        )
        nudge = "不确定某个功能在哪里？点我问小创"

    # Prioritize prompt cards relevant to current route
    ordered_cards = sorted(
        PROMPT_CARDS,
        key=lambda c: 0 if c.get("route_hint") == (cur["route"] if cur else current_route) else 1,
    )
    return {
        "assistant": {
            "name": "小创 · 工作台导航顾问",
            "short_name": "小创助手",
            "tagline": "全工作台 22 个模块秒级定位 · 能力边界透明无幻觉",
            "version": "1.0",
        },
        "greeting": greeting,
        "nudge": nudge,
        "prompt_cards": ordered_cards,
        "catalog_count": len(FEATURE_CATALOG),
    }


def list_catalog(q: str = "") -> list[dict[str, Any]]:
    qn = _normalize(q)
    items = FEATURE_CATALOG
    if qn:
        qbi = _cjk_bigrams(qn)
        scored = []
        for it in FEATURE_CATALOG:
            s = _score_entry(qn, qbi, it["keywords"], it["name"], it["summary"])
            if s >= 1.2 or qn in _normalize(it["group"]):
                scored.append((s, it))
        scored.sort(key=lambda x: x[0], reverse=True)
        items = [it for _, it in scored]
    return [
        {
            "id": it["id"],
            "group": it["group"],
            "name": it["name"],
            "route": it["route"],
            "summary": it["summary"],
            "steps": it["steps"],
        }
        for it in items
    ]


def _format_matched_answer(matches: list[dict], current_route: str) -> str:
    top = matches[0]
    lines = [
        f"你可以使用工作台的 **【{top['group']} → {top['name']}】**（入口：`{top['route']}`）来完成这件事。",
        f"\n{top['summary']}",
        "\n**操作步骤：**",
    ]
    for idx, step in enumerate(top["steps"], 1):
        lines.append(f"{idx}. {step}")
    if top.get("highlights"):
        lines.append(f"\n> 亮点：{top['highlights']}")
    if top.get("limitations"):
        lines.append(f"> 边界提示：{top['limitations']}")
    if len(matches) > 1:
        others = "、".join(f"「{m['name']}」" for m in matches[1:])
        lines.append(f"\n相关联动入口：{others}，点击下方快捷按钮即可直接跳转。")
    return "\n".join(lines)


def _format_overview_answer() -> str:
    groups: dict[str, list[str]] = {}
    for it in FEATURE_CATALOG:
        groups.setdefault(it["group"], []).append(it["name"])
    lines = [
        "你好！我是 **小创 · 工作台导航顾问**，可以帮你快速定位工作台功能、梳理操作流程，并如实告知能力边界。",
        "\n目前工作台共上线 **5 大板块 · 22 个核心功能模块**：",
    ]
    for g, names in groups.items():
        lines.append(f"- **{g}**：{' / '.join(names)}")
    lines.append("\n你可以直接告诉我你想做什么（例如「怎么拆解小红书爆款」「在哪里配 API Key」），或点击下方常用入口直接跳转。")
    return "\n".join(lines)


def _polish_with_llm(
    message: str,
    matched_features: list[dict],
    history: list[dict] | None,
    fallback_text: str,
) -> tuple[str, str]:
    """Optionally polish a grounded answer with the configured LLM without ever inventing capabilities."""
    context_blocks = []
    for f in matched_features:
        steps_txt = "；".join(f["steps"])
        context_blocks.append(
            f"- 模块名称：{f['group']} → {f['name']}（路由：{f['route']}）\n"
            f"  简介：{f['summary']}\n"
            f"  步骤：{steps_txt}\n"
            f"  边界限制：{f['limitations']}"
        )
    system_prompt = (
        "你是 AI Creator Studio 工作台右下角的导航客服「小创」。\n"
        "请严格基于下面给出的【已核实工作台功能资料】回答用户问题：\n"
        "1. 只能提及资料中明确存在的功能、模块名、路由和步骤，绝对禁止编造不存在的按钮、功能或平台。\n"
        "2. 语气温和专业、条理清晰（使用 1-3 句摘要 + 编号步骤），字数控制在 220 字以内。\n"
        "3. 如果用户问到了资料里边界限制明确不支持的内容，必须明确说明「暂未支持」。\n\n"
        "【已核实工作台功能资料】\n" + "\n".join(context_blocks)
    )
    msgs: list[dict] = [{"role": "system", "content": system_prompt}]
    for h in (history or [])[-4:]:
        role = h.get("role")
        content = (h.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            msgs.append({"role": role, "content": content[:400]})
    msgs.append({"role": "user", "content": message.strip()})

    try:
        out = (llm.chat(msgs, temperature=0.3, max_tokens=450, timeout=12, disable_thinking=True) or "").strip()
        if len(out) >= 18:
            return out, "llm+knowledge_base"
    except Exception as exc:
        log.debug("Support LLM polish skipped, using deterministic KB answer: %s", exc)
    return fallback_text, "knowledge_base"


def answer_query(
    message: str,
    history: list[dict] | None = None,
    current_route: str = "/",
    use_llm: bool = True,
) -> dict[str, Any]:
    raw = (message or "").strip()
    qn = _normalize(raw)
    if not qn:
        return {
            "status": "overview",
            "reply": "请告诉我你想了解的功能或操作需求，我会帮你定位对应模块。",
            "source": "knowledge_base",
            "actions": [],
            "follow_ups": ["有哪些核心功能？", "怎么把爆款整合成作品？", "在哪里配置模型 API Key？"],
            "can_log_wishlist": False,
            "matched_ids": [],
        }

    # 1. Greeting or global overview query
    if qn in _GREETING_EXACT or any(h in qn for h in _OVERVIEW_HINTS):
        quick = [
            it for it in FEATURE_CATALOG
            if it["id"] in ("viral_cases", "editor", "wechat_editor", "video_clipper", "publishing")
        ]
        return {
            "status": "overview",
            "reply": _format_overview_answer(),
            "source": "knowledge_base",
            "actions": [
                {"id": m["id"], "label": f"前往「{m['name']}」", "route": m["route"], "group": m["group"], "summary": m["summary"]}
                for m in quick
            ],
            "follow_ups": [
                "怎么拆解并整合小红书爆款？",
                "视频切片工坊支持哪些剪辑功能？",
                "工作台支持一键发抖音吗？",
            ],
            "can_log_wishlist": False,
            "matched_ids": [m["id"] for m in quick],
        }

    qbi = _cjk_bigrams(qn)

    # 2. Score against explicit unsupported / roadmap capabilities first
    best_unsup: tuple[float, dict] | None = None
    for item in UNSUPPORTED_CAPABILITIES:
        s = _score_entry(qn, qbi, item["keywords"], item["name"], item["reason"])
        if best_unsup is None or s > best_unsup[0]:
            best_unsup = (s, item)

    # 3. Score against grounded workbench catalog
    scored_features: list[tuple[float, dict]] = []
    for item in FEATURE_CATALOG:
        s = _score_entry(qn, qbi, item["keywords"], item["name"], item["summary"])
        if s > 0:
            scored_features.append((s, item))
    scored_features.sort(key=lambda x: x[0], reverse=True)

    top_feat_score = scored_features[0][0] if scored_features else 0.0
    top_unsup_score = best_unsup[0] if best_unsup else 0.0

    # Explicit unsupported capability wins if strongly matched and beats or rivals feature score
    if best_unsup and top_unsup_score >= 4.0 and top_unsup_score >= top_feat_score * 0.8:
        unsup = best_unsup[1]
        lines = [
            f"关于 **「{unsup['name']}」**：",
            f"\n{unsup['reason']}",
        ]
        actions = []
        alt = unsup.get("alternative")
        if alt:
            lines.append(f"\n**当前可用替代方案：** {alt['note']}")
            actions.append({"id": unsup["id"], "label": alt["label"], "route": alt["route"], "group": "替代方案", "summary": alt["note"]})
        lines.append("\n如果你非常需要该能力，可以点击下方「登记到待开发清单」，我们会优先排期评估。")
        return {
            "status": "unsupported",
            "reply": "\n".join(lines),
            "source": "knowledge_base",
            "actions": actions,
            "follow_ups": ["目前支持哪些发布方式？", "工作台全部 22 个功能有哪些？"],
            "can_log_wishlist": True,
            "matched_ids": [],
        }

    # No confident match in workbench catalog -> strictly refuse instead of hallucinating
    if top_feat_score < 2.2:
        return {
            "status": "unsupported",
            "reply": (
                f"我在当前工作台的 22 个已上线模块中暂未找到与「{raw[:36]}」直接匹配的功能，"
                "**当前工作台暂未支持该功能，属于待开发/规划项**。\n\n"
                "你可以换个关键词再问我，或者点击「功能地图」查看全部已有模块；"
                "如果是新需求，欢迎点击下方按钮登记到待开发清单。"
            ),
            "source": "knowledge_base",
            "actions": [],
            "follow_ups": ["工作台有哪些功能？", "在哪里配置大模型 API？"],
            "can_log_wishlist": True,
            "matched_ids": [],
        }

    # 4. Grounded feature match(es)
    top_matches = [it for s, it in scored_features[:3] if s >= max(2.2, top_feat_score * 0.48)]
    if not top_matches:
        top_matches = [scored_features[0][1]]

    fallback_reply = _format_matched_answer(top_matches, current_route)
    if use_llm and llm.llm_available():
        reply_text, source = _polish_with_llm(raw, top_matches, history, fallback_reply)
    else:
        reply_text, source = fallback_reply, "knowledge_base"

    actions = [
        {
            "id": m["id"],
            "label": f"前往「{m['name']}」",
            "route": m["route"],
            "group": m["group"],
            "summary": m["summary"],
        }
        for m in top_matches
    ]
    follow_ups = []
    if top_matches[0]["id"] != "settings_models":
        follow_ups.append(f"使用「{top_matches[0]['name']}」前需要配置什么？")
    follow_ups.append("工作台还有哪些常用功能？")

    return {
        "status": "matched",
        "reply": reply_text,
        "source": source,
        "actions": actions,
        "follow_ups": follow_ups[:3],
        "can_log_wishlist": False,
        "matched_ids": [m["id"] for m in top_matches],
    }


def record_feedback(
    query: str,
    kind: str = "wishlist",
    note: str = "",
    route: str = "/",
    username: str = "",
) -> dict[str, Any]:
    clean_q = (query or "").strip()[:300]
    if not clean_q:
        return {"ok": False, "count": 0}

    entry = {
        "query": clean_q,
        "kind": (kind or "wishlist")[:24],
        "note": (note or "").strip()[:300],
        "route": (route or "/")[:120],
        "username": (username or "")[:64],
        "created_at": to_bj_iso(now_utc()),
    }
    with session_scope() as db:
        row = db.get(AppSetting, "support_wishlist")
        items = list(row.value.get("items", [])) if (row and isinstance(row.value, dict)) else []
        items.insert(0, entry)
        items = items[:200]
        if not row:
            db.add(AppSetting(key="support_wishlist", value={"items": items}))
        else:
            row.value = {"items": items}
        return {"ok": True, "count": len(items), "entry": entry}
