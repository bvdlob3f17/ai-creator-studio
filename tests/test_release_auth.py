"""Tests for optional single-user APP_ACCESS_PASSWORD protection."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.main import app


def setup_module():
    init_db()


def test_auth_disabled_locally(monkeypatch):
    monkeypatch.delenv("APP_ACCESS_PASSWORD", raising=False)
    client = TestClient(app)

    r_st = client.get("/api/auth/status")
    assert r_st.status_code == 200
    assert r_st.json() == {"enabled": False, "authenticated": True}

    r_dash = client.get("/api/dashboard/overview")
    assert r_dash.status_code == 200


def test_auth_enabled_on_cloud(monkeypatch):
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "super-secret-cloud-pass")
    monkeypatch.setenv("APP_SESSION_SECRET", "session-signing-key")
    client = TestClient(app)

    # Exempt health & auth status remain accessible
    assert client.get("/api/health").status_code == 200
    r_st = client.get("/api/auth/status")
    assert r_st.status_code == 200
    assert r_st.json() == {"enabled": True, "authenticated": False}

    # Protected routes return 401 without login
    assert client.get("/api/articles").status_code == 401
    assert client.get("/api/dashboard/overview").status_code == 401

    # Wrong password rejected
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401

    # Correct password sets HttpOnly cookie and unlocks APIs
    r_ok = client.post("/api/auth/login", json={"password": "super-secret-cloud-pass"})
    assert r_ok.status_code == 200
    assert r_ok.json()["authenticated"] is True
    assert client.get("/api/articles").status_code == 200

    # Logout revokes access
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/articles").status_code == 401
