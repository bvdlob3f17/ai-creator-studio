"""Tests for LLM JSON extraction, Zhipu thinking control, and writer fallback."""
from __future__ import annotations

import json
from types import SimpleNamespace
import pytest

from backend.providers import llm_provider as llm
from backend.services.writing import writer
from backend.database.session import session_scope
from backend.models.tables import IntelligenceItem, Article


def test_extract_json_pure_object():
    out = llm.extract_json('{"titles": ["A", "B"], "hook": "开头"}')
    assert out == {"titles": ["A", "B"], "hook": "开头"}


def test_extract_json_think_tag_and_fence():
    raw = (
        "<think>\n先分析一下用户的要求，确保输出是 JSON。\n</think>\n"
        "好的，下面是结果：\n"
        "```json\n"
        '{"titles": ["标题1"], "hook": "钩子"}\n'
        "```\n"
        "希望有帮助。"
    )
    out = llm.extract_json(raw)
    assert out == {"titles": ["标题1"], "hook": "钩子"}


def test_extract_json_literal_multiline_and_trailing_comma():
    raw = (
        '{\n'
        '  "titles": ["标题1", "标题2",],\n'
        '  "core": "第一段内容\n\n第二段内容",\n'
        '  "cta": "你怎么看？",\n'
        '}'
    )
    out = llm.extract_json(raw)
    assert out["titles"] == ["标题1", "标题2"]
    assert "第一段内容\n\n第二段内容" == out["core"]
    assert out["cta"] == "你怎么看？"


def test_extract_json_truncated_recovery():
    raw = (
        '{"titles": ["Hindsight 上手"], "hook": "Agent 记忆框架来了", '
        '"core": "核心是让记忆可以随时间更新。", "hashtags": ["AI", "Agent"'
    )
    out = llm.extract_json(raw)
    assert out["titles"] == ["Hindsight 上手"]
    assert out["core"] == "核心是让记忆可以随时间更新。"


def test_extract_json_empty_raises():
    with pytest.raises(llm.LLMError) as exc:
        llm.extract_json("   \n  ")
    assert "空" in str(exc.value)


def test_chat_payload_zhipu_vs_generic_and_400_fallback(monkeypatch):
    calls: list[dict] = []

    class FakeResp:
        def __init__(self, status_code=200, data=None, text=""):
            self.status_code = status_code
            self._data = data or {}
            self.text = text

        def raise_for_status(self):
            if self.status_code >= 400:
                import httpx
                raise httpx.HTTPStatusError("err", request=None, response=self)

        def json(self):
            return self._data

    def fake_post(url, timeout=120, headers=None, json=None):
        calls.append({"url": url, "json": json})
        if len(calls) == 3:
            return FakeResp(status_code=400, text="unsupported response_format")
        return FakeResp(
            status_code=200,
            data={"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]},
        )

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    monkeypatch.setattr(llm, "_record", lambda *a, **kw: None)

    zhipu_cfg = {
        "id": 1, "name": "GLM", "provider": "openai_compat",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-5.3-flash", "key": "sk-test", "extra": {},
    }
    res1 = llm.chat([{"role": "user", "content": "hi"}], cfg=zhipu_cfg, json_mode=True)
    assert res1 == '{"ok": true}'
    assert calls[0]["json"]["response_format"] == {"type": "json_object"}
    assert calls[0]["json"]["thinking"] == {"type": "disabled"}

    generic_cfg = {
        "id": 2, "name": "OpenAI", "provider": "openai_compat",
        "base_url": "https://api.example.com/v1",
        "model": "gpt-4o-mini", "key": "sk-test", "extra": {},
    }
    res2 = llm.chat([{"role": "user", "content": "hi"}], cfg=generic_cfg, json_mode=True)
    assert res2 == '{"ok": true}'
    assert calls[1]["json"]["response_format"] == {"type": "json_object"}
    assert "thinking" not in calls[1]["json"]

    # Call 3 returns 400 -> Call 4 retries without extra_flags
    res3 = llm.chat([{"role": "user", "content": "hi"}], cfg=generic_cfg, json_mode=True)
    assert res3 == '{"ok": true}'
    assert "response_format" not in calls[3]["json"]


def test_writer_generate_article_with_thinking_and_list_practice(monkeypatch):
    with session_scope() as db:
        it = IntelligenceItem(
            fingerprint="test-hindsight-json-1",
            title="hindsightai/hindsight: Agent Memory That Learns",
            title_zh="Hindsight：会学习的 Agent 记忆框架",
            summary="An open-source agent memory system.",
            summary_zh="开源 Agent 记忆系统，支持时间衰减与事实更新。",
            url="https://github.com/hindsightai/hindsight",
            source_name="GitHub Trending",
            category="开源项目",
            key_data=["今日新增 ★1573", "总 Star 68491"],
            analysis={"tech_interpretation": "结合语义检索与时间置信度。"},
        )
        db.add(it)
        db.flush()
        it_id = it.id

    monkeypatch.setattr(llm, "llm_available", lambda: True)
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **kw: (
            "<think>先构思一下结构</think>\n"
            "```json\n"
            "{\n"
            '  "titles": ["Hindsight 开源记忆框架", "Agent 终于不健忘了"],\n'
            '  "hook": "做 Agent 最头疼的就是聊几轮就忘事。",\n'
            '  "core": "第一段介绍核心能力。\n\n第二段说明Star增长到68491。",\n'
            '  "tech": "它把事实抽取和时间衰减结合起来。",\n'
            '  "practice": ["1. 先跑官方 demo", "2. 接进现有 Agent"],\n'
            '  "cta": "你的 Agent 记忆方案是怎么做的？",\n'
            '  "hashtags": ["AI", "Agent", "开源项目"]\n'
            "}\n"
            "```"
        ),
    )

    aid = None
    try:
        aid = writer.generate_article(intelligence_id=it_id, style="tech_deep_dive")
        with session_scope() as db:
            art = db.get(Article, aid)
            assert art is not None
            assert art.gen_mode == "llm"
            assert "第一段介绍核心能力" in art.body
            assert "1. 先跑官方 demo\n2. 接进现有 Agent" in art.body
            assert "['" not in art.body
    finally:
        with session_scope() as db:
            if aid:
                a = db.get(Article, aid)
                if a:
                    db.delete(a)
            row = db.get(IntelligenceItem, it_id)
            if row:
                db.delete(row)


def test_template_fallback_clean_output():
    fake_it = SimpleNamespace(
        summary="",
        summary_zh="开源 Agent 记忆框架，支持动态更新与时间过滤。",
        key_data=["今日新增 ★1573", "总 Star 68491"],
        content="Hindsight learns from agent interactions.",
        analysis={"tech_interpretation": "通过结构化事实存储避免过期记忆干扰。"},
    )
    out = writer._template_fallback(fake_it, "hindsightai/hindsight：Hindsight: Agent Memory That Learns", "tech_deep_dive")
    joined = "\n".join([out["hook"], out["core"], out["tech"], out["practice"], out["cta"]])
    assert "未调用大模型" not in joined
    assert "待补充" not in joined
    assert all("一文看懂" not in t for t in out["titles"])
    assert "开源 Agent 记忆框架" in out["core"]
    assert "结构化事实存储" in out["tech"]
