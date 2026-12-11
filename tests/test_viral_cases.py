from __future__ import annotations
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.services.viral.service import parse_cn_count  # noqa: E402


def test_parse_cn_count():
    assert parse_cn_count("1.2万") == 12000
    assert parse_cn_count("3.5k") == 3500
    assert parse_cn_count("980+") == 980
    assert parse_cn_count(456) == 456


def test_viral_cases_breakdown_synthesis_and_visual():
    with TestClient(app) as c:
        # 1. Batch import 2 viral cases
        blob = (
            "用Cursor 3天做出证件照小程序，接入流量主月入3000\n"
            "赞 1.2万 藏 8500 评 420\n"
            "针对考公和求职人群痛点，用Cursor写微信小程序前端，接入开源人像抠图API，靠激励视频广告变现。\n"
            "---\n"
            "AI做iOS极简记账App上架3个月订阅收入2万\n"
            "赞 8900 藏 1.1万 评 310\n"
            "用Claude辅助写SwiftUI，主打语音一句话记账，免费版限制次数，Pro年费68元订阅。\n"
        )
        b = c.post("/api/viral/cases/batch", json={"raw_blob": blob, "keyword": "AI 开发 app 赚钱", "sort_by": "most_liked"})
        assert b.status_code == 200
        ids = b.json()["ids"]
        assert len(ids) == 2

        # 2. Verify structured commercial breakdown fields
        cases = c.get("/api/viral/cases").json()
        ours = [x for x in cases if x["id"] in ids]
        assert len(ours) == 2
        for x in ours:
            assert x["analyzed"] is True
            for k in ("direction", "what_they_did", "monetization", "revenue_claim", "credibility_tag", "entry_barrier"):
                assert x["analysis"].get(k)

        # 3. Synthesize into an Article entering AI 创作中心
        syn = c.post("/api/viral/synthesize", json={"case_ids": ids, "angle": "balanced_roundup"})
        assert syn.status_code == 200
        aid = syn.json()["article_id"]
        art = c.get(f"/api/articles/{aid}").json()
        assert art["visual_template"] == "case_breakdown"
        assert len(art["references"]) == 2

        # 4. Render 6 x 1080x1440 PNGs with new case_breakdown template
        g = c.post(f"/api/visuals/articles/{aid}/generate-set", json={"template": "case_breakdown", "n": 6, "use_ai_bg": False, "background": False})
        assert g.status_code == 200
        slides = c.get(f"/api/visuals/articles/{aid}").json()
        assert len(slides) == 6
        for s in slides:
            assert s["status"] == "done" and (s["width"], s["height"]) == (1080, 1440)
            p = ROOT / "data" / s["url"].split("?")[0].replace("/media/", "")
            with Image.open(p) as im:
                assert im.size == (1080, 1440)

        # 5. Cleanup with confirmation guard
        assert c.delete(f"/api/viral/cases/{ids[0]}").status_code == 400
        for cid in ids:
            assert c.delete(f"/api/viral/cases/{cid}?confirm=true").status_code == 200
        assert c.delete(f"/api/articles/{aid}?confirm=true").status_code == 200
