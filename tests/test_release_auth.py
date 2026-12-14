"""Tests for enterprise JWT (HS256) auth, Argon2id hashing, refresh rotation, rate limiting, and non-deadlock registration."""
from __future__ import annotations

import time
from fastapi.testclient import TestClient

from backend.core import auth
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import AppSetting, User


def setup_module():
    init_db()


def _cleanup_users(user_ids: list[int]) -> None:
    if not user_ids:
        return
    with session_scope() as db:
        for uid in user_ids:
            u = db.get(User, uid)
            if u:
                db.delete(u)


def test_register_without_env_secret_fast_no_lock(monkeypatch):
    """Regression test: registering when JWT_SECRET_KEY is unset and DB has no secret must NOT deadlock SQLite."""
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "0")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("ALLOW_PUBLIC_REGISTER", "true")
    auth._CACHED_SECRET = ""
    auth.reset_rate_limiter()

    with session_scope() as db:
        row = db.get(AppSetting, "jwt_secret")
        if row:
            db.delete(row)

    client = TestClient(app)
    created_ids: list[int] = []
    try:
        t0 = time.perf_counter()
        r = client.post(
            "/api/auth/register",
            json={
                "username": "jwt_nolock_1",
                "email": "jwt_nolock_1@example.com",
                "password": "Password123!",
                "display_name": "无锁测试",
            },
        )
        elapsed = time.perf_counter() - t0
        assert r.status_code == 200, r.text
        assert elapsed < 1.5, f"Registration took too long ({elapsed:.2f}s)"
        uid = r.json()["user"]["id"]
        created_ids.append(uid)

        with session_scope() as db:
            u = db.get(User, uid)
            assert u is not None
            assert u.password_hash.startswith("$argon2id$")
    finally:
        _cleanup_users(created_ids)
        auth.reset_rate_limiter()


def test_jwt_register_login_refresh_rotation_and_revocation(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "0")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-enterprise-jwt-secret-key-32bytes!!")
    monkeypatch.setenv("ALLOW_PUBLIC_REGISTER", "true")
    auth.reset_rate_limiter()

    client = TestClient(app)
    created_ids: list[int] = []

    try:
        assert client.get("/api/health").status_code == 200
        r_st = client.get("/api/auth/status")
        assert r_st.status_code == 200
        assert r_st.json()["auth_mode"] == "jwt"
        assert r_st.json()["enabled"] is True
        assert client.get("/api/articles").status_code == 401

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
        created_ids.append(d1["user"]["id"])
        assert d1["access_token"]
        assert d1["refresh_token"]

        # Duplicate rejected
        r_dup = client.post(
            "/api/auth/register",
            json={"username": "jwt_tester_1", "email": "other@example.com", "password": "Password123!"},
        )
        assert r_dup.status_code == 409

        # Bearer token unlocks protected routes; tampered token fails
        tok = d1["access_token"]
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()["username"] == "jwt_tester_1"
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {tok}tampered"}).status_code == 401

        # Logout revokes refresh token and clears cookies
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post("/api/auth/refresh", json={"refresh_token": d1["refresh_token"]}).status_code == 401

        client2 = TestClient(app)
        assert client2.get("/api/articles").status_code == 401

        # Login with email
        assert client2.post("/api/auth/login", json={"account": "jwt_tester_1@example.com", "password": "wrong"}).status_code == 401
        r_login = client2.post("/api/auth/login", json={"account": "jwt_tester_1@example.com", "password": "Password123!"})
        assert r_login.status_code == 200
        old_access = r_login.json()["access_token"]
        old_refresh = r_login.json()["refresh_token"]

        # Active sessions list shows current session
        r_sess = client2.get("/api/auth/sessions")
        assert r_sess.status_code == 200
        assert len(r_sess.json()) >= 1

        # Refresh token rotation issues a NEW refresh_token and invalidates the old one
        r_ref = client2.post("/api/auth/refresh", json={"refresh_token": old_refresh})
        assert r_ref.status_code == 200
        rotated_refresh = r_ref.json()["refresh_token"]
        assert rotated_refresh and rotated_refresh != old_refresh
        assert client2.post("/api/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401

        # Password change bumps token_version -> invalidates old access & refresh tokens
        r_upd = client2.patch(
            "/api/auth/me",
            json={"display_name": "新昵称", "current_password": "Password123!", "new_password": "NewPassword456!"},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["display_name"] == "新昵称"
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {old_access}"}).status_code == 401
        assert client.post("/api/auth/refresh", json={"refresh_token": rotated_refresh}).status_code == 401

        # logout-all invalidates all current sessions
        new_acc = r_upd.json()["access_token"]
        r_la = client2.post("/api/auth/logout-all", headers={"Authorization": f"Bearer {new_acc}"})
        assert r_la.status_code == 200
        assert client.get("/api/articles", headers={"Authorization": f"Bearer {new_acc}"}).status_code == 401

        client3 = TestClient(app)
        assert client3.post("/api/auth/login", json={"account": "jwt_tester_1", "password": "Password123!"}).status_code == 401
        assert client3.post("/api/auth/login", json={"account": "jwt_tester_1", "password": "NewPassword456!"}).status_code == 200
    finally:
        _cleanup_users(created_ids)
        auth.reset_rate_limiter()


def test_login_bruteforce_rate_limit(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "0")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-enterprise-jwt-secret-key-32bytes!!")
    auth.reset_rate_limiter()

    client = TestClient(app)
    try:
        for _ in range(5):
            r = client.post("/api/auth/login", json={"account": "nonexistent_rate_user", "password": "bad"})
            assert r.status_code == 401
        r_locked = client.post("/api/auth/login", json={"account": "nonexistent_rate_user", "password": "bad"})
        assert r_locked.status_code == 429
    finally:
        auth.reset_rate_limiter()
