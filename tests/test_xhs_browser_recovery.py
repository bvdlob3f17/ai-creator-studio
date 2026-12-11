from __future__ import annotations
import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.services.publishing.xhs_publisher import BrowserWorker, _is_closed_error  # noqa: E402


class _FakePage:
    def __init__(self, closed: bool = False):
        self._closed = closed
    def is_closed(self):
        return self._closed
    def bring_to_front(self):
        pass


class _FakeCtx:
    def __init__(self, pages):
        self.pages = pages
        self.closed = False
    def close(self):
        self.closed = True
    def on(self, *_):
        pass
    def new_page(self):
        p = _FakePage(False)
        self.pages.append(p)
        return p


def test_browser_worker_detects_empty_pages_and_recovers():
    w = BrowserWorker()
    stale = _FakeCtx(pages=[])  # simulates user closing the browser window -> ctx.pages == []
    w.ctx = stale
    assert w._alive() is False

    fresh = _FakeCtx(pages=[_FakePage(False)])
    calls = {"launch": 0}
    w.pw = type("PW", (), {
        "chromium": type("C", (), {
            "launch_persistent_context": staticmethod(lambda *a, **kw: (calls.__setitem__("launch", calls["launch"] + 1), fresh)[1])
        })()
    })()

    pg = w.page()
    assert stale.closed is True
    assert calls["launch"] == 1
    assert pg is fresh.pages[0]


def test_run_with_retry_recovers_on_closed_target_error():
    w = BrowserWorker()
    w.ctx = _FakeCtx(pages=[_FakePage(False)])
    attempts = {"n": 0}

    def flaky(worker):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("BrowserContext.new_page: Target page, context or browser has been closed")
        return "recovered"

    assert _is_closed_error(RuntimeError("Target page, context or browser has been closed"))
    res = w.run_with_retry(flaky, timeout=10)
    assert res == "recovered"
    assert attempts["n"] == 2
    assert w.ctx is None


def test_reset_browser_endpoint():
    with TestClient(app) as c:
        r = c.post("/api/publishing/account/reset-browser")
        assert r.status_code == 200
        assert r.json()["ok"] is True
