import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.core.config import setup_logging
from backend.database.session import init_db, session_scope
from backend.workflows.runner import run_tracked
from backend.services.topic_engine import scorer
from backend.services.writing import writer
from backend.services.image_generation import renderer
from backend.models.tables import Topic, ImageAsset
from PIL import Image

setup_logging(); init_db()
tpl = sys.argv[1] if len(sys.argv) > 1 else "knowledge_card"
r = scorer.recommend()
print("recommend", r)
with session_scope() as db:
    t = db.get(Topic, r["best"]); print("BEST", t.score, t.title, t.score_mode)
aid = writer.generate_article(topic_id=r["best"])
print("article", aid)
res = renderer.generate_set(aid, template=tpl, n=6)
print(res)
with session_scope() as db:
    for im in db.query(ImageAsset).filter_by(article_id=aid).order_by(ImageAsset.position):
        print(im.position, im.role, im.status, im.error, im.file_path, Image.open(im.file_path).size if im.file_path else None)
