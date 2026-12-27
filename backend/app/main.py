import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import documents, review, search
from .config import get_settings
from .db import engine, init_db
from .security import require_api_key

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()


DEFAULT_KEY = "change-me-dev-key"


def check_secrets(s=settings) -> None:
    """Fail closed: never run in production with the published development key."""
    if s.api_key == DEFAULT_KEY or len(s.api_key) < 16:
        if s.app_env.lower() == "production":
            raise RuntimeError("APP_ENV=production needs a strong API_KEY (>= 16 chars, not the default)")
        logging.getLogger("security").warning("using the development API key; set API_KEY before exposing this service")


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_secrets()
    init_db()
    yield


app = FastAPI(
    title="Document Intelligence API",
    version="1.0.0",
    description="Upload invoices, receipts, scans and spreadsheets; get validated structured data, "
                "cross-document verification, and keyword + semantic search.",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["X-API-Key", "Content-Type"])


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    """422 without echoing the rejected input: it may be non-JSON (NaN) or large/sensitive."""
    errors = [{k: v for k, v in e.items() if k in ("type", "loc", "msg")} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    if "%00" in request.url.query or "\x00" in request.url.query:   # Postgres rejects NUL in text
        resp = JSONResponse({"detail": "invalid character in query"}, status_code=400)
    else:
        resp = await call_next(request)
    h = resp.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):  # Swagger UI needs its CDN
        h["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; frame-ancestors 'none'"
    if request.url.path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")  # invoice data must not sit in shared/browser caches
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logging.getLogger("api").exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "internal server error"})  # no stack traces to clients


@app.get("/health", tags=["ops"])
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok", "llm": f"{settings.llm_provider}:{settings.llm_model}", "embeddings": settings.embed_model}


for r in (documents.router, search.router, review.router):
    app.include_router(r, dependencies=[Depends(require_api_key)])
