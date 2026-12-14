"""Tests for Omnichannel Multimodal Customer Service & 12-Case Benchmark Evaluation."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import CsConversation
from backend.services.customer_service.evaluator import run_multimodal_benchmark


def setup_module():
    init_db()


def test_cs_channels_webhook_and_handoff(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    r_ch = client.get("/api/cs/channels")
    assert r_ch.status_code == 200
    platforms = {c["platform"] for c in r_ch.json()["items"]}
    assert {"xiaohongshu", "douyin", "xianyu", "wechat", "webhook"} <= platforms

    conv_id = None
    try:
        # Simulate Xianyu inbound webhook triggering human handoff on complaint keyword
        r_wh = client.post(
            "/api/cs/channels/xianyu/webhook",
            json={
                "buyer_id": "xy_qa_99",
                "buyer_nick": "闲鱼买家QA",
                "content": "我要投诉并申请退款纠纷，请转人工客服！",
            },
        )
        assert r_wh.status_code == 200
        d = r_wh.json()
        conv_id = d["conversation_id"]
        assert d["outbound"]["handoff_human"] is True
        assert "人工" in d["outbound"]["text"]
    finally:
        if conv_id:
            with session_scope() as db:
                c = db.get(CsConversation, conv_id)
                if c:
                    db.delete(c)


def test_cs_multimodal_benchmark_metrics():
    report = run_multimodal_benchmark(cleanup_kb=True)
    print(
        f"\n[MULTIMODAL_CS_BENCHMARK] cases={report['total_cases']} "
        f"overall={report['overall_score']} recall@k={report['recall_at_k']} "
        f"mrr={report['mrr']} mm_hit={report['multimodal_hit_rate']} "
        f"kw_acc={report['keyword_accuracy']} refusal={report['refusal_accuracy']} "
        f"p50={report['p50_ms']}ms p95={report['p95_ms']}ms"
    )
    assert report["total_cases"] == 12
    assert report["recall_at_k"] >= 0.85
    assert report["multimodal_hit_rate"] >= 0.80
    assert report["refusal_accuracy"] == 1.0
    assert report["overall_score"] >= 80.0
