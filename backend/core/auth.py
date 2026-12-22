"""Enterprise JWT (HS256) user authentication, Argon2id hashing, refresh rotation, and session management."""
from __future__ import annotations
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.core.config import now_utc, to_bj_iso
from backend.database.session import session_scope
from backend.models.tables import AppSetting, RefreshToken, User

ACCESS_COOKIE = "acs_access_token"
REFRESH_COOKIE = "acs_refresh_token"
ACCESS_TTL_SEC = 7200          # 2 hours
REFRESH_TTL_SEC = 86400 * 14   # 14 days
_JWT_ALG = "HS256"
_CACHED_SECRET: str = ""
_SECRET_LOCK = threading.Lock()
_AVATAR_PALETTE = ("#6D5EF5", "#4F46E5", "#7C3AED", "#EC4899", "#0EA5E9", "#10B981")

_ARGON2 = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

# Sliding-window brute-force protection: 5 failures in 300s -> 60s lockout
_MAX_FAILS = 5
_WINDOW_SEC = 300.0
_LOCKOUT_SEC = 60.0
_RATE_LOCK = threading.Lock()
_LOGIN_FAILS: dict[str, list[float]] = {}
_LOCKED_UNTIL: dict[str, float] = {}

router = APIRouter(prefix="/api/auth", tags=["auth"])


def auth_enabled() -> bool:
    """Enforce JWT auth everywhere except when unit-test bypass is explicitly set."""
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("ACS_TEST_BYPASS_AUTH") == "1":
        return False
    return True


def _allow_public_register() -> bool:
    val = os.environ.get("ALLOW_PUBLIC_REGISTER", "true").strip().lower()
    return val not in ("0", "false", "no", "off")


def ensure_jwt_secret(db: Session) -> str:
    """Resolve and persist the JWT signing secret using the caller's active DB session (no nested session)."""
    global _CACHED_SECRET
    env_sec = os.environ.get("JWT_SECRET_KEY", "").strip()
    if env_sec:
        return env_sec
    with _SECRET_LOCK:
        if _CACHED_SECRET:
            return _CACHED_SECRET
        row = db.get(AppSetting, "jwt_secret")
        if row and isinstance(row.value, dict) and row.value.get("secret"):
            _CACHED_SECRET = str(row.value["secret"])
            return _CACHED_SECRET
        sec = secrets.token_hex(32)
        if not row:
            db.add(AppSetting(key="jwt_secret", value={"secret": sec}))
        else:
            row.value = {"secret": sec}
        db.flush()
        _CACHED_SECRET = sec
        return sec


def _get_jwt_secret(db: Session | None = None) -> str:
    env_sec = os.environ.get("JWT_SECRET_KEY", "").strip()
    if env_sec:
        return env_sec
    if _CACHED_SECRET:
        return _CACHED_SECRET
    if db is not None:
        return ensure_jwt_secret(db)
    with session_scope() as s:
        return ensure_jwt_secret(s)


def hash_password(password: str) -> str:
    return _ARGON2.hash(password)


def verify_password_hash(password: str, stored: str) -> bool:
    if not stored:
        return False
    if stored.startswith("$argon2"):
        try:
            return _ARGON2.verify(stored, password)
        except (VerifyMismatchError, InvalidHashError):
            return False
        except Exception:
            return False
    try:
        scheme, iters_s, salt, digest_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), digest_hex)
    except Exception:
        return False


def password_needs_rehash(stored: str) -> bool:
    if not stored or not stored.startswith("$argon2"):
        return True
    try:
        return _ARGON2.check_needs_rehash(stored)
    except Exception:
        return True


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _client_ip(request: Request | None) -> str:
    if not request:
        return ""
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if fwd:
        return fwd[:64]
    return (request.client.host if request.client else "")[:64]


def reset_rate_limiter() -> None:
    with _RATE_LOCK:
        _LOGIN_FAILS.clear()
        _LOCKED_UNTIL.clear()


def _check_rate_limit(key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        until = _LOCKED_UNTIL.get(key, 0.0)
        if until > now:
            remain = max(1, int(until - now) + 1)
            raise HTTPException(429, f"连续登录失败次数过多，请在 {remain} 秒后重试")
        if until:
            _LOCKED_UNTIL.pop(key, None)


def _record_login_failure(key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        hits = [t for t in _LOGIN_FAILS.get(key, []) if now - t <= _WINDOW_SEC]
        hits.append(now)
        if len(hits) >= _MAX_FAILS:
            _LOCKED_UNTIL[key] = now + _LOCKOUT_SEC
            _LOGIN_FAILS.pop(key, None)
        else:
            _LOGIN_FAILS[key] = hits


def _clear_login_failures(key: str) -> None:
    with _RATE_LOCK:
        _LOGIN_FAILS.pop(key, None)
        _LOCKED_UNTIL.pop(key, None)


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


def create_access_token(user: User, secret: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "tv": int(user.token_version or 1),
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(seconds=ACCESS_TTL_SEC),
    }
    return jwt.encode(payload, secret or _get_jwt_secret(), algorithm=_JWT_ALG)


def create_refresh_token(user: User, secret: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "tv": int(user.token_version or 1),
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(seconds=REFRESH_TTL_SEC),
    }
    return jwt.encode(payload, secret or _get_jwt_secret(), algorithm=_JWT_ALG)


def _record_refresh_token(db: Session, user_id: int, raw_token: str, request: Request | None) -> RefreshToken:
    ua = ((request.headers.get("user-agent") if request else "") or "")[:256]
    row = RefreshToken(
        user_id=user_id,
        token_hash=_hash_token(raw_token),
        user_agent=ua,
        ip_addr=_client_ip(request),
        revoked=False,
        expires_at=now_utc() + timedelta(seconds=REFRESH_TTL_SEC),
    )
    db.add(row)
    return row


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


def _is_https(request: Request | None) -> bool:
    if not request:
        return False
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if proto:
        return proto == "https"
    return (request.url.scheme or "").lower() == "https"


def _extract_bearer_or_cookie(request: Request, cookie_name: str) -> str:
    auth_hdr = request.headers.get("authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    cookie_val = (request.cookies.get(cookie_name) or "").strip()
    if cookie_val:
        return cookie_val
    # Allow ?token=<jwt> on GET /media/* and visual download/export routes so Mini Program, App & strict mobile browsers can load assets
    p = request.url.path
    if cookie_name == ACCESS_COOKIE and request.method == "GET" and (
        p.startswith("/media/") or (p.startswith("/api/visuals/") and (p.endswith("/download") or p.endswith("/export-zip")))
    ):
        return (request.query_params.get("token") or "").strip()
    return ""


def get_request_user(request: Request) -> dict | None:
    token = _extract_bearer_or_cookie(request, ACCESS_COOKIE)
    claims = decode_jwt(token, expected_type="access")
    if not claims:
        return None
    try:
        uid = int(claims.get("sub", 0))
        tv = int(claims.get("tv", 1))
    except Exception:
        return None
    with session_scope() as db:
        u = db.get(User, uid)
        if not u or not u.is_active:
            return None
        if tv != int(u.token_version or 1):
            return None
        return _user_dict(u)


def _set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str | None = None,
    remember_me: bool = True,
    secure: bool = False,
) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE,
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=ACCESS_TTL_SEC,
        path="/",
    )
    if refresh_token is not None:
        kwargs: dict = {
            "key": REFRESH_COOKIE,
            "value": refresh_token,
            "httponly": True,
            "samesite": "lax",
            "secure": secure,
            "path": "/",
        }
        if remember_me:
            kwargs["max_age"] = REFRESH_TTL_SEC
        response.set_cookie(**kwargs)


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
    remember_me: bool = True


@router.post("/register")
def register(req: RegisterReq, request: Request, response: Response):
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

        secret = ensure_jwt_secret(db)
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
            token_version=1,
            last_login_at=now_utc(),
        )
        db.add(u)
        db.flush()
        ud = _user_dict(u)
        acc = create_access_token(u, secret=secret)
        ref = create_refresh_token(u, secret=secret)
        _record_refresh_token(db, u.id, ref, request)

    _set_auth_cookies(response, acc, ref, remember_me=req.remember_me, secure=_is_https(request))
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
    remember_me: bool = True


@router.post("/login")
def login(req: LoginReq, request: Request, response: Response):
    acct = (req.account or "").strip()
    pwd = req.password or ""
    if not acct or not pwd:
        raise HTTPException(422, "请输入账号与密码")

    rate_key = f"{_client_ip(request)}:{acct.lower()}"
    _check_rate_limit(rate_key)

    with session_scope() as db:
        u = db.query(User).filter(or_(User.username == acct, User.email == acct.lower())).first()
        if not u or not verify_password_hash(pwd, u.password_hash):
            _record_login_failure(rate_key)
            raise HTTPException(401, "账号或密码错误")
        if not u.is_active:
            raise HTTPException(403, "该账号已被停用")

        _clear_login_failures(rate_key)
        if password_needs_rehash(u.password_hash):
            u.password_hash = hash_password(pwd)
        u.last_login_at = now_utc()
        secret = ensure_jwt_secret(db)
        db.flush()
        ud = _user_dict(u)
        acc = create_access_token(u, secret=secret)
        ref = create_refresh_token(u, secret=secret)
        _record_refresh_token(db, u.id, ref, request)

    _set_auth_cookies(response, acc, ref, remember_me=req.remember_me, secure=_is_https(request))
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
    try:
        uid = int(claims.get("sub", 0))
        tv = int(claims.get("tv", 1))
    except Exception:
        raise HTTPException(401, "登录凭证无效")

    tok_hash = _hash_token(tok)
    with session_scope() as db:
        u = db.get(User, uid)
        if not u or not u.is_active or tv != int(u.token_version or 1):
            raise HTTPException(401, "登录凭证已失效，请重新登录")

        rt_row = db.query(RefreshToken).filter(RefreshToken.token_hash == tok_hash).first()
        if not rt_row or rt_row.user_id != u.id or rt_row.revoked or rt_row.expires_at <= now_utc():
            raise HTTPException(401, "登录凭证已失效，请重新登录")

        rt_row.revoked = True
        rt_row.last_used_at = now_utc()
        secret = ensure_jwt_secret(db)
        ud = _user_dict(u)
        acc = create_access_token(u, secret=secret)
        new_ref = create_refresh_token(u, secret=secret)
        _record_refresh_token(db, u.id, new_ref, request)

    _set_auth_cookies(response, acc, new_ref, secure=_is_https(request))
    return {
        "ok": True,
        "access_token": acc,
        "refresh_token": new_ref,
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
def update_me(request: Request, response: Response, req: UpdateMeReq):
    user = get_request_user(request)
    if not user:
        raise HTTPException(401, "未认证，请先登录")

    new_acc = None
    new_ref = None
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
            u.token_version = int(u.token_version or 1) + 1
            db.query(RefreshToken).filter(
                RefreshToken.user_id == u.id, RefreshToken.revoked == False  # noqa: E712
            ).update({"revoked": True})
            secret = ensure_jwt_secret(db)
            new_acc = create_access_token(u, secret=secret)
            new_ref = create_refresh_token(u, secret=secret)
            _record_refresh_token(db, u.id, new_ref, request)
        db.flush()
        ud = _user_dict(u)

    if new_acc and new_ref:
        _set_auth_cookies(response, new_acc, new_ref, secure=_is_https(request))
        return {**ud, "access_token": new_acc, "refresh_token": new_ref}
    return ud


@router.get("/sessions")
def list_sessions(request: Request):
    user = get_request_user(request)
    if not user:
        raise HTTPException(401, "未认证，请先登录")
    cur_hash = _hash_token(request.cookies.get(REFRESH_COOKIE) or "") if request.cookies.get(REFRESH_COOKIE) else ""
    with session_scope() as db:
        rows = (
            db.query(RefreshToken)
            .filter(
                RefreshToken.user_id == user["id"],
                RefreshToken.revoked == False,  # noqa: E712
                RefreshToken.expires_at > now_utc(),
            )
            .order_by(RefreshToken.created_at.desc())
            .all()
        )
        return [
            {
                "id": r.id,
                "user_agent": r.user_agent,
                "ip_addr": r.ip_addr,
                "created_at": to_bj_iso(r.created_at),
                "last_used_at": to_bj_iso(r.last_used_at),
                "expires_at": to_bj_iso(r.expires_at),
                "is_current": bool(cur_hash and r.token_hash == cur_hash),
            }
            for r in rows
        ]


@router.post("/logout-all")
def logout_all(request: Request, response: Response):
    user = get_request_user(request)
    if not user:
        raise HTTPException(401, "未认证，请先登录")
    with session_scope() as db:
        u = db.get(User, user["id"])
        if u:
            u.token_version = int(u.token_version or 1) + 1
        revoked_count = (
            db.query(RefreshToken)
            .filter(RefreshToken.user_id == user["id"], RefreshToken.revoked == False)  # noqa: E712
            .update({"revoked": True})
        )
    response.delete_cookie(key=ACCESS_COOKIE, path="/")
    response.delete_cookie(key=REFRESH_COOKIE, path="/")
    return {"ok": True, "revoked_count": revoked_count}


@router.post("/logout")
def logout(request: Request, response: Response, req: RefreshReq | None = None):
    tok = ((req.refresh_token if req else "") or "").strip() or (request.cookies.get(REFRESH_COOKIE) or "").strip()
    if tok:
        tok_hash = _hash_token(tok)
        with session_scope() as db:
            rt_row = db.query(RefreshToken).filter(RefreshToken.token_hash == tok_hash).first()
            if rt_row:
                rt_row.revoked = True
    response.delete_cookie(key=ACCESS_COOKIE, path="/")
    response.delete_cookie(key=REFRESH_COOKIE, path="/")
    return {"ok": True}
