from __future__ import annotations
import sys
import time
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.core.config import now_utc  # noqa: E402
from backend.database.session import session_scope  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models.tables import IntelligenceItem, Topic  # noqa: E402


def test_intelligence_detail_and_to_topic_are_non_blocking():
    item_id = None
    try:
        with session_scope() as db:
            row = IntelligenceItem(
                fingerprint="test_speed_non_blocking_fp_001",
                title="Test Fast Intelligence Detail Loading",
                summary="Summary for instant detail display before LLM finishes.",
                content="Detailed technical content explaining why instant detail loading improves UX.",
                url="https://example.com/fast-intel-001",
                canonical_url="https://example.com/fast-intel-001",
                source_key="hackernews",
                source_name="Hacker News",
                source_type="hackernews",
                category="AI编程",
                published_at=now_utc(),
                collected_at=now_utc(),
            )
            db.add(row)
            db.flush()
            item_id = row.id

        def slow_chat_json(*args, **kwargs):
            time.sleep(1.5)
            return {
                "background": "背景已完成",
                "core_facts": ["事实1", "事实2"],
                "key_data": ["100ms"],
                "tech_interpretation": "异步后台解读完成",
                "industry_impact": "提升交互体验",
                "dev_value": "立即可用",
                "xhs_angle": "分享优化思路",
            }

        with TestClient(app) as client:
            with patch("backend.providers.llm_provider.llm_available", return_value=True), \
                 patch("backend.providers.llm_provider.chat_json", side_effect=slow_chat_json):
                t0 = time.monotonic()
                resp = client.get(f"/api/intelligence/{item_id}")
                elapsed = time.monotonic() - t0
                assert resp.status_code == 200
                assert elapsed < 0.8, f"GET /api/intelligence/{item_id} blocked for {elapsed:.2f}s"
                data = resp.json()
                assert data["analyzing"] is True
                assert data["analysis"]["background"]
                assert data["analysis"]["core_facts"]

                # Wait for background thread to finish upgrading analysis to LLM mode
                time.sleep(2.0)
                resp2 = client.get(f"/api/intelligence/{item_id}?auto_analyze=false")
                assert resp2.status_code == 200
                data2 = resp2.json()
                assert data2["analyzing"] is False
                assert data2["analysis"]["mode"] == "llm"
                assert data2["analysis"]["tech_interpretation"] == "异步后台解读完成"

                # POST /to-topic must also return immediately without blocking on LLM
                t1 = time.monotonic()
                resp_topic = client.post(f"/api/intelligence/{item_id}/to-topic")
                elapsed_topic = time.monotonic() - t1
                assert resp_topic.status_code == 200
                assert elapsed_topic < 0.8, f"POST /to-topic blocked for {elapsed_topic:.2f}s"
    finally:
        if item_id is not None:
            with session_scope() as db:
                t = db.query(Topic).filter_by(intelligence_id=item_id).first()
                if t:
                    db.delete(t)
                r = db.get(IntelligenceItem, item_id)
                if r:
                    db.delete(r)
