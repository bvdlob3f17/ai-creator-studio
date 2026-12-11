import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as c:
    for url in ["/api/health", "/api/dashboard/overview", "/api/intelligence?range=24h&limit=3", "/api/topics", "/api/topics/best", "/api/workflows", "/api/settings/models",
                "/api/publishing/account", "/api/analytics/overview", "/api/calendar?month=2026-12", "/api/visuals/templates", "/api/search?q=agent"]:
        r = c.get(url)
        print(r.status_code, url, (r.text[:100] if r.status_code != 200 else ""))
