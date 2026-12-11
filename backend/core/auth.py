"""Optional single-user access password gate (enabled only when APP_ACCESS_PASSWORD is set)."""
from __future__ import annotations
import hashlib
import hmac
import os

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

COOKIE_NAME = "acs_session"
_PAYLOAD = "acs_auth:v1"

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _access_password() -> str:
    return os.environ.get("APP_ACCESS_PASSWORD", "").strip()


def auth_enabled() -> bool:
    return bool(_access_password())


def _secret_bytes() -> bytes:
    sec = os.environ.get("APP_SESSION_SECRET", "").strip() or _access_password()
    return hashlib.sha256(sec.encode("utf-8")).digest()


def issue_session_token() -> str:
    sig = hmac.new(_secret_bytes(), _PAYLOAD.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{_PAYLOAD}.{sig}"


def verify_session_token(token: str | None) -> bool:
    if not token or not auth_enabled():
        return not auth_enabled()
    expected = issue_session_token()
    return hmac.compare_digest(token.strip(), expected)


def verify_password(password: str) -> bool:
    target = _access_password()
    if not target:
        return True
    return hmac.compare_digest((password or "").strip(), target)


def is_authenticated(request: Request) -> bool:
    if not auth_enabled():
        return True
    if verify_session_token(request.cookies.get(COOKIE_NAME)):
        return True
    hdr = request.headers.get("x-access-token") or ""
    if hdr and verify_password(hdr):
        return True
    return False


@router.get("/status")
def auth_status(request: Request):
    return {
        "enabled": auth_enabled(),
        "authenticated": is_authenticated(request),
    }


class LoginReq(BaseModel):
    password: str = ""


@router.post("/login")
def login(req: LoginReq, response: Response):
    if not auth_enabled():
        return {"ok": True, "enabled": False, "authenticated": True}
    if not verify_password(req.password):
        raise HTTPException(401, "访问密码错误")
    response.set_cookie(
        key=COOKIE_NAME,
        value=issue_session_token(),
        httponly=True,
        samesite="lax",
        max_age=86400 * 14,
        path="/",
    )
    return {"ok": True, "enabled": True, "authenticated": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}
