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

    # Stream autonomous daily_pipeline playbook
    with client.stream("POST", f"/api/agent/sessions/{sid}/chat", json={"prompt": "一键运行今日热点全流程", "playbook": "daily_pipeline"}) as resp:
        assert resp.status_code == 200
        events = []
        for line in resp.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
        art_ev = [e for e in events if e.get("type") == "artifacts"]
        assert art_ev, "Expected artifacts event"
        artf = art_ev[-1]["artifacts"]
        assert artf.get("article_id")
        assert len(artf.get("image_urls") or []) == 6

    # Verify persistence & cleanup guard
    detail = client.get(f"/api/agent/sessions/{sid}").json()
    assert len(detail["messages"]) == 2
    assert client.delete(f"/api/agent/sessions/{sid}").status_code == 400
    assert client.delete(f"/api/agent/sessions/{sid}?confirm=true").status_code == 200
    # Cleanup created article
    client.delete(f"/api/articles/{artf['article_id']}?confirm=true")
