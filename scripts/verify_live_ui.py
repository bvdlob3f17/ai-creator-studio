"""Start uvicorn briefly, probe endpoints, capture UI screenshots, and stop."""
import subprocess, sys, time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "logs"
OUT.mkdir(parents=True, exist_ok=True)

proc = subprocess.Popen(
    [str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe"), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
    cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
)
try:
    for _ in range(30):
        try:
            r = httpx.get("http://127.0.0.1:8000/api/health", timeout=2)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.5)
    for ep in ("/", "/api/health", "/api/dashboard/overview", "/api/intelligence?range=24h&limit=5", "/api/topics"):
        r = httpx.get(f"http://127.0.0.1:8000{ep}", timeout=10)
        print(f"HTTP {r.status_code} {ep}")
        assert r.status_code == 200

    errors = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.goto("http://127.0.0.1:8000/", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=str(OUT / "ui_dashboard.png"))
        pg.goto("http://127.0.0.1:8000/visual-studio", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=str(OUT / "ui_visual_studio.png"))
        pg.goto("http://127.0.0.1:8000/agent", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=str(OUT / "ui_agent.png"))
        pg.goto("http://127.0.0.1:8000/viral-cases", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=str(OUT / "ui_viral_cases.png"))
        br.close()
    print("UI Console/Page errors:", errors)
    assert not errors, f"UI errors: {errors}"
    print("LIVE UI & API PROBE PASSED!")
finally:
    proc.terminate()
    proc.wait(timeout=10)
