import os

# Tests use their own database and deterministic, offline providers.
TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://docintel:docintel@localhost:5432/docintel_test")
os.environ["DATABASE_URL"] = TEST_DB
os.environ.setdefault("EMBED_PROVIDER", "hash")
os.environ.setdefault("STORAGE_DIR", "/tmp/docintel-test-uploads")
os.environ["API_KEY"] = "test-key"
os.environ.setdefault("PAGE_WORKERS", "1")


def _ensure_db():
    import psycopg
    from sqlalchemy.engine import make_url

    u = make_url(TEST_DB)
    admin = f"host={u.host} port={u.port or 5432} user={u.username} password={u.password} dbname=postgres"
    with psycopg.connect(admin, autocommit=True, connect_timeout=3) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (u.database,)).fetchone():
            c.execute(f'CREATE DATABASE "{u.database}"')


try:
    _ensure_db()
    DB_AVAILABLE = True
except Exception:  # unit tests still run without Postgres
    DB_AVAILABLE = False
