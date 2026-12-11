from __future__ import annotations
import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.core.config import mask_secret, redact  # noqa: E402
from backend.services.intelligence import pipeline  # noqa: E402
from backend.services.intelligence.collectors import RawItem  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_dashboard(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True
    d = client.get("/api/dashboard/overview")
    assert d.status_code == 200
    j = d.json()
    assert "kpis" in j and len(j["stages"]) == 7


def test_secret_masking_and_redaction():
    assert mask_secret("sk-1234567890abcdef") == "sk-****def"
    assert "sk-secretkey12345678" not in redact("Authorization: Bearer sk-secretkey12345678")


def test_intelligence_dedupe():
    a = RawItem("OpenAI Releases GPT-5 Reasoning Model", "https://openai.com/news/gpt5?utm_source=x", "s1", "OpenAI", "rss", True)
    b = RawItem("OpenAI Releases GPT-5 Reasoning Model!", "https://techcrunch.com/gpt5", "s2", "TechCrunch", "rss", False)
    merged = pipeline._dedupe_batch([a, b])
    assert len(merged) == 1
    assert len(merged[0][1]) == 1


def test_topic_article_visual_publish_analytics_e2e(client):
    # 1. Create manual topic + verify 6-dim or manual fields
    t = client.post("/api/topics", json={"title": "AI Agent MCP 工作流实战拆解", "angle": "tech_deep_dive", "note": "测试选题"}).json()
    tid = t["id"]

    # 2. Generate / create article + version snapshot + restore
    a = client.post("/api/articles", json={"title": "AI Agent 实战指南", "topic_id": tid, "style": "tech_deep_dive"}).json()
    aid = a["id"]
    client.patch(f"/api/articles/{aid}", json={"title": "AI Agent 实战指南 v1", "body": "第一版正文内容，包含核心步骤与注意事项。", "hashtags": ["AI", "Agent"], "save_version": True, "note": "v1"})
    client.patch(f"/api/articles/{aid}", json={"title": "AI Agent 实战指南 v2", "body": "第二版修改后的正文内容。", "save_version": True, "note": "v2"})
    vers = client.get(f"/api/articles/{aid}/versions").json()
    assert len(vers) >= 2
    v1_id = [v["id"] for v in vers if v["note"] == "v1"][0]
    restored = client.post(f"/api/articles/{aid}/restore/{v1_id}").json()
    assert restored["title"] == "AI Agent 实战指南 v1"

    # 3. Render 6 1080x1440 PNG slides (procedural bg, no external billing needed)
    g = client.post(f"/api/visuals/articles/{aid}/generate-set", json={"template": "knowledge_card", "n": 6, "use_ai_bg": False, "background": False})
    assert g.status_code == 200
    slides = client.get(f"/api/visuals/articles/{aid}").json()
    assert len(slides) == 6
    for s in slides:
        assert s["status"] == "done"
        assert (s["width"], s["height"]) == (1080, 1440)
        # verify PNG file on disk via /media URL mapping
        rel = s["url"].split("?")[0].replace("/media/", "")
        p = ROOT / "data" / rel
        assert p.exists() and p.stat().st_size > 10_000
        with Image.open(p) as im:
            assert im.size == (1080, 1440)

    # 4. Publish readiness + confirmation guard
    rd = client.get(f"/api/publishing/readiness/{aid}").json()
    assert rd["ok"] is True
    task = client.post("/api/publishing/tasks", json={"article_id": aid}).json()
    prep = client.post(f"/api/publishing/tasks/{task['id']}/prepare", json={"dry_run": True}).json()
    assert prep["status"] == "awaiting_confirmation"
    # Must reject without confirmed=True
    bad = client.post(f"/api/publishing/tasks/{task['id']}/confirm-publish", json={"confirmed": False, "dry_run": True})
    assert bad.status_code == 400
    ok = client.post(f"/api/publishing/tasks/{task['id']}/confirm-publish", json={"confirmed": True, "dry_run": True})
    assert ok.status_code == 200 and ok.json()["result"] == "dry_run"

    # 5. Cleanup test article & topic (require confirm=true)
    assert client.delete(f"/api/articles/{aid}").status_code == 400
    assert client.delete(f"/api/articles/{aid}?confirm=true").status_code == 200
    assert client.delete(f"/api/topics/{tid}?confirm=true").status_code == 200


def test_analytics_honest_empty_or_real(client):
    r = client.get("/api/analytics/overview?days=30")
    assert r.status_code == 200
    j = r.json()
    assert "sources" in j and "unavailable" in j
    if not j["has_data"]:
        assert j["totals"] is None
