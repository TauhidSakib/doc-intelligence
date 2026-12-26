"""Re-embed every invoice and page with the configured embedding model.

Run after changing EMBED_PROVIDER / EMBED_MODEL:  docker compose exec api python -m app.reembed
"""
from sqlalchemy import select

from .db import session_scope
from .models import Document
from .pipeline.service import _embed


def main() -> None:
    with session_scope() as db:
        docs = db.scalars(select(Document)).all()
        for i, d in enumerate(docs, 1):
            _embed(db, d)
            print(f"\r{i}/{len(docs)}", end="", flush=True)
    print()


if __name__ == "__main__":
    main()
