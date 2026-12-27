"""Review queue, cross-verification report, dashboard stats, export."""
import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Document, Invoice, ValidationIssue
from ..pipeline.crossverify import Rec, cross_verify
from ..pipeline.service import invoice_fields
from ..schemas import InvoiceOut, Stats

router = APIRouter(prefix="/api", tags=["review"])


@router.get("/review-queue", response_model=list[InvoiceOut])
def review_queue(code: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0, le=1_000_000),
                 db: Session = Depends(get_db)):
    """Invoices flagged for manual review, lowest confidence first."""
    stmt = select(Invoice).where(Invoice.review_status == "needs_review").options(
        selectinload(Invoice.issues), selectinload(Invoice.corrections))
    if code:
        stmt = stmt.where(Invoice.issues.any(ValidationIssue.code == code))
    return db.scalars(stmt.order_by(Invoice.overall_confidence.asc().nullsfirst(), Invoice.id).limit(limit).offset(offset)).all()


@router.get("/cross-verification")
def cross_verification(kind: str | None = Query(None, pattern="^(document-document|document-register)$"),
                       db: Session = Depends(get_db)):
    """PDF<->PDF and PDF<->Excel/CSV verification across everything processed."""
    rows = db.execute(select(Invoice, Document.original_name, Document.file_type).join(Document)).all()
    recs = [Rec(str(i.id), str(i.document_id), name, i.source_kind, ft, i.invoice_number_norm, invoice_fields(i))
            for i, name, ft in rows]
    rep = cross_verify(recs)
    if kind:
        rep["pairs"] = [p for p in rep["pairs"] if p["kind"] == kind]
    return _dates(rep)


def _dates(o):
    if isinstance(o, dict):
        return {k: _dates(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_dates(v) for v in o]
    return o.isoformat() if isinstance(o, date) else o


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    by_code = dict(db.execute(select(ValidationIssue.code, func.count()).where(ValidationIssue.resolved.is_(False))
                              .group_by(ValidationIssue.code)).all())
    return Stats(
        documents={"total": sum(by_status.values()), **by_status},
        invoices=db.scalar(select(func.count(Invoice.id))) or 0,
        needs_review=db.scalar(select(func.count(Invoice.id)).where(Invoice.review_status == "needs_review")) or 0,
        open_issues=sum(by_code.values()),
        issues_by_code=by_code,
        avg_processing_ms=db.scalar(select(func.avg(Document.processing_ms)).where(Document.processing_ms.is_not(None))),
        extra={"pages": db.scalar(select(func.sum(Document.page_count))) or 0},
    )


def _cell(v):
    """Neutralise spreadsheet formula injection (OWASP): text that starts with = + - @ or a control
    char is prefixed with ' so Excel/Sheets shows it instead of executing it. Numbers pass through."""
    if isinstance(v, str) and v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


@router.get("/export/invoices.csv")
def export_csv(db: Session = Depends(get_db)):
    """Flat export for ERP / accounting import."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["invoice_id", "document", "source", "invoice_number", "invoice_date", "supplier", "customer",
                "currency", "subtotal", "tax", "total", "line_items", "confidence", "review_status"])
    for i, name in db.execute(select(Invoice, Document.original_name).join(Document)).all():
        w.writerow([_cell(x) for x in [i.id, name, i.source_kind, i.invoice_number, i.invoice_date, i.supplier_name, i.customer_name,
                    i.currency, i.subtotal, i.tax, i.total, len(i.line_items or []), i.overall_confidence, i.review_status]])
    buf.seek(0)
    # BOM: Excel otherwise reads UTF-8 as a legacy code page and garbles non-ASCII names
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=invoices.csv"})
