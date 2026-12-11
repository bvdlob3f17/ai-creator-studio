"""Windows launcher for AI Creator Studio (handles Chinese paths cleanly)."""
from __future__ import annotations
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
PID_FILE = ROOT / "data" / "logs" / "server.pid"
UVICORN_LOG = ROOT / "data" / "logs" / "uvicorn.log"
URL = "http://127.0.0.1:8000"


def is_healthy() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start(no_browser: bool = False) -> int:
    if is_healthy():
        print(f"[AI Creator Studio] Already running at {URL}")
        if not no_browser:
            webbrowser.open(URL)
        return 0

    dist_index = ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.exists():
        fe = ROOT / "frontend"
        if not (fe / "node_modules").exists():
            print("[AI Creator Studio] Installing frontend dependencies...")
            subprocess.run(["npm.cmd", "install", "--no-audit", "--no-fund"], cwd=str(fe), check=True)
        print("[AI Creator Studio] Building frontend...")
        subprocess.run(["npm.cmd", "run", "build"], cwd=str(fe), check=True)

    UVICORN_LOG.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(UVICORN_LOG, "ab")
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    proc = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT),
        stdout=log_f,
        stderr=log_f,
        creationflags=flags,
        close_fds=True,
    )
    PID_FILE.write_text(str(proc.pid), encoding="ascii")
    print(f"[AI Creator Studio] Starting server (PID {proc.pid})...")

    for _ in range(40):
        if is_healthy():
            print(f"[AI Creator Studio] Ready at {URL}")
            if not no_browser:
                webbrowser.open(URL)
            return 0
        time.sleep(0.5)

    print(f"[AI Creator Studio] Startup timed out. Check {UVICORN_LOG}")
    return 1


def stop() -> int:
    if PID_FILE.exists():
        pid = PID_FILE.read_text(encoding="ascii").strip()
        if pid.isdigit():
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        PID_FILE.unlink(missing_ok=True)

    # Ensure no orphaned listener remains on port 8000
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | "
         "ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("[AI Creator Studio] Stopped.")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    if cmd == "start":
        sys.exit(start("--no-browser" in sys.argv[2:]))
    if cmd == "stop":
        sys.exit(stop())
    print("Usage: launcher.py [start|stop] [--no-browser]")
    sys.exit(2)
