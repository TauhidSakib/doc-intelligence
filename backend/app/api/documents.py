import hashlib
import os
import uuid
from pathlib import Path as FsPath
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import Correction, Document, Invoice, Page, ValidationIssue
from ..pipeline.documents import page_png
from ..pipeline.filetypes import ALLOWED_EXT, UnsupportedFile, sniff
from ..pipeline.normalize import norm_invoice_number
from ..pipeline.service import (_jsonable, _search_text, clear_links, invoice_fields, refresh_document_status,
                                refresh_review_status, relink_others, run_cross_checks)
from ..pipeline.validate import needs_review, validate_fields
from ..schemas import CorrectionIn, DocumentDetail, DocumentOut, InvoiceOut, PageOut, UploadResult
from ..security import safe_filename, upload_limiter
from .search import like
from ..worker import QueueUnavailable, enqueue, is_running

router = APIRouter(prefix="/api", tags=["documents"])
settings = get_settings()


def _doc_out(db: Session, d: Document) -> DocumentOut:
    out = DocumentOut.model_validate(d)
    out.invoice_count = db.scalar(select(func.count(Invoice.id)).where(Invoice.document_id == d.id)) or 0
    out.issue_count = db.scalar(select(func.count(ValidationIssue.id)).join(Invoice)
                                .where(Invoice.document_id == d.id, ValidationIssue.resolved.is_(False),
                                       ValidationIssue.severity == "error")) or 0
    return out


SAMPLES_DIR = FsPath(__file__).resolve().parents[2] / "samples"


def _store(db: Session, name: str, data: bytes, max_bytes: int, accepted: list, rejected: list) -> None:
    """Validate, store and queue one file (shared by uploads and the sample loader)."""
    ext = os.path.splitext(name)[1].lower()
    if len(data) > max_bytes:
        rejected.append({"filename": name, "reason": f"file larger than {settings.max_upload_mb} MB"}); return
    if ext not in ALLOWED_EXT:
        rejected.append({"filename": name, "reason": f"extension '{ext}' not allowed"}); return
    try:
        ftype, mime = sniff(data, name)
    except UnsupportedFile as e:
        # still record it so the failure is visible in the UI and history
        ftype, mime = "unknown", None
        err = str(e)
    else:
        err = None
    sha = hashlib.sha256(data).hexdigest()
    doc_id = uuid.uuid4()
    path = os.path.join(settings.storage_dir, f"{doc_id}{ext}")   # never use the client name on disk
    with open(path, "wb") as out:
        out.write(data)
    dup = db.scalar(select(Document.id).where(Document.sha256 == sha).order_by(Document.created_at).limit(1))
    doc = Document(id=doc_id, original_name=name, storage_path=path, file_type=ftype, mime_type=mime,
                   size_bytes=len(data), sha256=sha, duplicate_of=dup,
                   status="failed" if err else "queued", error=f"Rejected: {err}" if err else None,
                   stage="failed" if err else "queued")
    db.add(doc)
    db.commit()
    if not err:
        _queue(db, doc)
    accepted.append(_doc_out(db, doc))


def _queue(db: Session, d: Document) -> bool:
    """Queue a job; if the broker is down, mark the document failed (it can be retried later with
    'Retry failed') instead of leaving it 'queued' forever."""
    try:
        enqueue(str(d.id))
        return True
    except QueueUnavailable as e:
        d.status, d.stage, d.error = "failed", "failed", str(e)
        db.commit()
        return False


STALE_AFTER = timedelta(minutes=15)


def _is_stuck(d: Document) -> bool:
    """A job is stuck when no live worker holds its lock: 'processing' for over 2 minutes (the
    lock heartbeat stopped, i.e. the worker died) or 'queued' for over 15 minutes."""
    if d.status not in ("queued", "processing") or is_running(str(d.id)):
        return False
    age = datetime.now(timezone.utc) - (d.updated_at or d.created_at)
    return age > (timedelta(minutes=2) if d.status == "processing" else STALE_AFTER)


@router.post("/documents/samples", response_model=UploadResult, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(upload_limiter)])
def load_samples(db: Session = Depends(get_db)):
    """Queue the bundled synthetic sample set (digital, multi-invoice, clean/medium/degraded scans,
    an invoice with a total error, an AP register and a corrupt file) so the system can be tried
    without having invoices at hand."""
    os.makedirs(settings.storage_dir, exist_ok=True)
    accepted, rejected = [], []
    for fp in sorted(SAMPLES_DIR.glob("*")):
        if fp.is_file():
            _store(db, fp.name, fp.read_bytes(), settings.max_upload_mb * 1024 * 1024, accepted, rejected)
    if not accepted and not rejected:
        raise HTTPException(404, "no sample files bundled with this build")
    return UploadResult(accepted=accepted, rejected=rejected)


@router.post("/documents", response_model=UploadResult, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(upload_limiter)])
async def upload_documents(files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Upload one or many files. Each accepted file is stored and queued for background
    processing; the response returns immediately (202) with document ids to poll."""
    if len(files) > settings.max_files_per_request:
        raise HTTPException(413, f"at most {settings.max_files_per_request} files per request")
    os.makedirs(settings.storage_dir, exist_ok=True)
    accepted, rejected = [], []
    max_bytes = settings.max_upload_mb * 1024 * 1024
    for f in files:
        name = safe_filename(f.filename or "upload")
        data = await f.read(max_bytes + 1)
        _store(db, name, data, max_bytes, accepted, rejected)
    return UploadResult(accepted=accepted, rejected=rejected)


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(status_: str | None = Query(None, alias="status"), q: str | None = None,
                   limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0, le=1_000_000),
                   db: Session = Depends(get_db)):
    stmt = select(Document).order_by(Document.created_at.desc())
    if status_:
        stmt = stmt.where(Document.status == status_)
    if q:
        stmt = stmt.where(Document.original_name.ilike(like(q), escape="\\"))
    return [_doc_out(db, d) for d in db.scalars(stmt.limit(limit).offset(offset)).all()]


@router.get("/documents/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = db.scalar(select(Document).where(Document.id == doc_id).options(
        selectinload(Document.invoices).selectinload(Invoice.issues),
        selectinload(Document.invoices).selectinload(Invoice.corrections),
        selectinload(Document.events)))
    if not d:
        raise HTTPException(404, "document not found")
    base = _doc_out(db, d)
    return DocumentDetail(**base.model_dump(), invoices=[InvoiceOut.model_validate(i) for i in d.invoices],
                          events=d.events)


@router.get("/documents/{doc_id}/status")
def get_status(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    return {"id": d.id, "status": d.status, "progress": round(d.progress, 3), "stage": d.stage,
            "error": d.error, "page_count": d.page_count, "processing_ms": d.processing_ms}


@router.get("/documents/{doc_id}/results")
def get_results(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    """Clean structured JSON for downstream systems (ERP import)."""
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    invs = db.scalars(select(Invoice).where(Invoice.document_id == doc_id).order_by(Invoice.page_start)).all()
    return {"document_id": d.id, "file": d.original_name, "status": d.status, "invoices": [
        {**{k: (v.isoformat() if isinstance(v, date) else v) for k, v in invoice_fields(i).items()},
         "id": i.id, "pages": [i.page_start, i.page_end] if i.page_start else None, "row": i.row_ref,
         "confidence": {k: v.get("score") for k, v in (i.field_confidence or {}).items()},
         "review_status": i.review_status,
         "issues": [{"code": x.code, "severity": x.severity, "field": x.field, "message": x.message}
                    for x in i.issues if not x.resolved]} for i in invs]}


@router.get("/documents/{doc_id}/pages", response_model=list[PageOut])
def get_pages(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    return db.scalars(select(Page).where(Page.document_id == doc_id).order_by(Page.page_no)).all()


@router.get("/documents/{doc_id}/pages/{page_no}/image")
def get_page_image(doc_id: uuid.UUID, page_no: int, width: int = Query(1100, ge=200, le=2000),
                   db: Session = Depends(get_db)):
    """Rendered page (PDF/scan/TIFF) for the viewer: identical in every browser, lazy-loadable."""
    d = db.get(Document, doc_id)
    if not d or d.file_type not in ("pdf", "image") or not os.path.exists(d.storage_path):
        raise HTTPException(404, "no page image")
    if page_no < 1 or (d.page_count and page_no > d.page_count):
        raise HTTPException(404, "page out of range")
    try:
        png = page_png(d.storage_path, d.file_type, page_no, max_side=width, color=True)
    except Exception:
        raise HTTPException(404, "page could not be rendered") from None
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/documents/{doc_id}/file")
def get_file(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d or not os.path.exists(d.storage_path):
        raise HTTPException(404, "file not found")
    return FileResponse(d.storage_path, media_type=d.mime_type or "application/octet-stream",
                        filename=d.original_name, content_disposition_type="inline")


@router.post("/documents/{doc_id}/reprocess", response_model=DocumentOut, status_code=202)
def reprocess(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    if d.status in ("queued", "processing") and not _is_stuck(d):
        raise HTTPException(409, "document is already queued or processing")
    if d.file_type == "unknown":
        raise HTTPException(422, "file format is unsupported; re-upload a valid file")
    d.status, d.progress, d.stage, d.error = "queued", 0.0, "queued", None
    db.commit()
    _queue(db, d)
    return _doc_out(db, d)


@router.post("/documents/reprocess-failed")
def reprocess_failed(db: Session = Depends(get_db)):
    """Re-queue every failed job (e.g. after an LLM or queue outage) and every stuck one
    (its worker died)."""
    docs = db.scalars(select(Document).where(Document.status.in_(("failed", "queued", "processing")),
                                             Document.file_type != "unknown")).all()
    docs = [d for d in docs if d.status == "failed" or _is_stuck(d)]
    for d in docs:
        d.status, d.progress, d.stage, d.error = "queued", 0.0, "queued", None
    db.commit()
    queued = [d for d in docs if _queue(db, d)]
    return {"requeued": len(queued), "ids": [str(d.id) for d in queued]}


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    relink_others(db, [i.id for i in d.invoices])
    db.delete(d)
    db.commit()
    try:
        os.remove(d.storage_path)
    except OSError:
        pass


# ------------------------------------------------------------------ invoices / corrections
@router.get("/invoices/{inv_id}", response_model=InvoiceOut)
def get_invoice(inv_id: uuid.UUID, db: Session = Depends(get_db)):
    inv = db.get(Invoice, inv_id)
    if not inv:
        raise HTTPException(404, "invoice not found")
    return inv


@router.patch("/invoices/{inv_id}", response_model=InvoiceOut)
def correct_invoice(inv_id: uuid.UUID, body: CorrectionIn, db: Session = Depends(get_db)):
    """Manual correction: changed fields are audited, the record is re-validated and
    cross-checked, and it leaves the review queue if no errors remain."""
    inv = db.get(Invoice, inv_id)
    if not inv:
        raise HTTPException(404, "invoice not found")
    changes = body.model_dump(exclude_unset=True, exclude={"approve", "corrected_by"})
    current = invoice_fields(inv)
    for k, new in changes.items():
        old = current.get(k)
        if k == "line_items":
            new = [li if isinstance(li, dict) else li.model_dump() for li in (new or [])]
        if str(old) != str(new):
            db.add(Correction(invoice_id=inv.id, field=k, old_value=None if old is None else str(old),
                              new_value=None if new is None else str(new), corrected_by=body.corrected_by))
            current[k] = new
            conf = dict(inv.field_confidence or {})
            conf[k] = {"score": 1.0, "reasons": [f"manually corrected by {body.corrected_by}"]}
            inv.field_confidence = conf
    if "currency" in changes and current.get("currency"):
        current["currency"] = str(current["currency"]).upper()
    inv.invoice_number = current["invoice_number"]
    inv.invoice_number_norm = norm_invoice_number(current["invoice_number"])
    inv.invoice_date, inv.supplier_name, inv.customer_name = current["invoice_date"], current["supplier_name"], current["customer_name"]
    inv.currency, inv.subtotal, inv.tax, inv.total = current["currency"], current["subtotal"], current["tax"], current["total"]
    inv.line_items = current["line_items"]
    inv.search_text = _search_text(current, inv.document.original_name)
    # re-validate from scratch (keeps history in corrections table); issues a reviewer dismissed
    # stay dismissed when the same check fires again
    dismissed = {(i.code, i.field) for i in inv.issues if i.resolved}
    for i in list(inv.issues):
        db.delete(i)
    resolved_mirrors = clear_links(db, [inv.id])
    db.flush()
    issues = validate_fields(current, settings.amount_tolerance)
    if inv.source_kind == "register":
        issues = [i for i in issues if i["code"] != "NO_LINE_ITEMS"]
    issues += run_cross_checks(db, inv, resolved_mirrors)
    for i in issues:
        i["resolved"] = (i["code"], i.get("field")) in dismissed
        db.add(ValidationIssue(invoice_id=inv.id, code=i["code"], severity=i["severity"], field=i.get("field"),
                               message=i["message"], details=_jsonable(i.get("details") or {}), resolved=i["resolved"]))
    open_issues = [i for i in issues if not i["resolved"]]
    blocking = needs_review(open_issues, None, 0)
    if body.approve and not any(i["severity"] == "error" for i in open_issues):
        inv.review_status = "approved"
    elif changes:
        inv.review_status = "needs_review" if blocking else "corrected"
    else:
        inv.review_status = "needs_review" if blocking else inv.review_status
    if changes:
        from ..llm.providers import embed
        inv.embedding = embed([inv.search_text])[0]
    # records whose cross-check copy pointed at this one: recompute their status too
    for oid in {k[0] for k in resolved_mirrors}:
        o = db.get(Invoice, oid)
        if o is not None:
            refresh_review_status(db, o)
    refresh_document_status(db, inv.document)
    db.commit()
    db.refresh(inv)
    return inv


@router.post("/issues/{issue_id}/resolve")
def resolve_issue(issue_id: int = Path(ge=1, le=2_147_483_647), db: Session = Depends(get_db)):
    i = db.get(ValidationIssue, issue_id)
    if not i:
        raise HTTPException(404, "issue not found")
    i.resolved = True
    refresh_review_status(db, i.invoice)
    db.commit()
    return {"id": issue_id, "resolved": True, "review_status": i.invoice.review_status}
