"""End-to-end API tests against a real PostgreSQL (+pgvector). The background worker is
replaced by synchronous execution of the same task function, and the LLM by a fake that
echoes values from the document text, so the tests are deterministic and offline."""
import re

import pytest

from tests import factories as F
from tests.conftest import DB_AVAILABLE

pytestmark = [pytest.mark.db, pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL not available")]
H = {"X-API-Key": "test-key"}


def fake_llm(system, user, schema, **kw):
    """Reads values out of the text like a model would (verbatim copies)."""
    t = user.replace("   |   ", "   ")  # layout text marks column gaps with ' | '
    g = lambda p: (m.group(1).strip() if (m := re.search(p, t, re.I | re.M)) else None)
    return {"invoice_number": g(r"Invoice No:\s*(\S+)"), "invoice_date": g(r"Invoice Date:\s*(\S+)"),
            "supplier_name": g(r"<<<\n(?:--- page \d+ ---\n)?(.+)"), "customer_name": g(r"Bill To:\s*(.+)"),
            "currency": "GBP" if "GBP" in t else None,
            "line_items": [{"description": d.strip(), "quantity": q, "unit_price": u, "amount": a}
                           for d, q, u, a in re.findall(r"^(\S.{4,}?)\s+(\d+)\s+GBP ([\d.,]+)\s+GBP ([\d.,]+)$", t, re.M)],
            "subtotal": g(r"Subtotal:\s*GBP ([\d.,]+)"), "tax": g(r"VAT \(10%\):\s*GBP ([\d.,]+)"),
            "total": g(r"Total Due:\s*GBP ([\d.,]+)")}


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from app import db as dbm
    from app.api import documents as docs_api
    from app.main import app
    from app.pipeline import extract
    from app.pipeline.service import process_document

    dbm.init_db()
    with dbm.engine.begin() as c:
        c.execute(text("TRUNCATE documents, invoices, pages, validation_issues, corrections, processing_events CASCADE"))
    mp = pytest.MonkeyPatch()
    mp.setattr(extract, "generate_json", fake_llm)
    mp.setattr(docs_api, "enqueue", lambda doc_id: process_document(doc_id))  # run the job inline
    with TestClient(app) as c:
        yield c
    mp.undo()


def upload(client, *files):
    r = client.post("/api/documents", headers=H, files=[("files", f) for f in files])
    assert r.status_code == 202, r.text
    return r.json()


def test_health_and_auth(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"X-API-Key": "wrong"}).status_code == 401


def test_upload_digital_pdf_full_cycle(client):
    r = upload(client, ("inv.pdf", F.digital_pdf(), "application/pdf"))
    doc = r["accepted"][0]
    st = client.get(f"/api/documents/{doc['id']}/status", headers=H).json()
    assert st["status"] in ("completed", "needs_review") and st["progress"] == 1.0
    res = client.get(f"/api/documents/{doc['id']}/results", headers=H).json()
    inv = res["invoices"][0]
    assert inv["invoice_number"] == "INV-20931" and inv["total"] == 275.0 and inv["invoice_date"] == "2026-03-14"
    assert inv["currency"] == "GBP" and len(inv["line_items"]) == 2
    detail = client.get(f"/api/documents/{doc['id']}", headers=H).json()
    assert {e["stage"] for e in detail["events"]} >= {"text extraction / OCR", "segmentation", "AI extraction + validation"}
    pages = client.get(f"/api/documents/{doc['id']}/pages", headers=H).json()
    assert pages[0]["method"] == "text_layer"


def test_scanned_image_formats(client):
    r = upload(client, ("scan.png", F.image_bytes("PNG"), "image/png"), ("scan.jpg", F.image_bytes("JPEG"), "image/jpeg"),
               ("scan.tiff", F.image_bytes("TIFF"), "image/tiff"), ("scan.pdf", F.scanned_pdf(), "application/pdf"))
    assert len(r["accepted"]) == 4
    for d in r["accepted"]:
        res = client.get(f"/api/documents/{d['id']}/results", headers=H).json()
        assert res["status"] in ("completed", "needs_review"), res
        assert res["invoices"][0]["invoice_number"] == "INV-20931"


def test_duplicate_invoice_detected(client):
    # the same invoice (different file bytes) was already uploaded in test_upload_digital_pdf_full_cycle
    r = upload(client, ("resent.pdf", F.digital_pdf([F.invoice_lines() + ["Re-sent copy"]]), "application/pdf"))
    d = client.get(f"/api/documents/{r['accepted'][0]['id']}", headers=H).json()
    assert "DUPLICATE_INVOICE" in {i["code"] for i in d["invoices"][0]["issues"]}
    assert d["status"] == "needs_review"


def test_multi_invoice_pdf_is_segmented(client):
    other = dict(F.INVOICE, number="INV-30001", supplier="Acme Linen Co", total=275.00)
    r = upload(client, ("batch.pdf", F.digital_pdf([F.invoice_lines(), ["Terms: net 30"] * 6, F.invoice_lines(other)]), "application/pdf"))
    res = client.get(f"/api/documents/{r['accepted'][0]['id']}/results", headers=H).json()
    assert [i["invoice_number"] for i in res["invoices"]] == ["INV-20931", "INV-30001"]
    assert res["invoices"][0]["pages"] == [1, 2]


def test_spreadsheet_register_and_pdf_excel_cross_check(client):
    r = upload(client, ("register.xlsx", F.xlsx_bytes(), "application/octet-stream"),
               ("register.csv", F.messy_csv_bytes(), "text/csv"), ("legacy.xls", F.xls_bytes(), "application/vnd.ms-excel"))
    for d in r["accepted"]:
        res = client.get(f"/api/documents/{d['id']}/results", headers=H).json()
        assert len(res["invoices"]) == 2, res
    rep = client.get("/api/cross-verification", headers=H).json()
    assert rep["summary"]["document_register_pairs"] >= 1
    assert rep["summary"]["matches"] >= 1
    # INV-20932 has an inconsistent total in the register (100 + 10 != 999) -> validation error
    xl = client.get(f"/api/documents/{r['accepted'][0]['id']}", headers=H).json()
    bad = next(i for i in xl["invoices"] if i["invoice_number"] == "INV-20932")
    assert "TOTAL_MISMATCH" in {i["code"] for i in bad["issues"]}


def test_pdf_excel_mismatch_is_flagged(client):
    wrong = dict(F.INVOICE, total=280.00)  # PDF total differs from the register (275.00)
    r = upload(client, ("wrong.pdf", F.digital_pdf([F.invoice_lines(wrong)]), "application/pdf"))
    d = client.get(f"/api/documents/{r['accepted'][0]['id']}", headers=H).json()
    codes = {i["code"] for i in d["invoices"][0]["issues"]}
    assert {"CROSS_CHECK_MISMATCH", "TOTAL_MISMATCH"} <= codes


def test_corrupted_and_unsupported_files(client):
    r = upload(client, ("broken.pdf", b"%PDF-1.4\ngarbage", "application/pdf"),
               ("fake.xlsx", b"just text", "application/octet-stream"),
               ("empty.csv", b"", "text/csv"), ("virus.exe", b"MZ\x90\x00", "application/octet-stream"))
    assert [x["filename"] for x in r["rejected"]] == ["virus.exe"]
    statuses = {d["original_name"]: client.get(f"/api/documents/{d['id']}/status", headers=H).json() for d in r["accepted"]}
    assert all(s["status"] == "failed" and s["error"] for s in statuses.values()), statuses


def test_reprocess_failed_and_single(client):
    r = client.post("/api/documents/reprocess-failed", headers=H).json()
    assert r["requeued"] >= 1  # broken.pdf is retried (and fails again, cleanly)
    docs = client.get("/api/documents?status=completed", headers=H).json() + \
        client.get("/api/documents?status=needs_review", headers=H).json()
    d = docs[0]
    rr = client.post(f"/api/documents/{d['id']}/reprocess", headers=H)
    assert rr.status_code == 202
    assert client.get(f"/api/documents/{d['id']}/status", headers=H).json()["status"] in ("completed", "needs_review")
    assert client.post("/api/documents/00000000-0000-0000-0000-000000000000/reprocess", headers=H).status_code == 404


def test_manual_correction_revalidates_and_audits(client):
    q = client.get("/api/review-queue", headers=H).json()
    target = next(i for i in q if any(x["code"] == "TOTAL_MISMATCH" for x in i["issues"]) and i["source_kind"] == "document")
    r = client.patch(f"/api/invoices/{target['id']}", headers=H, json={"total": 275.0, "corrected_by": "qa"})
    assert r.status_code == 200
    inv = r.json()
    assert inv["total"] == 275.0 and inv["corrections"][0]["field"] == "total" and inv["corrections"][0]["corrected_by"] == "qa"
    assert "TOTAL_MISMATCH" not in {i["code"] for i in inv["issues"]}
    assert inv["field_confidence"]["total"]["score"] == 1.0
    bad = client.patch(f"/api/invoices/{target['id']}", headers=H, json={"total": "lots"})
    assert bad.status_code == 422
    assert client.patch(f"/api/invoices/{target['id']}", headers=H, json={"hacker_field": 1}).status_code == 422


def test_search_keyword_semantic_hybrid_and_filters(client):
    for mode in ("keyword", "semantic", "hybrid"):
        r = client.get("/api/search", headers=H, params={"q": "Northwind", "mode": mode}).json()
        assert r["total"] >= 1, mode
        assert any(h["kind"] == "invoice" and h["invoice"]["supplier_name"].startswith("Northwind") for h in r["hits"])
    r = client.get("/api/search", headers=H, params={"q": "INV-30001", "mode": "keyword", "scope": "invoices"}).json()
    assert r["hits"][0]["invoice"]["invoice_number"] == "INV-30001"
    f = client.get("/api/search", headers=H, params={"supplier": "acme", "min_total": 200, "max_total": 300}).json()
    assert f["mode"] == "filter" and all("Acme" in h["invoice"]["supplier_name"] for h in f["hits"])
    pages = client.get("/api/search", headers=H, params={"q": "Terms", "mode": "keyword", "scope": "pages"}).json()
    assert pages["hits"] and pages["hits"][0]["kind"] == "page"
    assert client.get("/api/search", headers=H, params={"q": "x", "mode": "bogus"}).status_code == 422


def test_stats_and_export(client):
    s = client.get("/api/stats", headers=H).json()
    assert s["invoices"] > 5 and s["documents"]["total"] > 5
    csv = client.get("/api/export/invoices.csv", headers=H)
    assert csv.status_code == 200 and "invoice_number" in csv.text.splitlines()[0]


def test_upload_limits(client):
    from app.config import get_settings
    many = [("f.csv", b"a,b\n1,2", "text/csv")] * (get_settings().max_files_per_request + 1)
    assert client.post("/api/documents", headers=H, files=[("files", f) for f in many]).status_code == 413


def test_page_image_endpoint(client):
    r = upload(client, ("pages.pdf", F.digital_pdf([F.invoice_lines(dict(F.INVOICE, number="INV-55001")), ["Terms: net 30"]]),
                        "application/pdf"))
    doc_id = r["accepted"][0]["id"]
    img = client.get(f"/api/documents/{doc_id}/pages/2/image?width=600", headers=H)
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/api/documents/{doc_id}/pages/9/image", headers=H).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/pages/1/image").status_code == 401  # still behind the API key


def test_vision_fallback_replaces_unreconciled_text_result(client):
    """Text extraction gives a total that does not reconcile (retry included); the vision model,
    given the page image, reads it correctly, so its result is kept and the swap is recorded."""
    from app.pipeline import extract, service

    inv = dict(F.INVOICE, number="INV-77001")
    calls = {"vision": 0}

    def llm(system, user, schema, images=None, model=None, **kw):
        out = fake_llm(system, user, schema)
        if images:
            calls["vision"] += 1
            assert model == "test-vision" and images[0][:8] == b"\x89PNG\r\n\x1a\n"
        else:
            out["total"] = out["subtotal"]  # a printed but wrong amount read as total: arithmetic fails
        return out

    mp = pytest.MonkeyPatch()
    mp.setattr(extract, "generate_json", llm)
    mp.setattr(service.settings, "vision_model", "test-vision")
    try:
        r = upload(client, ("hard_scan.png", F.image_bytes("PNG", lines=[ln.replace("£", "GBP ") for ln in F.invoice_lines(inv)]), "image/png"))
    finally:
        mp.undo()
    d = client.get(f"/api/documents/{r['accepted'][0]['id']}", headers=H).json()
    got = d["invoices"][0]
    codes = {i["code"] for i in got["issues"]}
    assert calls["vision"] >= 1, (codes, got["total"], d["pages"] if "pages" in d else None)
    assert got["total"] == 275.0 and "VISION_FALLBACK" in codes and "TOTAL_MISMATCH" not in codes


def test_sample_loader_queues_bundled_set(client):
    r = client.post("/api/documents/samples", headers=H)
    assert r.status_code == 202, r.text
    names = {d["original_name"]: d for d in r.json()["accepted"]}
    assert {"digital_invoice.pdf", "ap_register.xlsx", "scan_degraded.tiff"} <= set(names)
    assert names["corrupt_truncated.pdf"]["status"] in ("failed", "queued")   # handled, never a 500
    assert client.post("/api/documents/samples").status_code == 401
