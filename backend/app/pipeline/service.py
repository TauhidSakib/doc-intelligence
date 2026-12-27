"""Document processing orchestrator (runs inside the background worker).

process_document(id):
  load -> pages (text layer / OCR cascade, parallel) -> persist pages
       -> segment into invoices -> extract (bounded LLM concurrency) -> validate
       -> duplicate + cross-document checks -> embeddings -> status
Every stage writes a ProcessingEvent (history) and updates progress for the UI.
A failure in one segment never fails the whole document; a failure of the whole
document marks it 'failed' with the error, and it can be re-queued via the API.
"""
from __future__ import annotations

import logging
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_scope
from ..llm.providers import embed
from ..models import Document, Invoice, Page, ProcessingEvent, ValidationIssue
from .crossverify import Rec, compare, names_similar
from .documents import CorruptDocument, PageText, image_pages, page_png, pdf_pages, reocr_page_strong
from .extract import _arith_problems, extract_invoice
from .normalize import norm_invoice_number
from .segment import segment_pages
from .spreadsheets import SpreadsheetError, parse_spreadsheet
from .validate import needs_review, validate_fields

log = logging.getLogger(__name__)
settings = get_settings()


class Stage:
    def __init__(self, db: Session, doc: Document, name: str, progress: float | None = None):
        self.db, self.doc, self.name, self.progress = db, doc, name, progress

    def __enter__(self):
        self.t = time.perf_counter()
        self.doc.stage = self.name
        if self.progress is not None:
            self.doc.progress = self.progress
        self.db.commit()
        return self

    def __exit__(self, et, ev, tb):
        ms = int((time.perf_counter() - self.t) * 1000)
        if et is not None:
            self.db.rollback()   # a failed flush leaves the session unusable until rolled back
        try:
            self.db.add(ProcessingEvent(document_id=self.doc.id, stage=self.name, status="error" if et else "ok",
                                        message=str(ev)[:1000] if ev else None, duration_ms=ms))
            self.db.commit()
        except Exception:
            if et is None:
                raise
            self.db.rollback()   # never mask the original error with a bookkeeping error
        return False


class JobTimeout(RuntimeError):
    pass


class DocumentGone(RuntimeError):
    """The document was deleted while it was being processed."""


def _check_deadline(t0: float) -> None:
    from ..worker import JOB_DEADLINE
    if time.perf_counter() - t0 > JOB_DEADLINE:
        raise JobTimeout(f"processing stopped after {JOB_DEADLINE // 60} minutes (time limit); "
                         "split the file or use a faster model, then reprocess")


def _window(text: str, limit: int) -> str:
    """Long segments: keep the head (header, items) and the tail (totals block)."""
    if len(text) <= limit:
        return text
    head = int(limit * 0.6)
    return text[:head] + "\n...[middle pages omitted]...\n" + text[-(limit - head):]


def _search_text(f: dict, doc_name: str) -> str:
    items = "; ".join(str(i.get("description") or "") for i in f.get("line_items") or [])
    parts = [f"Invoice {f.get('invoice_number') or ''}", f"from {f.get('supplier_name') or ''}",
             f"to {f.get('customer_name') or ''}", f"date {f.get('invoice_date') or ''}",
             f"total {f.get('total') or ''} {f.get('currency') or ''}", f"items: {items}", f"file {doc_name}"]
    return " | ".join(parts)


def _set_fields(inv: Invoice, f: dict):
    inv.invoice_number = f.get("invoice_number")
    inv.invoice_number_norm = norm_invoice_number(f.get("invoice_number"))
    inv.invoice_date = f.get("invoice_date") if isinstance(f.get("invoice_date"), date) else None
    inv.supplier_name = f.get("supplier_name")
    inv.customer_name = f.get("customer_name")
    inv.currency = f.get("currency")
    inv.subtotal, inv.tax, inv.total = f.get("subtotal"), f.get("tax"), f.get("total")
    inv.line_items = f.get("line_items") or []


def invoice_fields(inv: Invoice) -> dict:
    return {"invoice_number": inv.invoice_number, "invoice_date": inv.invoice_date,
            "supplier_name": inv.supplier_name, "customer_name": inv.customer_name, "currency": inv.currency,
            "subtotal": float(inv.subtotal) if inv.subtotal is not None else None,
            "tax": float(inv.tax) if inv.tax is not None else None,
            "total": float(inv.total) if inv.total is not None else None,
            "line_items": inv.line_items or []}


# ------------------------------------------------------------------ checks across documents
LINK_CODES = ("CROSS_CHECK_MISMATCH", "DUPLICATE_INVOICE")


def clear_links(db: Session, invoice_ids) -> dict:
    """Remove the issues on OTHER invoices that point at these invoices (mirrored mismatches and
    duplicate flags). Call before an invoice is re-validated, reprocessed or deleted, so stale
    copies never pile up. Returns {(other_invoice_id, code, field): resolved} for the removed rows,
    so a re-created issue keeps a reviewer's "dismissed" decision."""
    ids = [str(i) for i in invoice_ids]
    if not ids:
        return {}
    rows = db.scalars(select(ValidationIssue).where(
        ValidationIssue.code.in_(LINK_CODES),
        ValidationIssue.details["other_invoice_id"].astext.in_(ids),
        ValidationIssue.invoice_id.notin_([uuid.UUID(i) for i in ids]))).all()
    removed = {}
    for r in rows:
        removed[(r.invoice_id, r.code, r.field)] = removed.get((r.invoice_id, r.code, r.field), False) or bool(r.resolved)
        db.delete(r)
    db.flush()
    return removed


def relink_others(db: Session, invoice_ids) -> None:
    """Before invoices are deleted/replaced: drop the issues they caused on other invoices and
    recompute those invoices' status."""
    removed = clear_links(db, invoice_ids)
    for oid in {k[0] for k in removed}:
        o = db.get(Invoice, oid)
        if o is not None:
            refresh_review_status(db, o)


def refresh_review_status(db: Session, inv: Invoice) -> None:
    """Recompute an invoice's review status from its unresolved issues (after issues on it were
    added, removed or dismissed), then its document's status."""
    db.flush()
    db.refresh(inv, ["issues"])
    open_ = [{"code": i.code, "severity": i.severity} for i in inv.issues if not i.resolved]
    human = inv.review_status in ("approved", "corrected") or bool(inv.corrections)
    blocking = needs_review(open_, None if human else inv.overall_confidence, settings.review_confidence_threshold)
    if blocking and inv.review_status != "approved":
        inv.review_status = "needs_review"
    elif not blocking and inv.review_status == "needs_review":
        inv.review_status = "corrected" if inv.corrections else "auto_approved"
    refresh_document_status(db, inv.document)


def refresh_document_status(db: Session, doc: Document | None) -> None:
    if doc is None or doc.status not in ("needs_review", "completed"):
        return
    db.flush()
    open_ = db.scalar(select(func.count(Invoice.id)).where(Invoice.document_id == doc.id,
                                                           Invoice.review_status == "needs_review"))
    doc.status = "needs_review" if open_ else "completed"


def run_cross_checks(db: Session, inv: Invoice, resolved_mirrors: dict | None = None) -> list[dict]:
    """Duplicate detection + cross-document field comparison for one invoice.
    Adds issues to *both* sides of a mismatching pair (the other side's copy is refreshed, never
    duplicated; resolved_mirrors keeps a copy dismissed if it was dismissed before)."""
    if not inv.invoice_number_norm:
        return []
    others = db.scalars(select(Invoice).where(Invoice.invoice_number_norm == inv.invoice_number_norm,
                                              Invoice.document_id != inv.document_id)).all()
    found = []
    for o in others:
        if not names_similar(inv.supplier_name, o.supplier_name):
            continue
        a = Rec(str(inv.id), str(inv.document_id), "", inv.source_kind, "", inv.invoice_number_norm, invoice_fields(inv))
        b = Rec(str(o.id), str(o.document_id), "", o.source_kind, "", o.invoice_number_norm, invoice_fields(o))
        diffs = compare(a, b, settings.amount_tolerance)
        other_name = o.document.original_name if o.document else str(o.document_id)
        this_name = inv.document.original_name if inv.document else str(inv.document_id)
        if inv.source_kind == "document" and o.source_kind == "document":
            found.append({"code": "DUPLICATE_INVOICE", "severity": "error", "field": "invoice_number",
                          "message": f"Invoice {inv.invoice_number} from this supplier was already received in '{other_name}'"
                                     + (" with DIFFERENT values" if diffs else " (identical values)"),
                          "details": {"other_invoice_id": str(o.id), "other_document": other_name, "differences": diffs}})
        if diffs:
            kind = "PDF↔Excel" if "register" in (inv.source_kind, o.source_kind) else "PDF↔PDF"
            msg = "; ".join(f"{d['field']}: {d['a']} vs {d['b']}" for d in diffs)
            found.append({"code": "CROSS_CHECK_MISMATCH", "severity": "error", "field": diffs[0]["field"],
                          "message": f"{kind} mismatch with '{other_name}': {msg}",
                          "details": {"other_invoice_id": str(o.id), "other_document": other_name, "differences": diffs}})
            # mirror onto the other record so both show up in the review queue (one copy per pair)
            exists = db.scalar(select(ValidationIssue.id).where(
                ValidationIssue.invoice_id == o.id, ValidationIssue.code == "CROSS_CHECK_MISMATCH",
                ValidationIssue.details["other_invoice_id"].astext == str(inv.id)).limit(1))
            if not exists:
                was_resolved = bool((resolved_mirrors or {}).get((o.id, "CROSS_CHECK_MISMATCH", diffs[0]["field"])))
                db.add(ValidationIssue(invoice_id=o.id, code="CROSS_CHECK_MISMATCH", severity="error", field=diffs[0]["field"],
                                       message=f"{kind} mismatch with '{this_name}': {msg}", resolved=was_resolved,
                                       details={"other_invoice_id": str(inv.id), "other_document": this_name,
                                                "differences": _jsonable(diffs)}))
                if not was_resolved and o.review_status in ("auto_approved", "corrected"):
                    o.review_status = "needs_review"
                    refresh_document_status(db, o.document)
    return found


def _store_invoice(db: Session, doc: Document, f: dict, issues: list[dict], conf: dict, overall: float | None,
                   raw: dict, extractor: str, source_kind: str, page_start=None, page_end=None, row_ref=None) -> Invoice:
    inv = Invoice(document_id=doc.id, source_kind=source_kind, page_start=page_start, page_end=page_end,
                  row_ref=row_ref, field_confidence=conf, overall_confidence=overall,
                  raw_extraction=_jsonable(raw), extractor=extractor)
    _set_fields(inv, f)
    inv.search_text = _search_text(f, doc.original_name)
    db.add(inv)
    db.flush()
    inv.document = doc
    issues = issues + run_cross_checks(db, inv)
    for i in issues:
        db.add(ValidationIssue(invoice_id=inv.id, code=i["code"], severity=i["severity"], field=i.get("field"),
                               message=i["message"], details=_jsonable(i.get("details") or {})))
    inv.review_status = "needs_review" if needs_review(issues, overall, settings.review_confidence_threshold) else "auto_approved"
    return inv


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, date):
        return o.isoformat()
    return o


# ------------------------------------------------------------------ main entry
def process_document(document_id: str) -> str:
    t0 = time.perf_counter()
    with session_scope() as db:
        doc = db.get(Document, uuid.UUID(document_id))
        if doc is None:
            return "missing"
        doc.status, doc.error, doc.progress, doc.attempts = "processing", None, 0.02, doc.attempts + 1
        # idempotent re-processing: wipe previous results (and the issues they caused on other records)
        relink_others(db, db.scalars(select(Invoice.id).where(Invoice.document_id == doc.id)).all())
        db.execute(delete(Invoice).where(Invoice.document_id == doc.id))
        db.execute(delete(Page).where(Page.document_id == doc.id))
        db.commit()
        try:
            if doc.file_type in ("xlsx", "xls", "csv"):
                _process_spreadsheet(db, doc)
            else:
                _process_paged(db, doc, t0)
            with Stage(db, doc, "embeddings", 0.95):
                _embed(db, doc)
            invs = db.scalars(select(Invoice).where(Invoice.document_id == doc.id)).all()
            doc.status = "needs_review" if any(i.review_status == "needs_review" for i in invs) else "completed"
            doc.progress, doc.stage = 1.0, "done"
        except (CorruptDocument, SpreadsheetError) as e:
            db.rollback()
            doc = db.get(Document, uuid.UUID(document_id))
            if doc is None:
                return "missing"
            doc.status, doc.error, doc.stage = "failed", f"Corrupted or unreadable file: {e}", "failed"
            db.add(ProcessingEvent(document_id=doc.id, stage="load", status="error", message=str(e)[:1000]))
        except Exception as e:  # unexpected: keep the traceback for the processing history
            db.rollback()
            doc = db.get(Document, uuid.UUID(document_id))
            if doc is None:   # deleted by the user while it was processing: nothing left to do
                log.info("document %s was deleted during processing; job stopped", document_id)
                return "missing"
            root = e
            while root.__cause__ is not None or (root.__context__ is not None and not root.__suppress_context__):
                root = root.__cause__ or root.__context__
            if not isinstance(e, JobTimeout):
                log.exception("processing failed for %s", document_id)
            doc.status, doc.stage = "failed", "failed"
            doc.error = str(e) if isinstance(e, JobTimeout) else f"{type(root).__name__}: {root}"[:2000]
            db.add(ProcessingEvent(document_id=doc.id, stage="pipeline", status="error",
                                   message=traceback.format_exc()[-2000:]))
        doc.processing_ms = int((time.perf_counter() - t0) * 1000)
        try:
            db.flush()
        except Exception:   # e.g. deleted between the last check and now
            db.rollback()
            return "missing"
        return doc.status


def _process_paged(db: Session, doc: Document, t0: float | None = None):
    t0 = t0 if t0 is not None else time.perf_counter()

    def prog(done, total):
        _check_deadline(t0)
        doc.progress = 0.05 + 0.55 * done / max(total, 1)
        doc.stage = f"reading pages {done}/{total}"
        db.commit()

    with Stage(db, doc, "text extraction / OCR", 0.05):
        if doc.file_type == "pdf":
            pages: list[PageText] = pdf_pages(doc.storage_path, settings.ocr_dpi, settings.ocr_conf_threshold,
                                              settings.ocr_min_words, settings.page_workers, prog)
        else:
            pages = image_pages(doc.storage_path, settings.ocr_conf_threshold, settings.ocr_min_words)
        doc.page_count = len(pages)
        db.add_all([Page(document_id=doc.id, page_no=p.page_no, text=p.text, method=p.method,
                         ocr_confidence=p.confidence) for p in pages])
        failed = [p.page_no for p in pages if p.method == "failed"]
        if failed:
            db.add(ProcessingEvent(document_id=doc.id, stage="ocr", status="warning",
                                   message=f"{len(failed)} page(s) could not be read: {failed[:20]}"))
        if all(not p.text.strip() for p in pages):
            raise CorruptDocument("no readable text found on any page (blank or unreadable scan)")
        db.commit()

    with Stage(db, doc, "segmentation", 0.62):
        segs = segment_pages([p.text for p in pages])
        inv_segs = [s for s in segs if s.is_invoice]
        if not inv_segs:  # e.g. a single page with unusual wording: still try
            inv_segs = segs[:1] if len(pages) <= 3 else []
        db.add(ProcessingEvent(document_id=doc.id, stage="segmentation", status="ok",
                               message=f"{len(pages)} pages -> {len(inv_segs)} invoice segment(s), "
                                       f"{sum(not s.is_invoice for s in segs)} non-invoice segment(s)"))

    by_no = {p.page_no: p for p in pages}

    def seg_text(seg, pages_map):
        return "\n\n".join(f"--- page {n} ---\n{pages_map[n].text}" if len(seg.pages) > 1 else pages_map[n].text
                           for n in seg.pages)

    def _filled(e) -> int:
        return sum(e.fields.get(k) is not None for k in
                   ("invoice_number", "invoice_date", "supplier_name", "subtotal", "tax", "total"))

    def work(seg):
        try:
            return _work(seg)
        except JobTimeout:
            raise
        except Exception:  # one bad segment must never fail the whole document
            log.exception("extraction failed for pages %s; falling back to rules", seg.pages)
            confs = [by_no[n].confidence for n in seg.pages if by_no[n].confidence is not None]
            conf = min(confs) if confs else None
            ext = extract_invoice(_window(seg_text(seg, by_no), settings.llm_max_input_chars), conf, use_llm=False)
            return seg, ext, conf, {}

    def _work(seg):
        _check_deadline(t0)
        confs = [by_no[n].confidence for n in seg.pages if by_no[n].confidence is not None]
        conf = min(confs) if confs else None
        ext = extract_invoice(_window(seg_text(seg, by_no), settings.llm_max_input_chars), conf)
        replaced = {}
        # validation-triggered OCR escalation: numbers don't reconcile and Tesseract read the page(s)
        probs = _arith_problems(ext.fields)
        tess = [n for n in seg.pages if by_no[n].method == "tesseract"]
        if probs and tess and len(tess) <= 3:
            try:
                alt = dict(by_no)
                for n in tess:
                    alt[n] = reocr_page_strong(doc.storage_path, doc.file_type, n, settings.ocr_dpi)
                aconf = min(alt[n].confidence or 0 for n in seg.pages)
                ext2 = extract_invoice(_window(seg_text(seg, alt), settings.llm_max_input_chars), aconf)
                # "fewer problems" alone is not enough: a re-read that loses the totals has nothing
                # left to reconcile, so it must also keep at least as many fields
                if len(_arith_problems(ext2.fields)) < len(probs) and _filled(ext2) >= _filled(ext):
                    ext2.notes.append({"code": "OCR_ESCALATED", "severity": "info", "field": None,
                                       "message": "Totals did not reconcile with the fast OCR (" + "; ".join(probs) +
                                                  "); page re-read with the robust OCR engine fixed it"})
                    ext, conf = ext2, aconf
                    replaced = {n: alt[n] for n in tess}
            except Exception as e:  # escalation is best-effort
                log.warning("OCR escalation failed: %s", e)
        # vision-language fallback for hard scans (page image + OCR text); grounding still applies
        ocr_pages = [n for n in seg.pages if by_no[n].method in ("tesseract", "rapidocr")]
        if settings.vision_model and ocr_pages and len(seg.pages) <= 2 and \
                ((conf is not None and conf < settings.vision_ocr_conf_threshold) or _arith_problems(ext.fields)):
            try:
                imgs = [page_png(doc.storage_path, doc.file_type, n) for n in seg.pages]
                cur_text = seg_text(seg, {**by_no, **replaced})
                ext3 = extract_invoice(_window(cur_text, settings.llm_max_input_chars), conf, images=imgs,
                                       model=settings.vision_model)
                if not any(n["code"] == "LLM_UNAVAILABLE" for n in ext3.notes):
                    p_old, p_new = len(_arith_problems(ext.fields)), len(_arith_problems(ext3.fields))
                    # never accept a re-read that "reconciles" by losing values (would hide a real error)
                    if (p_new < p_old and _filled(ext3) >= _filled(ext)) or (p_new == p_old and _filled(ext3) > _filled(ext)):
                        ext3.notes.append({"code": "VISION_FALLBACK", "severity": "info", "field": None,
                                           "message": f"Low-quality scan: re-read with vision model {settings.vision_model} "
                                                      "(page image + OCR text), which gave a more complete/consistent result"})
                        ext = ext3
            except Exception as e:
                log.warning("vision fallback failed: %s", e)
        return seg, ext, conf, replaced

    with Stage(db, doc, "AI extraction + validation", 0.65):
        done = 0
        with ThreadPoolExecutor(max_workers=max(1, settings.llm_max_concurrency)) as ex:
            for seg, ext, conf, replaced in ex.map(work, inv_segs):
                for n, pt in replaced.items():  # keep the better OCR text for search / display
                    row = db.scalar(select(Page).where(Page.document_id == doc.id, Page.page_no == n))
                    if row:
                        row.text, row.method, row.ocr_confidence = pt.text, pt.method, pt.confidence
                issues = list(ext.notes)
                issues += validate_fields(ext.fields, settings.amount_tolerance, ext.confidence,
                                          settings.review_confidence_threshold)
                if conf is not None and conf < 60:
                    issues.append({"code": "OCR_LOW_QUALITY", "severity": "warning", "field": None,
                                   "message": f"Poor scan quality (OCR confidence {conf:.0f}); please verify values"})
                if seg.truncated:
                    issues.append({"code": "SEGMENT_TRUNCATED", "severity": "warning", "field": None,
                                   "message": "Very long invoice segment was split; check page boundaries"})
                _store_invoice(db, doc, ext.fields, issues, ext.confidence, ext.overall, ext.raw, ext.extractor,
                               "document", seg.pages[0], seg.pages[-1])
                done += 1
                doc.progress = 0.65 + 0.28 * done / max(len(inv_segs), 1)
                doc.stage = f"extracting invoices {done}/{len(inv_segs)}"
                db.commit()


def _process_spreadsheet(db: Session, doc: Document):
    with Stage(db, doc, "spreadsheet parsing", 0.1):
        with open(doc.storage_path, "rb") as fh:
            sheets = parse_spreadsheet(fh.read(), doc.file_type)
        doc.page_count = len(sheets)
        db.add_all([Page(document_id=doc.id, page_no=s.index, label=s.name, text=s.text, method="spreadsheet")
                    for s in sheets])
        db.add(ProcessingEvent(document_id=doc.id, stage="spreadsheet", status="ok",
                               message="; ".join(f"sheet '{s.name}': {s.kind}, {len(s.records)} invoice rows, "
                                                 f"columns mapped {s.mapping}" for s in sheets)))
        db.commit()
    with Stage(db, doc, "validation", 0.5):
        for s in sheets:
            for rec in s.records:
                f = {k: rec.get(k) for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name",
                                             "currency", "subtotal", "tax", "total", "line_items")}
                conf = {k: {"score": 1.0, "reasons": [f"spreadsheet column '{s.mapping.get(k)}'"]}
                        for k in f if f[k] not in (None, "", []) and k != "line_items"}
                issues = [i for i in validate_fields(f, settings.amount_tolerance)
                          if not (i["code"] in ("NO_LINE_ITEMS",) or
                                  (i["code"] == "MISSING_FIELD" and i["field"] not in s.mapping))]
                _store_invoice(db, doc, f, issues, conf, 1.0, {k: str(v) for k, v in rec.items()}, "spreadsheet",
                               "register", row_ref=rec.get("_row_ref"))
        db.commit()


def _embed(db: Session, doc: Document):
    invs = db.scalars(select(Invoice).where(Invoice.document_id == doc.id)).all()
    pages = db.scalars(select(Page).where(Page.document_id == doc.id)).all()
    B = 32
    for i in range(0, len(invs), B):
        chunk = invs[i:i + B]
        for inv, v in zip(chunk, embed([x.search_text for x in chunk]), strict=True):
            inv.embedding = v
    for i in range(0, len(pages), B):
        chunk = pages[i:i + B]
        for p, v in zip(chunk, embed([f"{doc.original_name} p{x.page_no}: {x.text[:3000]}" for x in chunk]), strict=True):
            p.embedding = v
    db.commit()
