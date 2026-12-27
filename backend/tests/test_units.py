"""Unit tests: file sniffing, normalisation, spreadsheets, OCR, PDF/image processing,
segmentation, extraction (grounding / fallback), validation, cross-verification."""
from datetime import date

import numpy as np
import pytest

from app.pipeline import extract as X
from app.pipeline.crossverify import Rec, cross_verify
from app.pipeline.documents import CorruptDocument, image_pages, pdf_pages
from app.pipeline.filetypes import UnsupportedFile, sniff
from app.pipeline.normalize import norm_invoice_number, parse_amount, parse_date_ex
from app.pipeline.ocr import ocr_image, preprocess
from app.pipeline.segment import segment_pages
from app.pipeline.spreadsheets import SpreadsheetError, map_columns, parse_spreadsheet, SYNONYMS
from app.pipeline.validate import needs_review, validate_fields
from tests import factories as F


# ------------------------------------------------------------------ file types
@pytest.mark.parametrize("data,name,expected", [
    (b"%PDF-1.7 ...", "a.pdf", "pdf"), (b"\x89PNG\r\n\x1a\n", "a.png", "image"), (b"\xff\xd8\xff\xe0", "a.jpg", "image"),
    (b"II*\x00abcd", "a.tif", "image"), (b"\xd0\xcf\x11\xe0\xa1\xb1", "a.xls", "xls"), (b"a,b\n1,2", "a.csv", "csv"),
])
def test_sniff_magic_bytes(data, name, expected):
    assert sniff(data, name)[0] == expected


def test_sniff_real_xlsx_and_rejects_fakes():
    assert sniff(F.xlsx_bytes(), "x.xlsx")[0] == "xlsx"
    for bad, name in [(b"", "e.pdf"), (b"plain text pretending", "x.xlsx"), (b"PK\x03\x04garbage", "x.xlsx"),
                      (b"\x00\x01binary", "x.csv")]:
        with pytest.raises(UnsupportedFile):
            sniff(bad, name)


# ------------------------------------------------------------------ normalisation
@pytest.mark.parametrize("raw,val", [
    ("$1,234.50", 1234.50), ("1.234,50 €", 1234.50), ("BDT 5 000", 5000.0), ("(120.00)", -120.0), ("12,50", 12.5),
    ("1,234", 1234.0), ("£0.00", 0.0), ("abc", None), (None, None), (99.9, 99.9), ("1.234.567", 1234567.0),
])
def test_parse_amount(raw, val):
    assert parse_amount(raw) == val


@pytest.mark.parametrize("raw,mf,expected,amb", [
    ("2026-03-14", False, date(2026, 3, 14), False), ("14/03/2026", False, date(2026, 3, 14), False),
    ("03/14/2026", True, date(2026, 3, 14), False), ("March 14, 2026", False, date(2026, 3, 14), False),
    ("14 Mar 2026", False, date(2026, 3, 14), False), ("05/06/2026", False, date(2026, 6, 5), True),
    ("05/06/2026", True, date(2026, 5, 6), True), ("31st January 2025", False, date(2025, 1, 31), False),
    (46000, False, date(2025, 12, 9), False), ("not a date", False, None, False),
])
def test_parse_date(raw, mf, expected, amb):
    assert parse_date_ex(raw, mf) == (expected, amb)


def test_invoice_number_normalisation():
    assert norm_invoice_number("INV-00123") == norm_invoice_number("inv 123") == norm_invoice_number("#123") == "123"
    assert norm_invoice_number("CG/2026/77") == "CG202677"
    assert norm_invoice_number(None) is None


# ------------------------------------------------------------------ spreadsheets
def test_xlsx_multiple_sheets_and_line_items_join():
    sheets = parse_spreadsheet(F.xlsx_bytes(), "xlsx")
    kinds = {s.name: s.kind for s in sheets}
    assert kinds == {"Info": "table", "Invoices": "invoices", "Line Items": "line_items"}
    recs = next(s for s in sheets if s.kind == "invoices").records
    assert len(recs) == 2
    r = recs[0]
    assert r["invoice_number"] == "INV-20931" and r["total"] == 275.0 and r["invoice_date"] == date(2026, 3, 14)
    assert len(r["line_items"]) == 2 and r["line_items"][0]["amount"] == 125.0


def test_xls_legacy_format():
    recs = parse_spreadsheet(F.xls_bytes(), "xls")[0].records
    assert [r["invoice_number"] for r in recs] == ["INV-20931", "INV-20932"]


def test_messy_csv_semicolons_decimal_comma_title_row():
    s = parse_spreadsheet(F.messy_csv_bytes(), "csv")[0]
    assert s.kind == "invoices"
    assert s.records[1]["total"] == 999.0 and s.records[0]["subtotal"] == 250.0
    assert s.mapping["supplier_name"] == "Supplier Name"


def test_column_mapping_fuzzy():
    m = map_columns(["Invoice Numbr", "Vendor Name", "Grand Total", "VAT Amount"], SYNONYMS)
    assert m == {"invoice_number": "Invoice Numbr", "supplier_name": "Vendor Name", "total": "Grand Total", "tax": "VAT Amount"}


@pytest.mark.parametrize("data,ft", [(b"", "csv"), (b"not excel", "xlsx"), (b"\xd0\xcf\x11\xe0broken", "xls")])
def test_corrupt_spreadsheets_raise(data, ft):
    with pytest.raises(SpreadsheetError):
        parse_spreadsheet(data, ft)


# ------------------------------------------------------------------ OCR
def test_ocr_clean_image_fast_path():
    r = ocr_image(np.array(F.text_image()))
    assert r.method == "tesseract" and r.confidence > 80
    assert "INV-20931" in r.text and "275.00" in r.text


def test_ocr_poor_quality_image_still_reads_key_values():
    img = np.array(F.text_image(noise=60000, blur=1.2, scale=0.55))
    r = ocr_image(img)
    assert "275" in r.text.replace(",", "")
    assert r.words > 20


def test_preprocess_deskews_and_upscales():
    img = F.text_image(scale=0.5).rotate(4, expand=True, fillcolor=255)
    out = preprocess(np.array(img))
    assert max(out.shape) >= 2000


# ------------------------------------------------------------------ PDF / image documents
def test_digital_pdf_uses_text_layer(tmp_path):
    p = tmp_path / "d.pdf"; p.write_bytes(F.digital_pdf())
    pages = pdf_pages(str(p), workers=1)
    assert len(pages) == 1 and pages[0].method == "text_layer" and "INV-20931" in pages[0].text


def test_scanned_pdf_falls_back_to_ocr(tmp_path):
    p = tmp_path / "s.pdf"; p.write_bytes(F.scanned_pdf())
    pages = pdf_pages(str(p), workers=1)
    assert pages[0].method in ("tesseract", "rapidocr") and "INV-20931" in pages[0].text


def test_multipage_pdf_parallel(tmp_path):
    p = tmp_path / "m.pdf"
    p.write_bytes(F.digital_pdf([F.invoice_lines(), ["Terms and conditions apply."] * 8, F.invoice_lines()]))
    pages = pdf_pages(str(p), workers=2)
    assert [x.page_no for x in pages] == [1, 2, 3]


def test_multiframe_tiff(tmp_path):
    import io
    a, b = F.text_image(), F.text_image(lines=["Second page", "Invoice No: INV-1", "Total: 10.00"])
    buf = io.BytesIO(); a.save(buf, "TIFF", save_all=True, append_images=[b])
    p = tmp_path / "t.tiff"; p.write_bytes(buf.getvalue())
    pages = image_pages(str(p))
    assert len(pages) == 2 and "Second page" in pages[1].text


@pytest.mark.parametrize("data", [b"%PDF-1.4\n1 0 obj garbage", b"%PDF-"])
def test_corrupted_pdf_raises(tmp_path, data):
    p = tmp_path / "c.pdf"; p.write_bytes(data)
    with pytest.raises(CorruptDocument):
        pdf_pages(str(p), workers=1)


def test_truncated_pdf_is_handled(tmp_path):
    good = F.digital_pdf()
    p = tmp_path / "t.pdf"; p.write_bytes(good[: len(good) // 2])
    try:
        pages = pdf_pages(str(p), workers=1)  # PyMuPDF may repair it ...
        assert isinstance(pages, list)
    except CorruptDocument:                   # ... or we report it cleanly
        pass


def test_garbage_image_raises(tmp_path):
    p = tmp_path / "g.png"; p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    with pytest.raises(CorruptDocument):
        image_pages(str(p))


# ------------------------------------------------------------------ segmentation
def test_segmentation_splits_batch_and_keeps_continuations():
    texts = ["INVOICE\nInvoice No: A-100\nItem 10.00\nTotal: 10.00",
             "INVOICE\nInvoice No: B-200\nItem 5.00",
             "Invoice B-200 (continued)\nItem 7.00\nTotal Due: 12.00",
             "Terms and conditions. Payment within 30 days.",
             "TAX INVOICE\nInvoice #: C-300\nTotal: 99.00"]
    segs = segment_pages(texts)
    inv = [s.pages for s in segs if s.is_invoice]
    assert inv == [[1], [2, 3, 4], [5]]


def test_segmentation_cover_page_is_not_invoice():
    segs = segment_pages(["Dear customer, please find attached.", "INVOICE\nInvoice No: X-1\nTotal: 5.00"])
    assert [s.is_invoice for s in segs] == [False, True]


# ------------------------------------------------------------------ extraction
TEXT = "\n".join(F.invoice_lines())


def fake_llm(payload):
    def _gen(system, user, schema, **kw):
        assert "INVOICE TEXT" in user and schema["properties"]["line_items"]
        return payload
    return _gen


GOOD = {"invoice_number": "INV-20931", "invoice_date": "14/03/2026", "supplier_name": "Northwind Medical Supplies Ltd",
        "customer_name": "Cottage Care Services", "currency": "£", "subtotal": "£250.00", "tax": "£25.00",
        "total": "£275.00", "line_items": [
            {"description": "Nitrile gloves (box of 100)", "quantity": "10", "unit_price": "£12.50", "amount": "£125.00"},
            {"description": "Wound dressing kit", "quantity": "4", "unit_price": "£31.25", "amount": "£125.00"}]}


def test_extraction_normalises_and_scores(monkeypatch):
    monkeypatch.setattr(X, "generate_json", fake_llm(GOOD))
    e = X.extract_invoice(TEXT, 95)
    f = e.fields
    assert f["invoice_number"] == "INV-20931" and f["invoice_date"] == date(2026, 3, 14)
    assert f["currency"] == "GBP" and (f["subtotal"], f["tax"], f["total"]) == (250.0, 25.0, 275.0)
    assert len(f["line_items"]) == 2 and e.overall > 0.8
    assert e.confidence["total"]["score"] > 0.85
    assert not [n for n in e.notes if n["code"] == "UNGROUNDED_VALUE"]


def test_hallucinated_values_are_removed(monkeypatch):
    bad = dict(GOOD, total="£2,750.00", customer_name="Imaginary Holdings plc", invoice_number="INV-99999")
    monkeypatch.setattr(X, "generate_json", fake_llm(bad))
    e = X.extract_invoice(TEXT, 95)
    assert e.fields["total"] is None and e.fields["customer_name"] is None and e.fields["invoice_number"] is None
    codes = [(n["code"], n["field"]) for n in e.notes]
    assert ("UNGROUNDED_VALUE", "total") in codes and ("UNGROUNDED_VALUE", "customer_name") in codes


def test_missing_values_stay_null(monkeypatch):
    monkeypatch.setattr(X, "generate_json", fake_llm(dict(GOOD, tax=None, currency=None)))
    e = X.extract_invoice(TEXT, 95)
    assert e.fields["tax"] is None and e.confidence["tax"]["score"] == 0


def test_llm_outage_falls_back_to_rules(monkeypatch):
    def boom(*a, **k):
        raise X.LLMError("connection refused")
    monkeypatch.setattr(X, "generate_json", boom)
    e = X.extract_invoice(TEXT, 95)
    assert e.extractor == "rules"
    assert e.fields["invoice_number"] == "INV-20931" and e.fields["total"] == 275.0
    assert any(n["code"] == "LLM_UNAVAILABLE" for n in e.notes)
    assert all(c["score"] <= 0.6 for c in e.confidence.values())


def test_rules_extractor_on_its_own():
    r = X.rules_extract(TEXT)
    assert r["invoice_number"] == "INV-20931" and r["currency"] == "GBP" and "275.00" in r["total"]


def test_schema_puts_line_items_before_totals():
    keys = list(X.SCHEMA["properties"])
    assert keys.index("line_items") < keys.index("subtotal") < keys.index("total")


# ------------------------------------------------------------------ validation
def base_fields(**kw):
    f = {"invoice_number": "A1", "invoice_date": date(2026, 1, 5), "supplier_name": "S", "customer_name": "C",
         "currency": "USD", "subtotal": 100.0, "tax": 10.0, "total": 110.0,
         "line_items": [{"description": "x", "quantity": 2, "unit_price": 50.0, "amount": 100.0}]}
    f.update(kw)
    return f


def codes(issues):
    return {i["code"] for i in issues}


def test_valid_invoice_has_no_errors():
    iss = validate_fields(base_fields(), today=date(2026, 6, 1))
    assert not [i for i in iss if i["severity"] == "error"]
    assert not needs_review(iss, 0.95, 0.75)


@pytest.mark.parametrize("kw,code", [
    ({"total": 120.0}, "TOTAL_MISMATCH"),
    ({"invoice_number": None}, "MISSING_FIELD"),
    ({"total": None}, "MISSING_FIELD"),
    ({"line_items": [{"description": "x", "quantity": 2, "unit_price": 50.0, "amount": 90.0}]}, "LINE_ITEM_MATH"),
    ({"line_items": [{"description": "x", "quantity": 1, "unit_price": 80.0, "amount": 80.0}]}, "LINE_ITEMS_SUM_MISMATCH"),
    ({"subtotal": -100.0, "total": -90.0}, "NEGATIVE_AMOUNT"),
    ({"tax": 60.0, "total": 160.0}, "UNUSUAL_TAX_RATE"),
    ({"invoice_date": date(2027, 1, 1)}, "FUTURE_DATE"),
    ({"line_items": []}, "NO_LINE_ITEMS"),
])
def test_validation_rules(kw, code):
    assert code in codes(validate_fields(base_fields(**kw), today=date(2026, 6, 1)))


def test_rounding_tolerance():
    assert "TOTAL_MISMATCH" not in codes(validate_fields(base_fields(total=110.01)))


def test_low_confidence_triggers_review():
    iss = validate_fields(base_fields(), confidence={"total": {"score": 0.4}}, today=date(2026, 6, 1))
    assert "LOW_CONFIDENCE" in codes(iss) and needs_review(iss, 0.9, 0.75) is False
    assert needs_review(iss, 0.5, 0.75) is True


# ------------------------------------------------------------------ cross verification
def rec(i, doc, kind, key, **f):
    base = {"supplier_name": "Northwind Medical", "total": 275.0, "subtotal": 250.0, "tax": 25.0}
    base.update(f)
    return Rec(i, doc, f"{doc}.pdf", kind, "pdf", key, base)


def test_cross_verify_pdf_pdf_and_pdf_excel():
    rep = cross_verify([
        rec("1", "d1", "document", "20931"),
        rec("2", "d2", "document", "20931"),                         # identical re-send -> match
        rec("3", "reg", "register", "20931", total=375.0),           # register disagrees
        rec("4", "d3", "document", "777"),                           # not in register
        rec("5", "reg", "register", "888", supplier_name="Other"),   # row without document
        rec("6", "d4", "document", "20931", supplier_name="Totally Different Co"),  # same no., other supplier
    ])
    s = rep["summary"]
    assert s["document_document_pairs"] == 1 and s["document_register_pairs"] == 2
    mism = [p for p in rep["pairs"] if p["status"] == "mismatch"]
    assert len(mism) == 2 and all(p["kind"] == "document-register" for p in mism)
    assert mism[0]["differences"][0]["field"] == "total" and mism[0]["differences"][0]["difference"] == -100.0
    assert s["documents_missing_in_register"] == 2  # '777' and the other-supplier doc are not in the register
    assert s["register_rows_without_document"] == 1


def test_numeric_ocr_confusions_repaired_only_in_amounts():
    from app.pipeline.ocr import fix_numeric_confusions as fx
    assert fx("Total Oue: GBP 27S.00") == "Total Oue: GBP 275.00"
    assert fx("Amount 1,2O4.5O") == "Amount 1,204.50"
    assert fx("SOLD TO Bob 12 Oak St") == "SOLD TO Bob 12 Oak St"     # words untouched
    assert fx("Invoice INV-1043") == "Invoice INV-1043"


def test_self_correction_retry_used_when_totals_do_not_reconcile(monkeypatch):
    wrong = dict(GOOD, line_items=[GOOD["line_items"][0]])  # forgot a line -> sum != subtotal
    calls = []

    def gen(system, user, schema, **kw):
        calls.append(user)
        return wrong if len(calls) == 1 else GOOD
    monkeypatch.setattr(X, "generate_json", gen)
    e = X.extract_invoice(TEXT, 95)
    assert len(calls) == 2 and "inconsistencies" in calls[1]
    assert len(e.fields["line_items"]) == 2 and any(n["code"] == "SELF_CORRECTED" for n in e.notes)


def test_no_retry_when_consistent(monkeypatch):
    calls = []
    monkeypatch.setattr(X, "generate_json", lambda *a, **k: calls.append(1) or GOOD)
    X.extract_invoice(TEXT, 95)
    assert len(calls) == 1


def test_line_item_math_suggests_quantity():
    iss = validate_fields(base_fields(line_items=[{"description": "x", "quantity": 3, "unit_price": 4.0, "amount": 100.0}],
                                      subtotal=100.0), today=date(2026, 6, 1))
    li = next(i for i in iss if i["code"] == "LINE_ITEM_MATH")
    assert li["details"]["suggested_quantity"] == 25 and "probably 25" in li["message"]


def test_truncated_invoice_number_snapped_to_printed_token(monkeypatch):
    monkeypatch.setattr(X, "generate_json", fake_llm(dict(GOOD, invoice_number="INV-2093")))
    e = X.extract_invoice(TEXT, 95)
    assert e.fields["invoice_number"] == "INV-20931"
    assert any(n["code"] == "VALUE_REPAIRED" for n in e.notes)


def test_substring_invoice_number_not_accepted_as_grounded():
    assert X.snap_invoice_number("20931", "Invoice No: INV-20931X99") is None
    assert X.snap_invoice_number("INV-20931", "Invoice No: INV-20931") == "INV-20931"


def test_misread_line_amount_recovered_only_when_subtotal_verifies(monkeypatch):
    text = TEXT.replace("GBP 125.00\nWound", "GBP 1Z5.0O\nWound").replace("£125.00\nWound", "£1Z5.0O\nWound")
    bad = dict(GOOD, line_items=[dict(GOOD["line_items"][0], amount=None), GOOD["line_items"][1]])
    monkeypatch.setattr(X, "generate_json", fake_llm(bad))
    e = X.extract_invoice(text, 90)
    assert [li["amount"] for li in e.fields["line_items"]] == [125.0, 125.0]
    assert any(n["code"] == "DERIVED_VALUE" for n in e.notes)
    # if the result would NOT match the printed subtotal, nothing is derived
    monkeypatch.setattr(X, "generate_json", fake_llm(dict(bad, subtotal="£999.00")))
    e2 = X.extract_invoice(text.replace("250.00", "999.00"), 90)
    assert e2.fields["line_items"][0]["amount"] is None


def test_dates_with_spaces_dropped_by_ocr():
    from datetime import date
    from app.pipeline.extract import dates_in
    from app.pipeline.normalize import parse_date_ex
    assert parse_date_ex("January10,2026")[0] == date(2026, 1, 10)
    assert parse_date_ex("15Feb2026")[0] == date(2026, 2, 15)
    assert parse_date_ex("March06,2025")[0] == date(2025, 3, 6)
    assert {date(2026, 2, 15), date(2025, 3, 6)} <= dates_in("Issuedate:15Feb2026 | Date:March06,2025", False)
    assert parse_date_ex("INV2026")[0] is None  # no month name, no date


def test_invoice_number_grounding_with_dot_separators():
    from app.pipeline.extract import snap_invoice_number
    assert snap_invoice_number("INV108119", "BILL NO.INV108119   |   40478") == "INV108119"
    assert snap_invoice_number("INV576311", "BILL.NO..INV576311") == "INV576311"
    assert snap_invoice_number("INV10811", "BILL NO.INV108119") == "INV108119"  # truncated -> printed value
    assert snap_invoice_number("BILL-7", "BILL-77672 dated") is None  # not a whole printed ID
    assert snap_invoice_number("2026/843348", "Invoice#: CG/2026/843348") is None


def test_semicolon_thousands_separator_repaired():
    from app.pipeline.ocr import fix_numeric_confusions
    assert fix_numeric_confusions("Total 1;492.04") == "Total 1,492.04"
    assert fix_numeric_confusions("items: 3;4 boxes") == "items: 3;4 boxes"


def test_subtotal_derived_only_when_printed(monkeypatch):
    from app.pipeline import extract
    text = ("Invoice no: 51109338\nDate of issue: 04/13/2013\nSeller: Andrews, Kirby and Valdez\n"
            "SUMMARY\nVAT [%]   |   Net worth   |   VAT   |   Gross worth\n"
            "Total   |   $ 1 433,55   |   $ 143,35   |   $ 1576,90\n")
    def llm(system, user, schema, **kw):
        return {"invoice_number": "51109338", "invoice_date": "04/13/2013", "supplier_name": "Andrews, Kirby and Valdez",
                "customer_name": None, "currency": "$", "line_items": [], "subtotal": None, "tax": "143,35", "total": "1576,90"}
    monkeypatch.setattr(extract, "generate_json", llm)
    ext = extract.extract_invoice(text)
    assert ext.fields["subtotal"] == 1433.55
    assert any(n["code"] == "DERIVED_VALUE" and n["field"] == "subtotal" for n in ext.notes)
    ext2 = extract.extract_invoice(text.replace("1 433,55", "1 400,00"))  # total - tax not printed -> stays empty
    assert ext2.fields["subtotal"] is None


def test_document_lock_blocks_duplicate_delivery(monkeypatch):
    """A message re-delivered while its job still runs must not start a second run."""
    from app import worker

    class FakeRedis:
        def __init__(self): self.d = {}
        def set(self, k, v, nx=False, ex=None):
            if nx and k in self.d: return None
            self.d[k] = v.encode(); return True
        def get(self, k): return self.d.get(k)
        def delete(self, k): self.d.pop(k, None)
        def expire(self, k, ttl): return k in self.d
        def exists(self, k): return int(k in self.d)

    monkeypatch.setattr(worker, "_redis", FakeRedis())
    with worker.document_lock("doc-1") as first:
        with worker.document_lock("doc-1") as second:
            assert first is True and second is False
    with worker.document_lock("doc-1") as again:  # released after the first run ends
        assert again is True
    # the job stops itself (JOB_DEADLINE) before the broker could re-deliver the message
    assert worker.celery_app.conf.broker_transport_options["visibility_timeout"] > worker.JOB_DEADLINE


def test_vision_model_can_name_another_provider():
    from app.llm.providers import split_model, _strict
    assert split_model("anthropic:claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    prov, name = split_model("qwen2.5vl:7b")          # an Ollama tag is not a provider prefix
    assert name == "qwen2.5vl:7b" and prov != "qwen2.5vl"
    s = _strict({"type": "object", "properties": {"a": {"type": "array", "items": {"type": "object", "properties": {}}}}})
    assert s["additionalProperties"] is False and s["properties"]["a"]["items"]["additionalProperties"] is False


def test_unreadable_quantity_recomputed_only_when_whole(monkeypatch):
    items = [dict(GOOD["line_items"][0], quantity=None), GOOD["line_items"][1]]
    monkeypatch.setattr(X, "generate_json", fake_llm(dict(GOOD, line_items=items)))
    e = X.extract_invoice(TEXT, 95)
    li = e.fields["line_items"][0]
    assert li["quantity"] == 10 and li.get("derived")
    assert any(n["code"] == "DERIVED_VALUE" and n["field"] == "line_items" for n in e.notes)


def test_retry_that_drops_a_value_cannot_hide_a_mismatch(monkeypatch):
    # first pass: printed totals do not reconcile; the "retry" reconciles only by dropping the subtotal
    first = dict(GOOD, total="£275.00", subtotal="£250.00", tax="£35.00")
    text = TEXT.replace("£25.00", "£35.00")
    answers = iter([first, dict(first, subtotal=None)])
    monkeypatch.setattr(X, "generate_json", lambda *a, **k: next(answers))
    e = X.extract_invoice(text, 95)
    assert e.fields["subtotal"] == 250.0
    assert not any(n["code"] == "SELF_CORRECTED" for n in e.notes)


def test_wrong_printed_line_amount_on_digital_pdf_is_flagged_not_fixed(monkeypatch):
    # digital text layer: line 1 prints £135.00 although 10 x £12.50 = £125.00 (a real document error)
    text = TEXT.replace("£125.00", "£135.00", 1)
    items = [dict(GOOD["line_items"][0], amount="£135.00"), GOOD["line_items"][1]]
    monkeypatch.setattr(X, "generate_json", fake_llm(dict(GOOD, line_items=items)))
    e = X.extract_invoice(text, None)
    assert e.fields["line_items"][0]["amount"] == 135.0
    assert not any(n["code"] == "DERIVED_VALUE" for n in e.notes)


@pytest.mark.parametrize("raw,val", [
    ("USD -50.00", -50.0), ("$-50", -50.0), ("(USD 120)", -120.0), ("−42.10", -42.1), ("50.00-", -50.0),
    ("Tk. 5,000", 5000.0), ("Rs.1,500.00", 1500.0), ("5,000 Tk.", 5000.0), ("S$ 12.30", 12.3),
    ("1.000 €", 1000.0), ("INV-5", 5.0), ("Tax (10%):", 10.0),
])
def test_parse_amount_currency_words_and_signs(raw, val):
    assert parse_amount(raw) == val


def test_regional_dollar_symbols_and_textual_dates():
    from app.pipeline.normalize import detect_currency
    assert [detect_currency(t) for t in ("S$ 5", "HK$ 5", "NZ$5", "R$ 5", "US$ 5", "$5")] == \
        ["SGD", "HKD", "NZD", "BRL", "USD", "USD"]
    for s in ("05-Mar-2025", "05/Mar/25", "Mar-05-2025", "5 Mar 25", "Mar 5, 25"):
        assert parse_date_ex(s)[0] == date(2025, 3, 5), s
    assert X.dates_in("Date: 05-Mar-2025  Due: Apr-04-25", False) == {date(2025, 3, 5), date(2025, 4, 4)}
