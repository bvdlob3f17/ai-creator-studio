"""Unit & API integration tests for the draggable workbench concierge support agent."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import AppSetting


def setup_module():
    init_db()


def test_support_config_and_catalog(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    r_cfg = client.get("/api/support/config?route=/video-clipper")
    assert r_cfg.status_code == 200
    d_cfg = r_cfg.json()
    assert d_cfg["assistant"]["short_name"] == "小创助手"
    assert d_cfg["catalog_count"] == 24
    assert len(d_cfg["prompt_cards"]) == 6
    # Route-relevant card prioritized first
    assert d_cfg["prompt_cards"][0]["route_hint"] == "/video-clipper"
    assert "视频切片工坊" in d_cfg["greeting"]

    r_cat = client.get("/api/support/catalog")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["items"]) == 24

    r_filt = client.get("/api/support/catalog?q=公众号")
    assert r_filt.status_code == 200
    assert any(it["route"] == "/wechat-editor" for it in r_filt.json()["items"])


def test_support_chat_matched_overview_and_unsupported(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    # 1. Overview query
    r_ov = client.post("/api/support/chat", json={"message": "你是谁，工作台有哪些功能？", "use_llm": False})
    assert r_ov.status_code == 200
    assert r_ov.json()["status"] == "overview"
    assert len(r_ov.json()["actions"]) >= 4

    # 2. Grounded feature matches
    cases = [
        ("怎么把小红书爆款视频的语音和画面拆解整合成作品？", "/viral-cases"),
        ("微信公众号长文怎么排版并同步到草稿箱？", "/wechat-editor"),
        ("怎么给视频自动切片、去气口并导出剪映草稿？", "/video-clipper"),
        ("在哪里配置大模型 API Key 和测试连通性？", "/settings/models"),
        ("如何批量生成 1080x1440 去 AI 味小红书配图？", "/visual-studio"),
    ]
    for q, expected_route in cases:
        r = client.post("/api/support/chat", json={"message": q, "use_llm": False})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "matched", f"Expected matched for {q}, got {body}"
        assert any(a["route"] == expected_route for a in body["actions"]), f"Missing {expected_route} in {body['actions']}"

    # 3. Unsupported / not-yet-built features must NEVER hallucinate
    unsupported_queries = [
        "请问支持一键自动发布到抖音和B站吗？",
        "有没有 AI 数字人分身和声音克隆功能？",
        "支持直播间实时监控和自动切片吗？",
        "有没有 iOS 手机端 App？",
        "能帮我做公司财务记账和发票报销吗？",
    ]
    for q in unsupported_queries:
        r = client.post("/api/support/chat", json={"message": q, "use_llm": False})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "unsupported", f"Expected unsupported for {q}, got {body}"
        assert ("暂未支持" in body["reply"]) or ("待开发" in body["reply"])
        assert body["can_log_wishlist"] is True


def test_support_feedback_wishlist_roundtrip(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    marker = "__QA_SUPPORT_WISHLIST_TEST__"
    try:
        r = client.post(
            "/api/support/feedback",
            json={"query": marker, "kind": "wishlist", "route": "/publishing"},
        )
        assert r.status_code == 200
        assert r.json()["ok"] is True

        with session_scope() as db:
            row = db.get(AppSetting, "support_wishlist")
            assert row is not None
            assert any(it.get("query") == marker for it in row.value.get("items", []))
    finally:
        with session_scope() as db:
            row = db.get(AppSetting, "support_wishlist")
            if row and isinstance(row.value, dict):
                cleaned = [it for it in row.value.get("items", []) if it.get("query") != marker]
                row.value = {"items": cleaned}
