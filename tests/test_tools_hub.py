"""Tests for AI Tools, MCP Servers & Agent Skills Hub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.main import app


def setup_module():
    init_db()


def test_tools_hub_crud_templates_and_probe(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    r_list = client.get("/api/tools")
    assert r_list.status_code == 200
    assert len(r_list.json()["items"]) >= 4

    r_tpl = client.get("/api/tools/templates")
    assert r_tpl.status_code == 200
    assert len(r_tpl.json()["items"]) >= 6

    created_id = None
    try:
        r_new = client.post(
            "/api/tools",
            json={
                "name": "QA Custom Skill",
                "ext_type": "skill",
                "transport": "markdown",
                "description": "QA test skill",
                "skill_markdown": "# QA Skill\n- Always verify facts before replying.",
                "attach_to_agent": True,
                "attach_to_cs": True,
            },
        )
        assert r_new.status_code == 200
        created_id = r_new.json()["id"]

        r_test = client.post(f"/api/tools/{created_id}/test")
        assert r_test.status_code == 200
        assert r_test.json()["ok"] is True

        r_patch = client.patch(f"/api/tools/{created_id}", json={"attach_to_cs": False})
        assert r_patch.status_code == 200
        assert r_patch.json()["attach_to_cs"] is False
    finally:
        if created_id:
            assert client.delete(f"/api/tools/{created_id}").status_code == 400
            assert client.delete(f"/api/tools/{created_id}?confirm=true").status_code == 200
