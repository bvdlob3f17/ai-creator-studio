"""Tests for enterprise JWT (HS256) user registration, login, refresh, profile update, and logout."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import User


def setup_module():
    init_db()


def test_jwt_register_login_refresh_profile_and_logout(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "0")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-enterprise-jwt-secret-key-32bytes!!")
    monkeypatch.setenv("ALLOW_PUBLIC_REGISTER", "true")

    client = TestClient(app)
    created_ids: list[int] = []

    try:
        # 1. Unauthenticated requests blocked on protected endpoints, exempt on health/status
        assert client.get("/api/health").status_code == 200
        r_st = client.get("/api/auth/status")
        assert r_st.status_code == 200
        assert r_st.json()["auth_mode"] == "jwt"
        assert r_st.json()["enabled"] is True
        assert client.get("/api/articles").status_code == 401

        # 2. Register user 1
        r_reg1 = client.post(
            "/api/auth/register",
            json={
                "username": "jwt_tester_1",
                "email": "jwt_tester_1@example.com",
                "password": "Password123!",
                "display_name": "测试主理人",
            },
        )
        assert r_reg1.status_code == 200
        d1 = r_reg1.json()
        assert d1["ok"] is True
        assert d1["token_type"] == "bearer"
        assert d1["access_token"]
        assert d1["refresh_token"]
        created_ids.append(d1["user"]["id"])

        # Duplicate username/email rejected with 409
        r_dup = client.post(
            "/api/auth/register",
            json={"username": "jwt_tester_1", "email": "other@example.com", "password": "Password123!"},
        )
        assert r_dup.status_code == 409

        # 3. Bearer token unlocks protected routes; tampered token fails
        tok = d1["access_token"]
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()["username"] == "jwt_tester_1"
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {tok}tampered"}).status_code == 401

        # 4. Logout clears cookies; cookie-less call without Bearer returns 401
        assert client.post("/api/auth/logout").status_code == 200
        client2 = TestClient(app)
        assert client2.get("/api/articles").status_code == 401

        # 5. Login with email + wrong password fails, right password succeeds
        assert client2.post("/api/auth/login", json={"account": "jwt_tester_1@example.com", "password": "wrong"}).status_code == 401
        r_login = client2.post("/api/auth/login", json={"account": "jwt_tester_1@example.com", "password": "Password123!"})
        assert r_login.status_code == 200
        assert r_login.json()["user"]["username"] == "jwt_tester_1"
        assert client2.get("/api/articles").status_code == 200

        # 6. Refresh token issues fresh access JWT
        r_ref = client2.post("/api/auth/refresh", json={"refresh_token": d1["refresh_token"]})
        assert r_ref.status_code == 200
        assert r_ref.json()["access_token"]

        # 7. Update profile & password via PATCH /api/auth/me
        r_upd = client2.patch(
            "/api/auth/me",
            json={"display_name": "新昵称", "current_password": "Password123!", "new_password": "NewPassword456!"},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["display_name"] == "新昵称"

        client3 = TestClient(app)
        assert client3.post("/api/auth/login", json={"account": "jwt_tester_1", "password": "Password123!"}).status_code == 401
        assert client3.post("/api/auth/login", json={"account": "jwt_tester_1", "password": "NewPassword456!"}).status_code == 200
    finally:
        with session_scope() as db:
            for uid in created_ids:
                u = db.get(User, uid)
                if u:
                    db.delete(u)
