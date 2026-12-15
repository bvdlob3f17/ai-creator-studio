"""Tests for UniApp Multi-Platform backend support: CORS preflight, ?token= media auth, and /m/ H5 serving."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.core import auth
from backend.core.config import ASSETS_DIR, MOBILE_H5_DIST
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import User


def setup_module():
    init_db()


def test_multiplatform_cors_media_token_and_h5_route(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "0")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-multiplatform-jwt-secret-key-32b!!")
    monkeypatch.setenv("ALLOW_PUBLIC_REGISTER", "true")
    auth.reset_rate_limiter()

    client = TestClient(app)
    created_uid = None
    tmp_asset = ASSETS_DIR / "_qa_multiplatform_probe.txt"
    tmp_asset.write_text("ok", encoding="utf-8")

    try:
        # 1. CORS OPTIONS preflight must succeed (not 401)
        r_opt = client.options(
            "/api/dashboard/overview",
            headers={"Origin": "http://localhost:5174", "Access-Control-Request-Method": "GET"},
        )
        assert r_opt.status_code == 200

        # 2. Register user and get JWT for ?token= media query param check
        r_reg = client.post(
            "/api/auth/register",
            json={"username": "qa_uni_api", "email": "qa_uni_api@example.com", "password": "Password123!"},
        )
        assert r_reg.status_code == 200
        tok = r_reg.json()["access_token"]
        created_uid = r_reg.json()["user"]["id"]

        client_anon = TestClient(app)
        assert client_anon.get("/media/assets/_qa_multiplatform_probe.txt").status_code == 401
        assert client_anon.get("/media/assets/_qa_multiplatform_probe.txt?token=invalid").status_code == 401
        r_media = client_anon.get(f"/media/assets/_qa_multiplatform_probe.txt?token={tok}")
        assert r_media.status_code == 200
        assert r_media.text == "ok"

        # 3. Mobile H5 /m/ serving when built
        if MOBILE_H5_DIST.exists():
            r_h5 = client_anon.get("/m/")
            assert r_h5.status_code == 200
            assert "AI Creator Studio" in r_h5.text
    finally:
        tmp_asset.unlink(missing_ok=True)
        if created_uid:
            with session_scope() as db:
                u = db.get(User, created_uid)
                if u:
                    db.delete(u)
        auth.reset_rate_limiter()
