from __future__ import annotations
import sys
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.database.seed import seed_defaults  # noqa: E402
from backend.database.session import session_scope  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models.tables import AppSetting, Article, ImageAsset, ViralCase  # noqa: E402
from backend.services.image_generation import renderer, templates  # noqa: E402
from backend.services.publishing import xhs_publisher as xp  # noqa: E402
from backend.services.viral import service as vs  # noqa: E402
from backend.services.writing import writer  # noqa: E402


def test_clean_material_strips_extraction_noise():
    raw = "今天也是猛猛搞钱的一天！\n#AI副业 #搞钱 #信息差\n半小时用AI交稿30篇图文，客户直接打款915元。核心是先拆客户需求再建SOP模板。"
    media = (
        "【视频时长】07:44（共提取 18 个关键画面帧，286 段语音，ASR=faster_whisper，画面=rapidocr）\n\n"
        "【画面帧 ↔ 语音逐段对照】\n"
        "[00:00 - 00:05]\n"
        "  画面文字：import { Component } from '@angular/core'; / 右划查看全文\n"
        "  口播内容：第一步先找高频刚需痛点，第二步用Cursor和提示词把流程封装成标准模板，第三步晒出前后对比案例引流成交。\n"
    )
    res = vs._clean_case_material(raw, media)
    joined = "\n".join(res["key_points"])
    assert "【视频时长】" not in joined
    assert "[00:00" not in joined
    assert "@angular/core" not in joined
    assert "#AI副业" not in res["clean_raw"]
    assert len(res["key_points"]) >= 2
    assert any("模板" in p or "痛点" in p or "915" in p for p in res["key_points"])


def test_viral_synthesis_distiller_and_carousel_render():
    created_case_ids: list[int] = []
    created_art_ids: list[int] = []
    try:
        with TestClient(app) as client:
            c1 = client.post(
                "/api/viral/cases",
                json={
                    "title": "他靠本土化AI卡路里App月入8万刀",
                    "raw_content": "拆解一个独立开发者把海外AI卡路里App做本地差异化，用低成本短视频推广做到月营收8万刀。第一步选已验证刚需，第二步做本地食物库差异化，第三步靠真实对比视频引流。",
                    "likes": "3.9万",
                    "collects": "1.2万",
                    "comments": "150",
                    "auto_analyze": False,
                },
            ).json()
            c2 = client.post(
                "/api/viral/cases",
                json={
                    "title": "普通人AI接单半小时到账915元全流程",
                    "raw_content": "客户需要30篇小红书图文，全程用AI半小时交付。核心秘诀是把品牌调性和爆款结构固化成提示词SOP，解决小商家内容产能缺口，靠标准化交付赚效率差。",
                    "likes": "3.2万",
                    "collects": "5.7万",
                    "comments": "630",
                    "auto_analyze": False,
                },
            ).json()
            c3 = client.post(
                "/api/viral/cases",
                json={
                    "title": "一个PPT Skill竟然卖了40万",
                    "raw_content": "博主把做PPT的行业经验整理成AI可执行指令Skill，每份19.9元卖出2万多份。关键不在技术多难，而在把个人经验封装成可复用数字模板持续复售。",
                    "likes": "3.9万",
                    "collects": "7770",
                    "comments": "1739",
                    "auto_analyze": False,
                },
            ).json()
            created_case_ids.extend([c1["id"], c2["id"], c3["id"]])

            # Force deterministic distilled mode (no network LLM dependency)
            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                syn = vs.synthesize_cases(created_case_ids, angle="essence_playbook", custom_focus="突出普通人可执行步骤")
            aid = syn["article_id"]
            created_art_ids.append(aid)

            assert syn["case_count"] == 3
            assert syn["diagnostics"]["total_likes"] == 110000
            assert syn["diagnostics"]["avg_collect_pct"] > 50

            with session_scope() as db:
                art = db.get(Article, aid)
                assert art is not None
                assert art.visual_template == "memo_note"
                assert len(art.title) <= 20
                assert len(art.body) <= 1000
                assert "【视频时长】" not in art.body
                for bad_slop in ("底层逻辑", "SOP", "流量密码", "熬夜拆完", "📌", "🛠️", "🔥", "👇"):
                    assert bad_slop not in art.body, f"unexpected AI slop token {bad_slop} in body"
                assert (art.quality or {}).get("ai_taste", {}).get("score", 100) < 25
                sec = art.sections or {}
                for k in ("hook", "viral_common", "core", "tech", "practice", "cta"):
                    assert sec.get(k), f"missing section {k}"
                assert isinstance(sec.get("_slide_plan"), list) and len(sec["_slide_plan"]) == 6

            # Next-step image generation with viral 6-slide structure
            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                outline = renderer.build_outline(aid, n=6)
            assert [s["role"] for s in outline] == ["cover", "viral_logic", "case_matrix", "key_args", "playbook", "cta"]
            assert outline[0].get("swipe_hint")
            assert outline[4].get("callout")

            # Verify rich HTML components without AI watermark or neon blurred blobs
            for tpl_key in ("memo_note", "editorial_paper"):
                cover_html = templates.slide_html(tpl_key, outline[0], "cover", 0, 6, {})
                playbook_html = templates.slide_html(tpl_key, outline[4], "playbook", 4, 6, {})
                assert "swipe-pill" in cover_html
                assert "AI Creator" not in cover_html
                assert "feGaussianBlur" not in cover_html
                assert "STEP 1" in playbook_html
                assert "callout" in playbook_html
                assert "pt-head" in playbook_html

            # Full PNG render (procedural bg, exact 1080x1440)
            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                gen = renderer.generate_set(aid, template="memo_note", n=6, use_ai_bg=False)
            assert gen["ok"] == 6 and gen["failed"] == 0
            with session_scope() as db:
                imgs = db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position).all()
                assert len(imgs) == 6
                for im in imgs:
                    assert im.status == "done"
                    assert (im.width, im.height) == (1080, 1440)
                    assert Path(im.file_path).exists()

            # Verify Safe Manual Publishing Pack export
            pack = xp.export_publish_pack(aid)
            pack_dir = Path(pack["pack_dir"])
            assert pack["image_count"] == 6
            assert (pack_dir / "01.png").exists()
            assert (pack_dir / "06.png").exists()
            txt_file = Path(pack["text_file"])
            assert txt_file.exists()
            txt_content = txt_file.read_text(encoding="utf-8")
            assert pack["title"] in txt_content and pack["body"] in txt_content
    finally:
        with session_scope() as db:
            for aid in created_art_ids:
                a = db.get(Article, aid)
                if a:
                    db.delete(a)
            for cid in created_case_ids:
                vc = db.get(ViralCase, cid)
                if vc:
                    db.delete(vc)


def test_ai_taste_detector_and_deterministic_humanizer():
    slop_title = "熬夜拆完！一文看懂AI副业底层逻辑"
    slop_body = (
        "🔥 为什么能跑通闭环？\n"
        "📌 痛点分析：很多人不懂赛道抓手和赋能杠杆。\n"
        "🛠️ 实操SOP：建议先收藏防走丢，按步骤做就行！👇"
    )
    bad = writer.detect_ai_taste(slop_title, slop_body)
    assert bad["score"] >= 55
    assert bad["level"] == "high"
    assert len(bad["cliche_hits"]) >= 5

    aid = None
    try:
        with session_scope() as db:
            art = Article(title="AI副业复盘笔记", body=slop_body, hashtags=["AI副业"], sections={}, title_candidates=[])
            db.add(art)
            db.flush()
            aid = art.id

        with patch("backend.providers.llm_provider.llm_available", return_value=False):
            out = writer.assist(aid, "de_ai_rewrite")
        rewritten = out["body"]
        assert "📌" not in rewritten and "🔥" not in rewritten and "🛠️" not in rewritten
        assert "底层逻辑" not in rewritten and "SOP" not in rewritten and "防走丢" not in rewritten
        good = writer.detect_ai_taste("AI副业复盘笔记", rewritten)
        assert good["score"] < bad["score"]
        assert good["score"] < 25
    finally:
        if aid is not None:
            with session_scope() as db:
                a = db.get(Article, aid)
                if a:
                    db.delete(a)


def test_image_prompt_photo_card_and_watermark_purge(tmp_path: Path):
    from PIL import Image

    # 1. Verify legacy default AI watermarks are purged by slide_html and seed_defaults
    legacy_persona = {
        "logo_text": "AI Creator",
        "watermark": "@AI创作者",
        "copyright": "原创内容，转载请注明出处",
    }
    clean_html = templates.slide_html("memo_note", {"title": "infisical 项目速递", "subtitle": "真实笔记"}, "cover", 0, 6, legacy_persona)
    assert "AI Creator" not in clean_html
    assert "@AI创作者" not in clean_html
    assert "原创内容，转载请注明出处" not in clean_html
    assert '<div class="foot">' not in clean_html
    assert "pg-corner" in clean_html
    assert "text-wrap:balance" in clean_html

    # 2. Verify seed_defaults clears untouched legacy AI watermarks in AppSetting("persona")
    with session_scope() as db:
        row = db.get(AppSetting, "persona")
        orig = dict(row.value) if row and isinstance(row.value, dict) else {}
        if row:
            row.value = {**orig, **legacy_persona}
            db.flush()
            seed_defaults(db)
            db.flush()
            assert row.value.get("logo_text") == ""
            assert row.value.get("watermark") == ""
            assert row.value.get("copyright") == ""
            row.value = orig

    # 3. Verify natural-photography image prompt (zero tech/neon/abstract slop)
    with patch("backend.providers.llm_provider.llm_available", return_value=False):
        p_code = renderer.build_image_prompt("用Cursor开发微信小程序", "分享编程和接单过程", "AI编程", "memo_note", render_mode="photo_card")
        p_full = renderer.build_image_prompt("AI副业接单", "自由职业日常", "AI商业", "editorial_paper", render_mode="full_bg")
    for p in (p_code, p_full):
        assert "35mm" in p or "daylight" in p
        assert "no text" in p and "no neon glow" in p
        assert "Abstract premium tech illustration" not in p
        assert "geometric shapes" not in p

    # 4. Verify photo_card split cover renders exact 1080x1440 PNG
    sample_photo = tmp_path / "desk.png"
    Image.new("RGB", (1200, 900), "#E6DFD3").save(sample_photo)
    card_html = templates.slide_html(
        "memo_note",
        {"title": "一个简单的小工具做法", "subtitle": "今天记录一下真实测试过程", "layout_mode": "photo_card"},
        "cover",
        0,
        6,
        {},
        bg_path=str(sample_photo),
    )
    assert "photo-frame" in card_html
    assert '<div class="bgimg"' not in card_html
    out_png = tmp_path / "cover_photo_card.png"
    res = renderer.render_html_batch([(card_html, str(out_png))])
    assert res[0]["ok"] is True
    with Image.open(out_png) as im:
        assert im.size == (1080, 1440)

    # 5. Verify prompt-preview API endpoint
    aid = None
    try:
        with session_scope() as db:
            art = Article(title="Cursor做小程序记录", body="记录真实开发流程和上线经验", category="AI工具", hashtags=["AI"], sections={}, title_candidates=[])
            db.add(art)
            db.flush()
            aid = art.id
        with TestClient(app) as client:
            with patch("backend.providers.llm_provider.llm_available", return_value=False):
                resp = client.get(f"/api/visuals/articles/{aid}/prompt-preview?template=memo_note&render_mode=photo_card")
            assert resp.status_code == 200
            data = resp.json()
            assert data["render_mode"] == "photo_card"
            assert "no neon glow" in data["prompt"]
    finally:
        if aid is not None:
            with session_scope() as db:
                a = db.get(Article, aid)
                if a:
                    db.delete(a)
