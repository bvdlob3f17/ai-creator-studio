import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.core.config import setup_logging
from backend.database.session import init_db, session_scope
from backend.workflows.runner import run_tracked
from backend.services.intelligence import pipeline
from backend.models.tables import IntelligenceItem

setup_logging()
init_db()
hours = int(sys.argv[1]) if len(sys.argv) > 1 else 24
rl = run_tracked("daily_intelligence", lambda rl: pipeline.collect_all(rl, hours=hours), "cli")
for l in rl.lines:
    print(l["level"], l["msg"])
with session_scope() as db:
    print("TOTAL ITEMS", db.query(IntelligenceItem).count())
    for r in db.query(IntelligenceItem).order_by(IntelligenceItem.importance.desc()).limit(8):
        print(r.id, r.category, r.enrich_mode, round(r.importance, 2), (r.title_zh or r.title)[:70], r.published_at)
