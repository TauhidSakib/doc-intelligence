"""Security hardening: hostile files, spreadsheet formula injection, rate limits, response headers and
fail-closed configuration. All offline; none of these needs the database."""
import io
import zipfile
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


def test_csv_export_neutralises_formula_injection():
    from app.api.review import _cell
    assert _cell('=HYPERLINK("http://evil","click")').startswith("'=")
    assert _cell("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert _cell("@SUM(A1)") == "'@SUM(A1)"
    assert _cell("-2+3") == "'-2+3"
    # ordinary values and real numbers (including negative credit notes) are untouched
    assert _cell("Acme Ltd") == "Acme Ltd"
    assert _cell(-125.5) == -125.5
    assert _cell(None) is None


def _xlsx_like(payload: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/sharedStrings.xml", payload)
    return buf.getvalue()


def test_zip_bomb_workbook_is_rejected():
    from app.pipeline.filetypes import UnsupportedFile, sniff
    bomb = _xlsx_like(b"\0" * (8 * 1024 * 1024))   # ~8 KB on disk, 8 MB unpacked: ratio ~1000x
    assert len(bomb) < 64 * 1024
    with pytest.raises(UnsupportedFile, match="zip bomb"):
        sniff(bomb, "register.xlsx")


def test_real_workbook_still_accepted():
    from pathlib import Path

    from app.pipeline.filetypes import sniff
    sample = Path(__file__).resolve().parents[1] / "samples" / "ap_register.xlsx"
    if not sample.exists():
        pytest.skip("bundled sample missing")
    assert sniff(sample.read_bytes(), sample.name)[0] == "xlsx"


def test_decompression_bomb_image_is_rejected():
    from PIL import Image

    from app.pipeline.documents import CorruptDocument, image_frames
    buf = io.BytesIO()
    Image.new("1", (12_000, 9_000)).save(buf, "PNG")   # 108 MP canvas in a small file
    with pytest.raises(CorruptDocument, match="safety limit|pixel"):
        next(image_frames(buf.getvalue()))


def test_huge_pdf_page_renders_at_capped_dpi():
    from app.pipeline.documents import MAX_IMAGE_PIXELS, _safe_dpi
    a4 = SimpleNamespace(rect=SimpleNamespace(width=595, height=842))
    assert _safe_dpi(a4, 200) == 200                        # normal pages are untouched
    giant = SimpleNamespace(rect=SimpleNamespace(width=14400, height=14400))  # 200 x 200 in, PDF maximum
    d = _safe_dpi(giant, 200)
    assert d < 200 and (200 * d) ** 2 <= MAX_IMAGE_PIXELS * 1.01


def test_rate_limiter_returns_429_after_budget():
    from app.security import RateLimiter
    lim = RateLimiter(per_minute=2)
    req = SimpleNamespace(client=SimpleNamespace(host="203.0.113.7"))
    lim(req); lim(req)
    with pytest.raises(HTTPException) as e:
        lim(req)
    assert e.value.status_code == 429
    lim(SimpleNamespace(client=SimpleNamespace(host="203.0.113.8")))  # other clients are unaffected


def test_production_refuses_default_api_key():
    from app.main import check_secrets
    with pytest.raises(RuntimeError):
        check_secrets(SimpleNamespace(api_key="change-me-dev-key", app_env="production"))
    with pytest.raises(RuntimeError):
        check_secrets(SimpleNamespace(api_key="short", app_env="production"))
    check_secrets(SimpleNamespace(api_key="change-me-dev-key", app_env="development"))  # dev only warns
    check_secrets(SimpleNamespace(api_key="x" * 32, app_env="production"))


def test_api_rejects_missing_key_and_sends_hardening_headers():
    from fastapi.testclient import TestClient

    from app.main import app
    r = TestClient(app).get("/api/documents")   # no lifespan, no DB: auth fails first
    assert r.status_code == 401
    h = r.headers
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["cache-control"] == "no-store"
    r = TestClient(app).get("/api/documents", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


def test_corrupt_file_reason_does_not_leak_server_paths():
    from app.pipeline.documents import CorruptDocument
    msg = str(CorruptDocument("cannot open PDF: Failed to open file '/data/uploads/9aeaa294.pdf'."))
    assert "/data/uploads" not in msg and "cannot open PDF" in msg
