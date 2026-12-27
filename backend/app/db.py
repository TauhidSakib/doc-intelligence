import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

settings = get_settings()
engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
log = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create extensions, tables and search indexes (idempotent)."""
    from . import models  # noqa: F401  register models

    # several API worker processes start at once: an advisory lock serialises the DDL, otherwise
    # two concurrent CREATE EXTENSION / CREATE TABLE race and one process crashes on startup
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(7240011)"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        Base.metadata.create_all(conn)
        _match_embedding_dim(conn, models.DIM)
        for stmt in models.EXTRA_DDL:
            conn.execute(text(stmt))


def _match_embedding_dim(conn, dim: int) -> None:
    """EMBED_DIM changed since the tables were created: resize the vector columns (old vectors are
    dropped; their indexes are rebuilt by EXTRA_DDL) instead of failing every new document."""
    for table, index in (("invoices", "ix_invoices_emb"), ("pages", "ix_pages_emb")):
        cur = conn.execute(text("SELECT atttypmod FROM pg_attribute WHERE attrelid = to_regclass(:t) "
                                "AND attname = 'embedding'"), {"t": table}).scalar()
        if cur is not None and cur > 0 and cur != dim:
            log.warning("%s.embedding is vector(%s) but EMBED_DIM=%s: resizing the column; "
                        "run `python -m app.reembed` to rebuild search vectors", table, cur, dim)
            conn.execute(text(f"DROP INDEX IF EXISTS {index}"))
            conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN embedding TYPE vector({int(dim)}) USING NULL"))
