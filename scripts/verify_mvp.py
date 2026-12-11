"""End-to-end MVP verification:
1. Collect today's global AI news (real network, dedupe, timestamps)
2. Score & pick top topic
3. Generate XiaoHongShu article (LLM if valid key, else labeled template mode)
4. Generate 6 x 1080x1440 PNG slides (cover + 4 cards + CTA)
5. Stage publish task in Publishing Workbench (readiness + dry-run preview; never auto-publishes)
"""
from __future__ import annotations
import os
import sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.core.config import setup_logging  # noqa: E402
from backend.database.session import init_db, session_scope  # noqa: E402
from backend.models.tables import IntelligenceItem, Topic, Article, ImageAsset  # noqa: E402
from backend.services.intelligence import pipeline  # noqa: E402
from backend.services.topic_engine import scorer  # noqa: E402
from backend.services.writing import writer  # noqa: E402
from backend.services.image_generation import renderer  # noqa: E402
from backend.services.publishing import xhs_publisher as xp  # noqa: E402
from backend.workflows.runner import run_tracked  # noqa: E402

setup_logging()
init_db()

print("=== STEP 1: Collect Today's Global AI News ===")
rl = run_tracked("daily_intelligence", lambda r: pipeline.collect_all(r, hours=24), "verify_mvp")
with session_scope() as db:
    total_intel = db.query(IntelligenceItem).count()
print(f"Collection status={rl.lines[-1]['msg'] if rl.lines else 'ok'} | Total DB intel={total_intel}")
assert total_intel >= 5, "Expected >= 5 real intelligence items"

print("\n=== STEP 2: Score & Pick Best Topic ===")
rec = scorer.recommend()
with session_scope() as db:
    best = db.get(Topic, rec["best"])
    print(f"Best Topic #{best.id} | score={best.score} | mode={best.score_mode} | title={best.title}")

print("\n=== STEP 3: Generate XiaoHongShu Article ===")
aid = writer.generate_article(topic_id=rec["best"])
with session_scope() as db:
    art = db.get(Article, aid)
    print(f"Article #{art.id} | mode={art.gen_mode} | style={art.style} | title={art.title} | body_len={len(art.body)} | tags={art.hashtags} | refs={len(art.references_json)}")

print("\n=== STEP 4: Generate 6 x 1080x1440 PNG Images ===")
gres = renderer.generate_set(aid, template=art.visual_template, n=6, use_ai_bg=False)
print(f"Render result: ok={gres['ok']}, failed={gres['failed']}, bg_mode={gres['bg_mode']}")
assert gres["ok"] == 6, "Expected 6 rendered PNGs"
with session_scope() as db:
    for im in db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position):
        p = Path(im.file_path)
        assert p.exists() and p.stat().st_size > 10_000
        with Image.open(p) as pil_im:
            assert pil_im.size == (1080, 1440)
        print(f"  Slide {im.position + 1} ({im.role}): {p.name} {im.width}x{im.height} ({p.stat().st_size // 1024} KB)")

print("\n=== STEP 5: Stage Publish Task & Verify Readiness / Confirmation Gate ===")
rd = xp.readiness(aid)
print(f"Readiness ok={rd['ok']} | checks={[c['msg'] for c in rd['checks']]}")
tid = xp.create_task(aid)
prep = xp.prepare_task(tid, dry_run=True)
print(f"Publish task #{tid} staged (dry_run preview={prep['preview']}); awaiting explicit user confirmation.")
print("\nMVP VERIFICATION PASSED!")
