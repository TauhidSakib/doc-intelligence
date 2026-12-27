"""Regression tests for the final robustness pass: review workflow (dismiss / approve / cross-check
copies), queue and worker failures, provider errors and API input hardening."""
import copy
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from tests import factories as F
from tests.conftest import DB_AVAILABLE
from tests.test_api import H, fake_llm, upload

pytestmark = [pytest.mark.db, pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL not available")]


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
    mp.setattr(docs_api, "enqueue", lambda doc_id: process_document(doc_id))
    with TestClient(app) as c:
        yield c
    mp.undo()


def _pdf(number, total, supplier="Robust Supplies Ltd"):
    inv = copy.deepcopy(F.INVOICE)
    inv.update(number=number, supplier=supplier, total=total)
    return (f"{number}-{total}.pdf", F.digital_pdf([F.invoice_lines(inv)]), "application/pdf")


def _invoice(client, doc_id):
    return client.get(f"/api/documents/{doc_id}", headers=H).json()["invoices"][0]


def _codes(inv, unresolved_only=True):
    return sorted(i["code"] for i in inv["issues"] if not (unresolved_only and i["resolved"]))


def test_cross_check_copies_do_not_pile_up_and_clear_when_fixed(client):
    a = upload(client, _pdf("INV-RB1", 275.00))["accepted"][0]
    b = upload(client, _pdf("INV-RB1", 300.00))["accepted"][0]
    inv_b = _invoice(client, b["id"])
    for _ in range(3):   # approving (or saving) B repeatedly must not add copies on A
        client.patch(f"/api/invoices/{inv_b['id']}", headers=H, json={"approve": True})
    inv_a = _invoice(client, a["id"])
    assert _codes(inv_a).count("CROSS_CHECK_MISMATCH") == 1
    assert client.get(f"/api/documents/{a['id']}", headers=H).json()["status"] == "needs_review"
    # B corrected to agree with A: A's copy disappears and A leaves the queue
    client.patch(f"/api/invoices/{inv_b['id']}", headers=H, json={"total": 275.00})
    inv_a = _invoice(client, a["id"])
    assert "CROSS_CHECK_MISMATCH" not in _codes(inv_a)
    assert inv_a["review_status"] != "needs_review"
    assert client.get(f"/api/documents/{a['id']}", headers=H).json()["status"] == "completed"


def test_deleting_or_reprocessing_the_other_document_clears_its_copies(client):
    a = upload(client, _pdf("INV-RB2", 275.00))["accepted"][0]
    b = upload(client, _pdf("INV-RB2", 310.00))["accepted"][0]
    assert _codes(_invoice(client, a["id"])).count("CROSS_CHECK_MISMATCH") == 1
    for _ in range(2):
        assert client.post(f"/api/documents/{b['id']}/reprocess", headers=H).status_code == 202
    assert _codes(_invoice(client, a["id"])).count("CROSS_CHECK_MISMATCH") == 1
    assert client.delete(f"/api/documents/{b['id']}", headers=H).status_code == 204
    inv_a = _invoice(client, a["id"])
    assert "CROSS_CHECK_MISMATCH" not in _codes(inv_a, unresolved_only=False)
    assert inv_a["review_status"] != "needs_review"


def test_dismissed_issue_stays_dismissed_and_approve_works(client):
    upload(client, _pdf("INV-RB3", 275.00))
    dup = upload(client, _pdf("INV-RB3", 275.00, supplier="Robust Supplies Ltd"))["accepted"][0]
    inv = _invoice(client, dup["id"])
    assert "DUPLICATE_INVOICE" in _codes(inv)
    issue = next(i for i in inv["issues"] if i["code"] == "DUPLICATE_INVOICE")
    r = client.post(f"/api/issues/{issue['id']}/resolve", headers=H)
    assert r.status_code == 200 and r.json()["review_status"] != "needs_review"
    out = client.patch(f"/api/invoices/{inv['id']}", headers=H, json={"approve": True}).json()
    assert out["review_status"] == "approved"
    dup_issues = [i for i in out["issues"] if i["code"] == "DUPLICATE_INVOICE"]
    assert dup_issues and all(i["resolved"] for i in dup_issues)
    assert client.get(f"/api/documents/{dup['id']}", headers=H).json()["status"] == "completed"


def test_corrections_reject_nan_infinity_and_absurd_amounts(client):
    doc = upload(client, _pdf("INV-RB4", 275.00))["accepted"][0]
    inv = _invoice(client, doc["id"])
    for bad in ('{"total": NaN}', '{"total": Infinity}', '{"total": 1e30}',
                '{"line_items": [{"amount": NaN}]}'):
        r = client.patch(f"/api/invoices/{inv['id']}", headers={**H, "Content-Type": "application/json"}, content=bad)
        assert r.status_code == 422, bad


def test_bad_query_parameters_are_4xx_not_500(client):
    assert client.get("/api/documents?limit=0", headers=H).status_code == 422
    assert client.get("/api/documents?offset=-1", headers=H).status_code == 422
    assert client.get("/api/review-queue?limit=-5", headers=H).status_code == 422
    assert client.get("/api/search?q=abc%00def", headers=H).status_code == 400
    assert client.post("/api/issues/99999999999/resolve", headers=H).status_code == 422
    assert client.get("/api/documents/not-a-uuid", headers=H).status_code == 422


def test_like_wildcards_in_user_text_are_literal(client):
    upload(client, _pdf("INV-RB5", 275.00))
    names = {d["original_name"] for d in client.get("/api/documents?q=_", headers=H).json()}
    assert not names or all("_" in n for n in names)
    assert client.get("/api/documents?q=%25", headers=H).json() == []


def test_csv_export_has_utf8_bom_for_excel(client):
    r = client.get("/api/export/invoices.csv", headers=H)
    assert r.status_code == 200 and r.content.startswith("\ufeff".encode())


def test_long_filenames_keep_their_extension():
    from app.security import safe_filename
    name = safe_filename("a" * 300 + ".pdf")
    assert len(name) <= 200 and name.endswith(".pdf")


def test_queue_outage_marks_failed_and_retry_recovers(client, monkeypatch):
    from app.api import documents as docs_api
    from app.pipeline.service import process_document
    from app.worker import QueueUnavailable

    def down(doc_id):
        raise QueueUnavailable("could not queue job: broker unavailable")

    monkeypatch.setattr(docs_api, "enqueue", down)
    r = upload(client, _pdf("INV-RB6", 275.00), _pdf("INV-RB7", 275.00))
    assert len(r["accepted"]) == 2   # the second file is still stored
    assert all(d["status"] == "failed" and "broker" in d["error"] for d in r["accepted"])
    monkeypatch.setattr(docs_api, "enqueue", lambda doc_id: process_document(doc_id))
    ids = {d["id"] for d in r["accepted"]}
    out = client.post("/api/documents/reprocess-failed", headers=H).json()
    assert ids <= set(out["ids"])
    for i in ids:
        assert client.get(f"/api/documents/{i}/status", headers=H).json()["status"] in ("completed", "needs_review")


def test_stuck_job_can_be_reprocessed_but_a_live_one_cannot(client, monkeypatch):
    from app import db as dbm
    from app.api import documents as docs_api
    from app.models import Document

    doc = upload(client, _pdf("INV-RB8", 275.00))["accepted"][0]
    with dbm.SessionLocal() as s:
        d = s.get(Document, uuid.UUID(doc["id"]))
        d.status = "processing"
        s.commit()
        s.execute(Document.__table__.update().where(Document.id == d.id)
                  .values(updated_at=datetime.now(timezone.utc) - timedelta(minutes=30)))
        s.commit()
    monkeypatch.setattr(docs_api, "is_running", lambda doc_id: True)    # a live worker holds the lock
    assert client.post(f"/api/documents/{doc['id']}/reprocess", headers=H).status_code == 409
    monkeypatch.setattr(docs_api, "is_running", lambda doc_id: False)   # the worker died
    assert client.post(f"/api/documents/{doc['id']}/reprocess", headers=H).status_code == 202


def test_document_deleted_while_processing_stops_quietly(client, monkeypatch):
    from app import db as dbm
    from app.models import Document
    from app.pipeline import service

    doc = upload(client, _pdf("INV-RB9", 275.00))["accepted"][0]
    real = service._process_paged

    def delete_midway(db, d, t0=None):
        with dbm.SessionLocal() as other:   # the user deletes it from the UI meanwhile
            other.delete(other.get(Document, d.id))
            other.commit()
        return real(db, d, t0)

    monkeypatch.setattr(service, "_process_paged", delete_midway)
    assert service.process_document(doc["id"]) == "missing"


def test_one_failing_segment_falls_back_to_rules_instead_of_failing_the_document(client, monkeypatch):
    from app.pipeline import service

    real = service.extract_invoice

    def flaky(text, ocr_conf=None, images=None, model=None, use_llm=True):
        if use_llm:
            raise TypeError("provider returned an unexpected shape")
        return real(text, ocr_conf, images, model, use_llm)

    monkeypatch.setattr(service, "extract_invoice", flaky)
    doc = upload(client, _pdf("INV-RB10", 275.00))["accepted"][0]
    detail = client.get(f"/api/documents/{doc['id']}", headers=H).json()
    assert detail["status"] in ("completed", "needs_review")
    assert "LLM_UNAVAILABLE" in _codes(detail["invoices"][0])


def test_unexpected_provider_response_shape_becomes_llm_error(monkeypatch):
    import httpx

    from app.config import get_settings
    from app.llm import providers

    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": None, "refusal": "no"}}]}

    monkeypatch.setattr(get_settings(), "llm_provider", "openai")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    with pytest.raises(providers.LLMError):
        providers.generate_json("s", "u", {"type": "object"})


def test_local_vision_tag_routes_to_ollama_even_with_a_cloud_main_model(monkeypatch):
    from app.config import get_settings
    from app.llm.providers import split_model

    monkeypatch.setattr(get_settings(), "llm_provider", "anthropic")
    assert split_model("qwen2.5vl:7b") == ("ollama", "qwen2.5vl:7b")
    assert split_model("anthropic:claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    assert split_model(None)[0] == "anthropic"
