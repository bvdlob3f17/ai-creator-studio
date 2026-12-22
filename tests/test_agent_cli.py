from __future__ import annotations
import json
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.providers import cli_agent  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_cli_engine_discovery(client):
    engines = cli_agent.detect_cli_engines()
    assert len(engines) == 2
    assert any(e["available"] for e in engines), "Expected claude or codex CLI installed on host"
    r = client.get("/api/agent/engines")
    assert r.status_code == 200
    j = r.json()
    assert "cli_engines" in j and j["default_engine"] in ("claude_cli", "codex_cli", "http_llm")


def test_agent_session_and_daily_playbook_stream(client):
    s = client.post("/api/agent/sessions", json={"title": "E2E Playbook Test", "engine": "claude_cli"}).json()
    sid = s["id"]
    assert s["permission_mode"] == "safe_readonly"
    created_aid = None
    created_wid = None

    try:
        # Stream autonomous daily_pipeline playbook with enterprise plan/phase events
        with client.stream("POST", f"/api/agent/sessions/{sid}/chat", json={"prompt": "一键运行今日热点全流程", "playbook": "daily_pipeline"}) as resp:
            assert resp.status_code == 200
            events = []
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
            types = {e.get("type") for e in events}
            assert {"phase", "plan", "plan_update", "tool_call", "tool_result", "artifacts"} <= types
            art_ev = [e for e in events if e.get("type") == "artifacts"]
            assert art_ev, "Expected artifacts event"
            artf = art_ev[-1]["artifacts"]
            assert artf.get("article_id")
            created_aid = artf["article_id"]
            assert len(artf.get("image_urls") or []) == 6
            assert len(artf.get("plan") or []) == 4
            assert artf.get("deliverable", {}).get("clean_body")

        # Verify session enrichment, search, inline rename & WeChat import
        detail = client.get(f"/api/agent/sessions/{sid}").json()
        assert len(detail["messages"]) == 2
        asst_id = detail["messages"][1]["id"]

        renamed = client.patch(f"/api/agent/sessions/{sid}", json={"title": "E2E Renamed Agent Task"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "E2E Renamed Agent Task"

        listed = client.get("/api/agent/sessions?q=Renamed&status=artifacts").json()
        match = next((x for x in listed if x["id"] == sid), None)
        assert match is not None
        assert match["message_count"] == 2
        assert match["has_artifacts"] is True
        assert match["last_preview"]

        wx = client.post(f"/api/agent/sessions/{sid}/import-to-wechat", json={"message_id": asst_id})
        assert wx.status_code == 200
        created_wid = wx.json()["wechat_id"]
        assert created_wid > 0
    finally:
        assert client.delete(f"/api/agent/sessions/{sid}").status_code == 400
        client.delete(f"/api/agent/sessions/{sid}?confirm=true")
        if created_aid:
            client.delete(f"/api/articles/{created_aid}?confirm=true")
        if created_wid:
            client.delete(f"/api/wechat/articles/{created_wid}?confirm=true")


def test_parse_local_host_port_and_api_error_mapping():
    assert cli_agent._parse_local_host_port("http://127.0.0.1:3425") == ("127.0.0.1", 3425)
    assert cli_agent._parse_local_host_port("localhost:8080") == ("localhost", 8080)
    assert cli_agent._parse_local_host_port("https://api.anthropic.com") is None
    assert cli_agent._parse_local_host_port("") is None

    # isApiErrorMessage must map to error, not normal text
    ev1 = {
        "type": "assistant",
        "isApiErrorMessage": True,
        "message": {"content": [{"type": "text", "text": "API Error: Connection refused (ECONNREFUSED)"}]},
    }
    mapped1 = cli_agent._map_claude_event(ev1)
    assert mapped1 and mapped1[0]["type"] == "error"

    # Explicit API Error ECONNREFUSED text without flag must also map to error
    ev2 = {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": "API Error: Connection refused — a firewall or proxy may be blocking it (ECONNREFUSED)"}]},
    }
    mapped2 = cli_agent._map_claude_event(ev2)
    assert mapped2 and mapped2[0]["type"] == "error"

    # Normal text still maps to text
    ev3 = {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": "你好，我是助手。"}]},
    }
    mapped3 = cli_agent._map_claude_event(ev3)
    assert mapped3 and mapped3[0]["type"] == "text" and mapped3[0]["delta"] == "你好，我是助手。"


def test_cli_unreachable_local_proxy_fast_fallback(client, monkeypatch):
    import time
    from backend.providers import llm_provider

    warn_msg = "Claude CLI 本地代理 http://127.0.0.1:3425 未运行（端口 3425 拒绝连接）"
    monkeypatch.setattr(cli_agent, "check_cli_endpoint", lambda prov: (False, warn_msg) if prov == "claude_cli" else (True, ""))
    monkeypatch.setattr(llm_provider, "llm_available", lambda: True)
    monkeypatch.setattr(llm_provider, "chat", lambda msgs, **kw: "Fallback OK")

    # Default engine must prefer http_llm over offline CLI
    monkeypatch.setattr(
        cli_agent,
        "detect_cli_engines",
        lambda: [{"provider": "claude_cli", "name": "Claude Code CLI", "available": True, "reachable": False, "ready": False, "warning": warn_msg, "path": "claude.exe", "version": ""}],
    )
    eng_resp = client.get("/api/agent/engines")
    assert eng_resp.status_code == 200
    assert eng_resp.json()["default_engine"] == "http_llm"

    s = client.post("/api/agent/sessions", json={"title": "E2E Fallback Test", "engine": "claude_cli"}).json()
    sid = s["id"]
    try:
        t0 = time.time()
        with client.stream("POST", f"/api/agent/sessions/{sid}/chat", json={"prompt": "hello", "include_intel": False}) as resp:
            assert resp.status_code == 200
            events = []
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
        elapsed = time.time() - t0
        assert elapsed < 5.0, f"Expected fast fallback <5s, took {elapsed:.2f}s"

        status_msgs = [e.get("message", "") for e in events if e.get("type") == "status"]
        assert any("自动切换" in m for m in status_msgs), f"Expected fallback status event, got {status_msgs}"
        text_out = "".join(e.get("delta", "") for e in events if e.get("type") == "text")
        assert text_out == "Fallback OK"

        detail = client.get(f"/api/agent/sessions/{sid}").json()
        asst = detail["messages"][1]
        assert asst["status"] == "done"
        assert asst["engine"] == "http_llm"
        assert asst["content"] == "Fallback OK"
    finally:
        client.delete(f"/api/agent/sessions/{sid}?confirm=true")


def test_cli_runtime_econnrefused_fallback(client, monkeypatch):
    from backend.providers import llm_provider

    monkeypatch.setattr(cli_agent, "check_cli_endpoint", lambda prov: (True, ""))
    monkeypatch.setattr(
        cli_agent,
        "stream_cli_agent",
        lambda *a, **kw: iter([
            {"type": "status", "message": "正在调用 claude_cli..."},
            {"type": "error", "message": "API Error: Connection refused (ECONNREFUSED)"},
        ]),
    )
    monkeypatch.setattr(llm_provider, "llm_available", lambda: True)
    monkeypatch.setattr(llm_provider, "chat", lambda msgs, **kw: "Recovered OK")

    s = client.post("/api/agent/sessions", json={"title": "E2E Runtime Fallback", "engine": "claude_cli"}).json()
    sid = s["id"]
    try:
        with client.stream("POST", f"/api/agent/sessions/{sid}/chat", json={"prompt": "hello", "include_intel": False}) as resp:
            assert resp.status_code == 200
            events = [json.loads(ln[5:].strip()) for ln in resp.iter_lines() if ln.startswith("data:")]
        text_out = "".join(e.get("delta", "") for e in events if e.get("type") == "text")
        assert text_out == "Recovered OK"
        assert not any(e.get("type") == "error" for e in events)
        asst = client.get(f"/api/agent/sessions/{sid}").json()["messages"][1]
        assert asst["status"] == "done"
        assert asst["engine"] == "http_llm"
    finally:
        client.delete(f"/api/agent/sessions/{sid}?confirm=true")
