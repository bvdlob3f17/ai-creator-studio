from __future__ import annotations
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session

from backend.core.config import DB_PATH
from backend.models.tables import Base

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False, "timeout": 30})


@event.listens_for(engine, "connect")
def _pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=30000")
    cur.close()


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    """Transactional scope: commit on success, rollback on error."""
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _migrate_columns() -> None:
    """Idempotently add new columns to existing SQLite tables without losing data."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(viral_cases)").fetchall()}
        if cols:
            if "media_type" not in cols:
                conn.exec_driver_sql("ALTER TABLE viral_cases ADD COLUMN media_type VARCHAR(16) DEFAULT 'text'")
            if "media_assets" not in cols:
                conn.exec_driver_sql("ALTER TABLE viral_cases ADD COLUMN media_assets JSON DEFAULT '{}'")
            if "extracted_media_text" not in cols:
                conn.exec_driver_sql("ALTER TABLE viral_cases ADD COLUMN extracted_media_text TEXT DEFAULT ''")

        vc_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(video_clips)").fetchall()}
        if vc_cols:
            for col_name, col_def in [
                ("score_detail", "JSON DEFAULT '{}'"),
                ("style_template_id", "INTEGER"),
                ("hook_start_sec", "FLOAT DEFAULT 0.0"),
                ("hook_end_sec", "FLOAT DEFAULT 0.0"),
                ("prepend_hook", "BOOLEAN DEFAULT 0"),
                ("remove_silence", "BOOLEAN DEFAULT 0"),
                ("speed", "FLOAT DEFAULT 1.0"),
                ("top_banner_text", "TEXT DEFAULT ''"),
            ]:
                if col_name not in vc_cols:
                    conn.exec_driver_sql(f"ALTER TABLE video_clips ADD COLUMN {col_name} {col_def}")

        user_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
        if user_cols and "token_version" not in user_cols:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN token_version INTEGER DEFAULT 1")

        cs_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(cs_messages)").fetchall()}
        if cs_cols:
            for col_name, col_def in [
                ("llm_model", "VARCHAR(80) DEFAULT ''"),
                ("reply_source", "VARCHAR(32) DEFAULT ''"),
                ("intent", "VARCHAR(32) DEFAULT ''"),
            ]:
                if col_name not in cs_cols:
                    conn.exec_driver_sql(f"ALTER TABLE cs_messages ADD COLUMN {col_name} {col_def}")


def init_db() -> None:
    from backend.database.seed import seed_defaults
    from backend.core.auth import ensure_jwt_secret
    Base.metadata.create_all(engine)
    _migrate_columns()
    with session_scope() as db:
        seed_defaults(db)
        ensure_jwt_secret(db)
