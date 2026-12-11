from __future__ import annotations
import sys
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.database.session import session_scope  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models.tables import Article, ContentTemplate  # noqa: E402


def test_templates_library_optimize_preview_and_creation():
    created_article_ids: list[int] = []
    created_template_ids: list[int] = []
    try:
        with TestClient(app) as client:
            # 1. List templates and verify rich hydrated configs
            r = client.get("/api/settings/templates")
            assert r.status_code == 200
            tpls = r.json()
            assert len(tpls) >= 15

            news_flash = next(t for t in tpls if t["kind"] == "writing" and t["key"] == "news_flash")
            memo_note = next(t for t in tpls if t["kind"] == "visual" and t["key"] == "memo_note")

            assert news_flash["is_builtin"] is True
            assert len(news_flash["config"]["title_formulas"]) >= 3
            assert len(news_flash["config"]["structure_steps"]) >= 3
            assert news_flash["config"]["skeleton_body"]
            assert news_flash["config"]["prompt_rules"]
            assert news_flash["config"]["example_body"]

            assert memo_note["is_builtin"] is True
            assert memo_note["config"]["palette"]["bg"] == "#FAF8F4"
            assert len(memo_note["config"]["slide_roles"]) >= 5
            assert "no neon glow" in memo_note["config"]["image_prompt_template"]

            # 2. Create custom template, patch, optimize (offline deterministic), and delete
            cr = client.post(
                "/api/settings/templates",
                json={
                    "kind": "writing",
                    "name": "测试自定义复盘模板",
                    "description": "记录工具实测与踩坑",
                    "config": {
                        "skeleton_body": "🔥 熬夜拆完{工具}底层逻辑\n📌 痛点分析：流程闭环很重要！👇",
                        "prompt_rules": "使用SOP总结",
                    },
                },
            )
            assert cr.status_code == 200
            custom = cr.json()
            created_template_ids.append(custom["id"])
            assert custom["is_builtin"] is False

            pr = client.patch(
                f"/api/settings/templates/{custom['id']}",
                json={"description": "已更新描述", "config": {"default_hashtags": ["AI实测", "工具笔记"]}},
            )
            assert pr.status_code == 200
            assert pr.json()["description"] == "已更新描述"
            assert pr.json()["config"]["customized"] is True

            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                op = client.post(f"/api/settings/templates/{custom['id']}/optimize", json={"goal": "口吻自然"})
            assert op.status_code == 200
            opt_data = op.json()
            assert opt_data["changes"]
            opt_skel = opt_data["template"]["config"]["skeleton_body"]
            assert "🔥" not in opt_skel and "📌" not in opt_skel and "底层逻辑" not in opt_skel

            # Built-in template cannot be deleted
            del_builtin = client.delete(f"/api/settings/templates/{news_flash['id']}")
            assert del_builtin.status_code == 400

            del_custom = client.delete(f"/api/settings/templates/{custom['id']}")
            assert del_custom.status_code == 200
            created_template_ids.remove(custom["id"])

            # 3. Use writing template ("新闻快讯") to create an article
            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                use_w = client.post(
                    f"/api/settings/templates/{news_flash['id']}/use",
                    json={"topic_input": "某开源代码工具发布新版本", "use_ai": False},
                )
            assert use_w.status_code == 200
            uw = use_w.json()
            aid = uw["article_id"]
            created_article_ids.append(aid)
            assert uw["redirect"] == f"/editor?article={aid}"

            with session_scope() as db:
                art = db.get(Article, aid)
                assert art is not None
                assert art.style == "news_flash"
                assert "某开源代码工具发布新版本" in art.body
                assert len(art.hashtags or []) >= 3

            # 4. Use visual template ("备忘录手记风") on the created article
            use_v = client.post(
                f"/api/settings/templates/{memo_note['id']}/use",
                json={"article_id": aid},
            )
            assert use_v.status_code == 200
            uv = use_v.json()
            assert uv["redirect"] == f"/visual-studio?article={aid}"
            with session_scope() as db:
                art = db.get(Article, aid)
                assert art.visual_template == "memo_note"

            # 5. Live HTML preview endpoint renders cleanly without AI watermarks
            pv = client.get(f"/api/settings/templates/{memo_note['id']}/preview-html?slide=cover")
            assert pv.status_code == 200
            assert "AI Creator" not in pv.text
            assert "@AI创作者" not in pv.text
            assert "<!doctype html>" in pv.text.lower()
    finally:
        with session_scope() as db:
            for aid in created_article_ids:
                a = db.get(Article, aid)
                if a:
                    db.delete(a)
            for tid in created_template_ids:
                t = db.get(ContentTemplate, tid)
                if t:
                    db.delete(t)
