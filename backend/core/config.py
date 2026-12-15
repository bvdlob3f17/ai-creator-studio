"""Central configuration. Secrets only come from env / .env — never logged."""
from __future__ import annotations
import logging
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime, timezone

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "database" / "ai_creator_studio.db"
PROJECTS_DIR = DATA_DIR / "projects"
ASSETS_DIR = DATA_DIR / "assets"
LOGS_DIR = DATA_DIR / "logs"
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile" / "xiaohongshu"
FRONTEND_DIST = ROOT / "frontend" / "dist"
MOBILE_H5_DIST = ROOT / "mobile" / "dist" / "build" / "h5"
for _d in (DB_PATH.parent, PROJECTS_DIR, ASSETS_DIR, LOGS_DIR, BROWSER_PROFILE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BJ = ZoneInfo("Asia/Shanghai")


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def now_bj() -> datetime:
    return datetime.now(BJ)


def to_bj_iso(dt: datetime | None) -> str | None:
    """DB stores naive UTC; expose as ISO with explicit UTC offset."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(BJ).isoformat(timespec="seconds")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "****"
    return value[:3] + "****" + value[-3:]


_SECRET_PATTERNS = [
    re.compile(r"(sk-[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(ghp_[A-Za-z0-9]{8,})"),
    re.compile(r"(github_pat_[A-Za-z0-9_]{8,})"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-_\.]{8,}"),
    re.compile(r"(?i)(api[_-]?key[\"'=:\s]+)[A-Za-z0-9\-_\.]{8,}"),
    re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{8,}\b"),  # zhipu style id.secret
]


def redact(text: str) -> str:
    """Scrub anything that looks like a key from log/error text."""
    out = str(text)
    for p in _SECRET_PATTERNS:
        out = p.sub(lambda m: (m.group(1) if m.lastindex and not m.group(1).startswith(("sk-", "ghp_", "github_pat_")) else "") + "***REDACTED***", out)
    for k, v in os.environ.items():
        if v and len(v) > 10 and re.search(r"KEY|TOKEN|SECRET|PASSWORD", k, re.I):
            out = out.replace(v, "***REDACTED***")
    return out


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


def setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        fh = logging.FileHandler(LOGS_DIR / "app.log", encoding="utf-8")
        fh.setFormatter(fmt)
        fh.addFilter(RedactFilter())
        root.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        sh.addFilter(RedactFilter())
        root.addHandler(sh)
