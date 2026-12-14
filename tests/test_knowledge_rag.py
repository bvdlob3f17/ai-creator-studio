"""Tests for Multimodal RAG Knowledge Base ETL (Text + OCR Image + Dedup + Search + SFT Export)."""
from __future__ import annotations
import io

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.database.session import init_db
from backend.main import app


def setup_module():
    init_db()


def test_knowledge_multimodal_etl_search_and_finetune(monkeypatch):
    monkeypatch.setenv("ACS_TEST_BYPASS_AUTH", "1")
    client = TestClient(app)

    kb_id = None
    try:
        r_kb = client.post("/api/knowledge/bases", json={"name": "QA_RAG_KB", "chunk_size": 260, "chunk_overlap": 40})
        assert r_kb.status_code == 200
        kb_id = r_kb.json()["id"]

        # 1. Text ingestion + deduplication check
        txt = "AI Creator Studio 支持小红书图文排版、微信公众号内联样式导出，以及 FFmpeg 本地视频切片与剪映草稿生成。\n\n售后支持 7 天无理由退换。"
        r1 = client.post(f"/api/knowledge/bases/{kb_id}/ingest/text", json={"title": "产品功能说明", "text": txt})
        assert r1.status_code == 200
        assert r1.json()["status"] == "indexed"
        assert r1.json()["chunks_added"] >= 1

        r_dup = client.post(f"/api/knowledge/bases/{kb_id}/ingest/text", json={"title": "重复文档", "text": txt})
        assert r_dup.status_code == 200
        assert r_dup.json()["status"] == "dedup_skipped"

        # 2. Image file upload (PNG) -> OCR + Vectorization
        im = Image.new("RGB", (640, 240), (255, 255, 255))
        draw = ImageDraw.Draw(im)
        draw.text((30, 60), "VIP Plan: 399 RMB / Year", fill=(10, 10, 10))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        buf.seek(0)
        r_img = client.post(
            f"/api/knowledge/bases/{kb_id}/ingest/file",
            files={"file": ("vip_poster.png", buf.getvalue(), "image/png")},
        )
        assert r_img.status_code == 200
        assert r_img.json()["modality"] == "image"

        # 3. Hybrid Vector + BM25 RRF Search
        r_s = client.post("/api/knowledge/search", json={"query": "剪映草稿怎么生成？", "kb_ids": [kb_id], "top_k": 3})
        assert r_s.status_code == 200
        hits = r_s.json()["items"]
        assert hits and hits[0]["score"] > 0.2
        assert "剪映草稿" in hits[0]["content"]

        # 4. SFT Fine-Tuning Export (Alpaca / ShareGPT / Multimodal LLaVA)
        for fmt in ("alpaca", "sharegpt", "multimodal_llava"):
            r_ft = client.post(f"/api/knowledge/bases/{kb_id}/export-finetune", json={"format": fmt, "download": False})
            assert r_ft.status_code == 200
            assert r_ft.json()["count"] >= 2
            assert r_ft.json()["jsonl"].strip()
    finally:
        if kb_id:
            client.delete(f"/api/knowledge/bases/{kb_id}?confirm=true")
