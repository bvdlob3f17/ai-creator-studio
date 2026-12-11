"""Tests for WeChat Official Account Creator Center: formatter, cover, writer, draft API, and FastAPI routes."""
from __future__ import annotations

import json
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient

from backend.main import app
from backend.database.session import init_db, session_scope
from backend.models.tables import AppSetting, Article, IntelligenceItem, WechatArticle
from backend.providers import llm_provider as llm
from backend.services.wechat import cover as cover_svc, formatter, publisher, writer as wx_writer


def setup_module():
    init_db()


def test_render_wechat_html_themes_tables_footnotes_and_xss():
    md = (
        "## 一、核心能力\n\n"
        "这是**重点内容**，还有==高亮==和`inline_code`。\n"
        "<script>alert(1)</script>\n\n"
        "> 一句金句总结。\n\n"
        "- 列表项A\n- 列表项B\n\n"
        "| 维度 | 方案A | 方案B |\n"
        "| --- | --- | --- |\n"
        "| 速度 | 快 | 慢 |\n\n"
        "```python\nprint('hi')\n```\n\n"
        "参考[官方文档](https://example.com/docs)和[GitHub](https://github.com/test/repo)。"
    )
    for t in formatter.list_themes():
        res = formatter.render_wechat_html(md, theme=t["key"], show_footnotes=True)
        html = res["html"]
        assert "<style" not in html.lower()
        assert "<script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
        assert "style=" in html
        assert "<table" in html
        assert "<blockquote" in html
        assert "参考链接" in html
        assert len(res["footnotes"]) == 2
        assert "[1]" in html and "[2]" in html

    res_no_fn = formatter.render_wechat_html(md, theme="tech_blue", show_footnotes=False)
    assert "参考链接" not in res_no_fn["html"]
    assert 'href="https://example.com/docs"' in res_no_fn["html"]


def test_wechat_cover_900x383_generation():
    with session_scope() as db:
        wa = WechatArticle(title="测试公众号 900x383 封面生成效果验证", digest="摘要测试", theme="violet_studio")
        db.add(wa)
        db.flush()
        wid = wa.id

    out_path = ""
    try:
        out_path = cover_svc.generate_wechat_cover(wid, mode="procedural")
        assert Path(out_path).is_file()
        with Image.open(out_path) as im:
            assert im.size == (900, 383)
    finally:
        if out_path and Path(out_path).exists():
            Path(out_path).unlink(missing_ok=True)
        with session_scope() as db:
            row = db.get(WechatArticle, wid)
            if row:
                db.delete(row)


def test_generate_wechat_article_from_xhs_and_assist(monkeypatch):
    with session_scope() as db:
        xhs = Article(
            title="Hindsight 开源记忆框架实测",
            body="这是一个让 Agent 拥有长期记忆的项目，单日新增 1573 Star。",
            hashtags=["AI", "Agent"],
            references_json=[{"name": "GitHub", "url": "https://github.com/hindsightai/hindsight"}],
            gen_mode="llm",
        )
        db.add(xhs)
        db.flush()
        xhs_id = xhs.id

    monkeypatch.setattr(llm, "llm_available", lambda: True)
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *a, **kw: {
            "titles": ["Hindsight 深度拆解：Agent 记忆层怎么落地？", "6.8万星的 Agent 记忆框架实测"],
            "digest": "从原理到实操，拆解 Hindsight 如何解决 Agent 健忘问题。",
            "markdown_body": "## 一、为什么 Agent 总健忘\n\n传统 RAG 缺少时间维度。\n\n## 二、Hindsight 的解法\n\n> 记忆需要随时间更新。\n\n支持语义检索与时间过滤。",
        },
    )

    wid = None
    try:
        wid = wx_writer.generate_wechat_article(source_article_id=xhs_id, style="deep_analysis", theme="tech_blue")
        with session_scope() as db:
            wa = db.get(WechatArticle, wid)
            assert wa is not None
            assert wa.gen_mode == "llm"
            assert wa.source_article_id == xhs_id
            assert "Hindsight 深度拆解" in wa.title
            assert "## 一、为什么 Agent 总健忘" in wa.markdown_body
            assert wa.cover_path and Path(wa.cover_path).is_file()

        assist_res = wx_writer.assist_wechat(wid, "de_ai_rewrite")
        assert "markdown_body" in assist_res
    finally:
        with session_scope() as db:
            if wid:
                w = db.get(WechatArticle, wid)
                if w:
                    if w.cover_path:
                        Path(w.cover_path).unlink(missing_ok=True)
                    db.delete(w)
            a = db.get(Article, xhs_id)
            if a:
                db.delete(a)


def test_wechat_publisher_draft_and_error_translation(monkeypatch):
    publisher._TOKEN_CACHE.clear()
    with session_scope() as db:
        old = db.get(AppSetting, "wechat_mp")
        old_val = dict(old.value) if old and isinstance(old.value, dict) else None
        wa = WechatArticle(
            title="公众号草稿箱推送测试",
            author="测试作者",
            digest="测试摘要",
            markdown_body="## 测试小节\n\n正文测试。",
            theme="emerald_fresh",
        )
        db.add(wa)
        db.flush()
        wid = wa.id

    publisher.save_wechat_config({"app_id": "wx1234567890", "app_secret": "sec_secret_value_123456"})
    masked = publisher.get_wechat_config(masked=True)
    assert masked["secret_configured"] is True
    assert "sec_secret_value" not in masked["secret_masked"]
    assert "app_secret" not in masked

    class FakeResp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    captured = {}

    def fake_get(url, params=None, timeout=20):
        return FakeResp({"access_token": "tok_abc_123", "expires_in": 7200})

    def fake_post(url, params=None, files=None, content=None, headers=None, timeout=45):
        if "material/add_material" in url:
            return FakeResp({"media_id": "thumb_999"})
        if "draft/add" in url:
            captured["draft_bytes"] = content
            return FakeResp({"media_id": "draft_media_888"})
        return FakeResp({})

    monkeypatch.setattr(publisher.httpx, "get", fake_get)
    monkeypatch.setattr(publisher.httpx, "post", fake_post)

    try:
        res = publisher.push_to_draft_box(wid)
        assert res["ok"] is True
        assert res["media_id"] == "draft_media_888"
        # Ensure UTF-8 Chinese was NOT escaped as \uXXXX
        raw_json = captured["draft_bytes"].decode("utf-8")
        assert "公众号草稿箱推送测试" in raw_json
        assert "\\u" not in raw_json

        err_msg = publisher._translate_wx_err(40164, "invalid ip 1.2.3.4, not in whitelist")
        assert "1.2.3.4" in err_msg and "白名单" in err_msg
    finally:
        with session_scope() as db:
            w = db.get(WechatArticle, wid)
            if w:
                if w.cover_path:
                    Path(w.cover_path).unlink(missing_ok=True)
                db.delete(w)
            cur = db.get(AppSetting, "wechat_mp")
            if cur:
                if old_val is not None:
                    cur.value = old_val
                else:
                    db.delete(cur)


def test_wechat_api_endpoints():
    init_db()
    client = TestClient(app)

    r_meta = client.get("/api/wechat/meta")
    assert r_meta.status_code == 200
    assert len(r_meta.json()["themes"]) >= 6

    r_create = client.post("/api/wechat/articles", json={"title": "API路由测试", "theme": "tech_blue"})
    assert r_create.status_code == 200
    wid = r_create.json()["id"]

    try:
        r_patch = client.patch(f"/api/wechat/articles/{wid}", json={"markdown_body": "## 标题\n\n测试**加粗**"})
        assert r_patch.status_code == 200
        assert "<h2" in r_patch.json()["rendered_html"]

        r_render = client.post(f"/api/wechat/articles/{wid}/render", json={"markdown_body": "> 引用", "theme": "warm_amber"})
        assert r_render.status_code == 200
        assert "<blockquote" in r_render.json()["html"]

        r_cfg = client.get("/api/wechat/config")
        assert r_cfg.status_code == 200
        assert "app_secret" not in r_cfg.json()
    finally:
        r_del = client.delete(f"/api/wechat/articles/{wid}?confirm=true")
        assert r_del.status_code == 200
