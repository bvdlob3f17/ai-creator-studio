"""Tests for Real LLM + Multimodal Multi-Bubble Customer Service & 12-Case Benchmark Evaluation."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database.session import init_db, session_scope
from backend.main import app
from backend.models.tables import CsConversation, KnowledgeBase
from backend.services.customer_service.evaluator import run_multimodal_benchmark


def setup_module():
    init_db()


def test_cs_channels_llm_greeting_and_multimodal_dispatch(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    r_llm = client.get("/api/cs/llm-models")
    assert r_llm.status_code == 200
    assert r_llm.json()["llm_available"] is True

    r_ch = client.get("/api/cs/channels")
    assert r_ch.status_code == 200
    platforms = {c["platform"] for c in r_ch.json()["items"]}
    assert {"xiaohongshu", "douyin", "xianyu", "wechat", "webhook"} <= platforms

    # Remove any leftover __CS_MULTIMODAL_EVAL_BENCHMARK__ from earlier manual runs
    with session_scope() as db:
        for old_eval in db.query(KnowledgeBase).filter(KnowledgeBase.name == "__CS_MULTIMODAL_EVAL_BENCHMARK__").all():
            db.delete(old_eval)

    r_seed = client.post("/api/cs/seed-demo-kb")
    assert r_seed.status_code == 200
    demo_kb_id = r_seed.json()["kb_id"]

    conv_ids: list[int] = []
    try:
        # 1. Greeting must invoke real LLM and NEVER falsely handoff
        r_hi = client.post(
            "/api/cs/chat",
            json={"message": "你好", "kb_ids": [demo_kb_id], "use_llm": True},
        )
        assert r_hi.status_code == 200
        d_hi = r_hi.json()
        conv_ids.append(d_hi["conversation_id"])
        assert d_hi["handoff_triggered"] is False
        assert d_hi["intent"] == "greeting"
        assert d_hi["reply_source"] == "llm_chat"
        assert d_hi["llm_model"]

        # 2. Price query -> Real LLM RAG text bubble + standalone Price Poster Image bubble
        r_price = client.post(
            "/api/cs/chat",
            json={
                "message": "产品多少钱？请把套餐价格表图片发我看下",
                "conversation_id": d_hi["conversation_id"],
                "kb_ids": [demo_kb_id],
                "use_llm": True,
            },
        )
        assert r_price.status_code == 200
        d_pr = r_price.json()
        assert d_pr["handoff_triggered"] is False
        assert d_pr["reply_source"] == "llm_rag"
        assert d_pr["llm_model"]
        assert any(c["type"] == "image" for c in d_pr["media_cards"]), f"Expected image card, got {d_pr}"
        assert len(d_pr["messages"]) >= 2

        # 3. Video tutorial query -> Text bubble + standalone MP4 Video bubble
        r_vid = client.post(
            "/api/cs/chat",
            json={
                "message": "有导出剪映草稿的操作教程视频吗？",
                "conversation_id": d_hi["conversation_id"],
                "kb_ids": [demo_kb_id],
                "use_llm": True,
            },
        )
        assert r_vid.status_code == 200
        d_vid = r_vid.json()
        assert any(c["type"] == "video" for c in d_vid["media_cards"]), f"Expected video card, got {d_vid}"

        # 4. Xianyu complaint webhook -> triggers human handoff
        r_wh = client.post(
            "/api/cs/channels/xianyu/webhook",
            json={
                "buyer_id": "xy_qa_99",
                "buyer_nick": "闲鱼买家QA",
                "content": "我要投诉并申请退款纠纷，请转人工客服！",
            },
        )
        assert r_wh.status_code == 200
        d_wh = r_wh.json()
        conv_ids.append(d_wh["conversation_id"])
        assert d_wh["outbound"]["handoff_human"] is True
        assert "人工" in d_wh["outbound"]["text"]
    finally:
        with session_scope() as db:
            for cid in conv_ids:
                c = db.get(CsConversation, cid)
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
