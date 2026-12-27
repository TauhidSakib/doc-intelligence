"""API-key auth (constant-time compare), filename sanitising and a small in-memory rate limiter.
Production would sit behind an identity provider (OIDC) + gateway rate limiting; the
interfaces here are the seams for that."""
import hmac
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request, status

from .config import get_settings


def require_api_key(x_api_key: str | None = Header(default=None)) -> str:
    expected = get_settings().api_key
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing X-API-Key")
    return "api-key-user"


def safe_filename(name: str) -> str:
    name = (name or "upload").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^\w.\- ()]", "_", name).strip(" .") or "upload"
    if len(name) > 200:   # keep the extension: it decides how the file is processed
        stem, dot, ext = name.rpartition(".")
        name = (stem[:200 - len(ext) - 1] + "." + ext) if dot and len(ext) <= 10 else name[:200]
    return name


class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def __call__(self, request: Request):
        key = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_minute:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate limit exceeded, retry later")
            q.append(now)


upload_limiter = RateLimiter(per_minute=60)
search_limiter = RateLimiter(per_minute=120)   # search embeds the query: cheap, but not free
