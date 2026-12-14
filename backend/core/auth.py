"""Enterprise JWT (HS256) user authentication, registration, refresh, and profile API."""
from __future__ import annotations
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import or_

from backend.core.config import now_utc, to_bj_iso
from backend.database.session import session_scope
from backend.models.tables import AppSetting, User

ACCESS_COOKIE = "acs_access_token"
REFRESH_COOKIE = "acs_refresh_token"
ACCESS_TTL_SEC = 7200       # 2 hours
REFRESH_TTL_SEC = 86400 * 14  # 14 days
_JWT_ALG = "HS256"
_CACHED_SECRET: str = ""
_AVATAR_PALETTE = ("#6D5EF5", "#4F46E5", "#7C3AED", "#EC4899", "#0EA5E9", "#10B981")

router = APIRouter(prefix="/api/auth", tags=["auth"])


def auth_enabled() -> bool:
    """Enforce JWT auth everywhere except when unit-test bypass is explicitly set."""
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("ACS_TEST_BYPASS_AUTH") == "1":
        return False
    return True


def _allow_public_register() -> bool:
    val = os.environ.get("ALLOW_PUBLIC_REGISTER", "true").strip().lower()
    return val not in ("0", "false", "no", "off")


def _get_jwt_secret() -> str:
    global _CACHED_SECRET
    env_sec = os.environ.get("JWT_SECRET_KEY", "").strip()
    if env_sec:
        return env_sec
    if _CACHED_SECRET:
        return _CACHED_SECRET
    with session_scope() as db:
        row = db.get(AppSetting, "jwt_secret")
        if row and isinstance(row.value, dict) and row.value.get("secret"):
            _CACHED_SECRET = str(row.value["secret"])
            return _CACHED_SECRET
        sec = secrets.token_hex(32)
        if not row:
            db.add(AppSetting(key="jwt_secret", value={"secret": sec}))
        else:
            row.value = {"secret": sec}
        _CACHED_SECRET = sec
        return sec


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 260_000)
    return f"pbkdf2_sha256$260000${salt}${dk.hex()}"


def verify_password_hash(password: str, stored: str) -> bool:
    try:
        scheme, iters_s, salt, digest_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), digest_hex)
    except Exception:
        return False


def _user_dict(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "display_name": u.display_name or u.username,
        "avatar_color": u.avatar_color or "#6D5EF5",
        "role": u.role,
        "is_active": bool(u.is_active),
        "last_login_at": to_bj_iso(u.last_login_at),
        "created_at": to_bj_iso(u.created_at),
    }


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(seconds=ACCESS_TTL_SEC),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=_JWT_ALG)


def create_refresh_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(seconds=REFRESH_TTL_SEC),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=_JWT_ALG)


def decode_jwt(token: str, expected_type: str = "access") -> dict | None:
    if not token:
        return None
    try:
        data = jwt.decode(token.strip(), _get_jwt_secret(), algorithms=[_JWT_ALG])
        if data.get("type") != expected_type:
            return None
        return data
    except Exception:
        return None


def _extract_bearer_or_cookie(request: Request, cookie_name: str) -> str:
    auth_hdr = request.headers.get("authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return (request.cookies.get(cookie_name) or "").strip()


def get_request_user(request: Request) -> dict | None:
    token = _extract_bearer_or_cookie(request, ACCESS_COOKIE)
    claims = decode_jwt(token, expected_type="access")
    if not claims:
        return None
    try:
        uid = int(claims.get("sub", 0))
    except Exception:
        return None
    with session_scope() as db:
        u = db.get(User, uid)
        if not u or not u.is_active:
            return None
        return _user_dict(u)


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str | None = None) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE,
        value=access_token,
        httponly=True,
        samesite="lax",
        max_age=ACCESS_TTL_SEC,
        path="/",
    )
    if refresh_token is not None:
        response.set_cookie(
            key=REFRESH_COOKIE,
            value=refresh_token,
            httponly=True,
            samesite="lax",
            max_age=REFRESH_TTL_SEC,
            path="/",
        )


@router.get("/status")
def auth_status(request: Request):
    with session_scope() as db:
        has_users = db.query(User.id).first() is not None
    user = get_request_user(request)
    return {
        "auth_mode": "jwt",
        "enabled": auth_enabled(),
        "has_users": has_users,
        "allow_register": (not has_users) or _allow_public_register(),
        "authenticated": (user is not None) if auth_enabled() else True,
        "user": user,
    }


class RegisterReq(BaseModel):
    username: str
    email: str
    password: str
    display_name: str = ""


@router.post("/register")
def register(req: RegisterReq, response: Response):
    uname = (req.username or "").strip()
    email = (req.email or "").strip().lower()
    pwd = req.password or ""
    dname = (req.display_name or "").strip() or uname

    if not re.match(r"^[A-Za-z0-9_.\-\u4e00-\u9fa5]{3,32}$", uname):
        raise HTTPException(422, "用户名需为 3-32 位字母、数字、下划线或中文（不能含空格）")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(422, "请输入有效的邮箱地址")
    if len(pwd) < 6:
        raise HTTPException(422, "密码长度至少需要 6 位")

    with session_scope() as db:
        total_users = db.query(User.id).count()
        if total_users > 0 and not _allow_public_register():
            raise HTTPException(403, "当前已关闭公开注册，请联系管理员开通账号")
        exists = db.query(User).filter(or_(User.username == uname, User.email == email)).first()
        if exists:
            raise HTTPException(409, "用户名或邮箱已被注册")

        role = "admin" if total_users == 0 else "member"
        color = _AVATAR_PALETTE[total_users % len(_AVATAR_PALETTE)]
        u = User(
            username=uname,
            email=email,
            display_name=dname[:64],
            avatar_color=color,
            password_hash=hash_password(pwd),
            role=role,
            is_active=True,
            last_login_at=now_utc(),
        )
        db.add(u)
        db.flush()
        ud = _user_dict(u)
        acc = create_access_token(u)
        ref = create_refresh_token(u)

    _set_auth_cookies(response, acc, ref)
    return {
        "ok": True,
        "access_token": acc,
        "refresh_token": ref,
        "token_type": "bearer",
        "expires_in": ACCESS_TTL_SEC,
        "user": ud,
    }


class LoginReq(BaseModel):
    account: str = ""
    password: str = ""


@router.post("/login")
def login(req: LoginReq, response: Response):
    acct = (req.account or "").strip()
    pwd = req.password or ""
    if not acct or not pwd:
        raise HTTPException(422, "请输入账号与密码")

    with session_scope() as db:
        u = db.query(User).filter(or_(User.username == acct, User.email == acct.lower())).first()
        if not u or not verify_password_hash(pwd, u.password_hash):
            raise HTTPException(401, "账号或密码错误")
        if not u.is_active:
            raise HTTPException(403, "该账号已被停用")
        u.last_login_at = now_utc()
        db.flush()
        ud = _user_dict(u)
        acc = create_access_token(u)
        ref = create_refresh_token(u)

    _set_auth_cookies(response, acc, ref)
    return {
        "ok": True,
        "access_token": acc,
        "refresh_token": ref,
        "token_type": "bearer",
        "expires_in": ACCESS_TTL_SEC,
        "user": ud,
    }


class RefreshReq(BaseModel):
    refresh_token: str = ""


@router.post("/refresh")
def refresh(request: Request, response: Response, req: RefreshReq | None = None):
    tok = ((req.refresh_token if req else "") or "").strip() or (request.cookies.get(REFRESH_COOKIE) or "").strip()
    claims = decode_jwt(tok, expected_type="refresh")
    if not claims:
        raise HTTPException(401, "登录凭证已过期，请重新登录")
    uid = int(claims.get("sub", 0))
    with session_scope() as db:
        u = db.get(User, uid)
        if not u or not u.is_active:
            raise HTTPException(401, "用户不存在或已停用")
        ud = _user_dict(u)
        acc = create_access_token(u)

    _set_auth_cookies(response, acc)
    return {
        "ok": True,
        "access_token": acc,
        "token_type": "bearer",
        "expires_in": ACCESS_TTL_SEC,
        "user": ud,
    }


@router.get("/me")
def me(request: Request):
    user = get_request_user(request)
    if not user:
        raise HTTPException(401, "未认证，请先登录")
    return user


class UpdateMeReq(BaseModel):
    display_name: str | None = None
    email: str | None = None
    current_password: str | None = None
    new_password: str | None = None


@router.patch("/me")
def update_me(request: Request, req: UpdateMeReq):
    user = get_request_user(request)
    if not user:
        raise HTTPException(401, "未认证，请先登录")

    with session_scope() as db:
        u = db.get(User, user["id"])
        if not u:
            raise HTTPException(404, "用户不存在")
        if req.display_name is not None:
            dn = req.display_name.strip()
            if dn:
                u.display_name = dn[:64]
        if req.email is not None:
            em = req.email.strip().lower()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", em):
                raise HTTPException(422, "请输入有效的邮箱地址")
            dup = db.query(User).filter(User.email == em, User.id != u.id).first()
            if dup:
                raise HTTPException(409, "该邮箱已被其他账号使用")
            u.email = em
        if req.new_password:
            if not req.current_password or not verify_password_hash(req.current_password, u.password_hash):
                raise HTTPException(400, "原密码不正确")
            if len(req.new_password) < 6:
                raise HTTPException(422, "新密码长度至少需要 6 位")
            u.password_hash = hash_password(req.new_password)
        db.flush()
        return _user_dict(u)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=ACCESS_COOKIE, path="/")
    response.delete_cookie(key=REFRESH_COOKIE, path="/")
    return {"ok": True}
