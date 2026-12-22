from __future__ import annotations
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.core import auth
from backend.core.config import setup_logging, FRONTEND_DIST, MOBILE_H5_DIST, PROJECTS_DIR, ASSETS_DIR, redact
from backend.database.session import init_db
from backend.workflows import scheduler as sch

setup_logging()
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    sch.start()
    log.info("AI Creator Studio started")
    yield
    sch.stop()
    try:
        from backend.services.publishing import xhs_publisher
        xhs_publisher.close_browser()
    except Exception:
        pass


_DEFAULT_CORS = [
    "http://127.0.0.1:5173", "http://localhost:5173",
    "http://127.0.0.1:5174", "http://localhost:5174",
    "http://127.0.0.1:8000", "http://localhost:8000",
    "http://127.0.0.1:8080", "http://localhost:8080",
]
_RAILWAY_DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
if _RAILWAY_DOMAIN:
    _DEFAULT_CORS.append(f"https://{_RAILWAY_DOMAIN}")
_ENV_CORS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]

app = FastAPI(title="AI Creator Studio", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=_ENV_CORS or _DEFAULT_CORS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

_AUTH_EXEMPT_PATHS = {
    "/api/health",
    "/api/auth/status",
    "/api/auth/register",
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/logout",
}


@app.middleware("http")
async def access_gate_middleware(request: Request, call_next):
    path = request.url.path
    if request.method != "OPTIONS" and auth.auth_enabled() and (path.startswith("/api/") or path.startswith("/media/")):
        if path not in _AUTH_EXEMPT_PATHS:
            user = auth.get_request_user(request)
            if not user:
                return JSONResponse({"detail": "登录已过期或未认证，请重新登录", "auth_required": True}, status_code=401)
            request.state.user = user
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error("Unhandled error on %s: %s", request.url.path, redact(repr(exc)))
    return JSONResponse({"detail": f"服务器内部错误：{type(exc).__name__}（详情见 data/logs/app.log）"}, status_code=500)


@app.exception_handler(RequestValidationError)
async def validation(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "参数校验失败：" + "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors()[:3])}, status_code=422)


from backend.api import intelligence, topics, articles, visuals, publishing, dashboard, calendar_analytics, settings, agent, viral, wechat, video_clipper, support, tools, knowledge, customer_service  # noqa: E402

for r in (auth.router, dashboard.router, intelligence.router, topics.router, articles.router, visuals.router, publishing.router, settings.router, calendar_analytics.cal, calendar_analytics.ana, agent.router, viral.router, wechat.router, video_clipper.router, support.router, tools.router, knowledge.router, customer_service.router):
    app.include_router(r)

app.mount("/media/projects", StaticFiles(directory=PROJECTS_DIR), name="media_projects")
app.mount("/media/assets", StaticFiles(directory=ASSETS_DIR), name="media_assets")

if MOBILE_H5_DIST.exists():
    @app.get("/m")
    @app.get("/m/{sub_path:path}")
    async def mobile_h5_spa(sub_path: str = ""):
        f = MOBILE_H5_DIST / sub_path
        if sub_path and f.is_file():
            return FileResponse(f)
        return FileResponse(
            MOBILE_H5_DIST / "index.html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
        )

if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="fe_assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("media/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(
            FRONTEND_DIST / "index.html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
        )
else:
    @app.get("/")
    async def no_fe():
        return {"message": "前端尚未构建：请在 frontend 目录运行 npm install && npm run build，或使用 start.bat"}
