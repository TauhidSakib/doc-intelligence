"""Search: keyword (Postgres full-text + fuzzy/ILIKE), semantic (pgvector cosine over
embeddings of invoice summaries and page text) and hybrid (Reciprocal Rank Fusion).
Structured filters (supplier, date range, amount range, currency, review status) apply
to every mode."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Float, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..llm.providers import embed
from ..models import Document, Invoice, Page
from ..schemas import InvoiceBrief, SearchHit, SearchResponse
from ..security import search_limiter

router = APIRouter(prefix="/api", tags=["search"])


def like(text: str) -> str:
    """User text inside a LIKE pattern: % and _ are literal, not wildcards."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _filters(supplier, customer, currency, status, date_from, date_to, min_total, max_total, document_id, source_kind):
    c = []
    if supplier:
        c.append(Invoice.supplier_name.ilike(like(supplier), escape="\\"))
    if customer:
        c.append(Invoice.customer_name.ilike(like(customer), escape="\\"))
    if currency:
        c.append(Invoice.currency == currency.upper())
    if status:
        c.append(Invoice.review_status == status)
    if date_from:
        c.append(Invoice.invoice_date >= date_from)
    if date_to:
        c.append(Invoice.invoice_date <= date_to)
    if min_total is not None:
        c.append(Invoice.total >= min_total)
    if max_total is not None:
        c.append(Invoice.total <= max_total)
    if document_id:
        c.append(Invoice.document_id == document_id)
    if source_kind:
        c.append(Invoice.source_kind == source_kind)
    return c


@router.get("/search", response_model=SearchResponse, dependencies=[Depends(search_limiter)])
def search(
    q: str = Query("", max_length=500),
    mode: str = Query("hybrid", pattern="^(keyword|semantic|hybrid)$"),
    scope: str = Query("all", pattern="^(all|invoices|pages)$"),
    supplier: str | None = None, customer: str | None = None, currency: str | None = None,
    status: str | None = None, date_from: date | None = None, date_to: date | None = None,
    min_total: float | None = None, max_total: float | None = None,
    document_id: uuid.UUID | None = None, source_kind: str | None = None,
    limit: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
):
    flt = _filters(supplier, customer, currency, status, date_from, date_to, min_total, max_total, document_id, source_kind)
    has_page_filters = any(x is not None for x in (supplier, customer, currency, status, date_from, date_to, min_total, max_total, source_kind))
    q = q.strip()
    ranked: dict[tuple, dict] = {}

    def add(rank_list, key_fn, weight=1.0, label=""):
        for r, item in enumerate(rank_list):
            k = key_fn(item)
            e = ranked.setdefault(k, {"item": item, "score": 0.0, "why": []})
            e["score"] += weight / (60 + r + 1)          # RRF
            e["why"].append(label)

    if not q:  # pure structured filtering
        rows = db.scalars(select(Invoice).where(and_(*flt)).order_by(Invoice.invoice_date.desc().nullslast()).limit(limit)).all()
        hits = [_inv_hit(db, i, 1.0) for i in rows]
        return SearchResponse(mode="filter", total=len(hits), hits=hits)

    if mode in ("keyword", "hybrid"):
        tsq = func.websearch_to_tsquery("simple", q)
        if scope in ("all", "invoices"):
            rank = func.ts_rank(literal_column_tsv(Invoice), tsq)
            stmt = (select(Invoice, rank.label("r")).where(
                or_(literal_column_tsv(Invoice).op("@@")(tsq),
                    Invoice.invoice_number.ilike(like(q), escape="\\"),
                    func.similarity(Invoice.supplier_name, q) > 0.35), *flt)
                .order_by(rank.desc()).limit(limit * 2))
            add([r[0] for r in db.execute(stmt).all()], lambda i: ("inv", i.id), 1.0, "keyword")
        if scope in ("all", "pages") and not has_page_filters:
            rank = func.ts_rank(literal_column_tsv(Page), tsq)
            snippet = func.ts_headline("simple", Page.text, tsq, "MaxWords=30, MinWords=10, StartSel=«, StopSel=»")
            stmt = select(Page.id, Page.document_id, Page.page_no, snippet.label("snip"), rank.label("r")).where(
                literal_column_tsv(Page).op("@@")(tsq), *( [Page.document_id == document_id] if document_id else [])
            ).order_by(rank.desc()).limit(limit * 2)
            add(db.execute(stmt).all(), lambda p: ("page", p.id), 0.7, "keyword")

    if mode in ("semantic", "hybrid"):
        qv = embed([q], kind="query")[0]
        if scope in ("all", "invoices"):
            dist = Invoice.embedding.cosine_distance(qv)
            stmt = select(Invoice).where(Invoice.embedding.is_not(None), *flt).order_by(dist).limit(limit * 2)
            add(db.scalars(stmt).all(), lambda i: ("inv", i.id), 1.0, "semantic")
        if scope in ("all", "pages") and not has_page_filters:
            dist = Page.embedding.cosine_distance(qv)
            stmt = select(Page.id, Page.document_id, Page.page_no, func.left(Page.text, 240).label("snip"),
                          cast(dist, Float).label("r")).where(
                Page.embedding.is_not(None), *([Page.document_id == document_id] if document_id else [])
            ).order_by(dist).limit(limit * 2)
            add(db.execute(stmt).all(), lambda p: ("page", p.id), 0.7, "semantic")

    top = sorted(ranked.values(), key=lambda e: -e["score"])[:limit]
    hits = []
    for e in top:
        it = e["item"]
        if isinstance(it, Invoice):
            hits.append(_inv_hit(db, it, e["score"]))
        else:
            d = db.get(Document, it.document_id)
            hits.append(SearchHit(kind="page", score=round(e["score"], 5), document_id=it.document_id,
                                  document_name=d.original_name if d else "", page_no=it.page_no,
                                  snippet=(it.snip or "")[:400]))
    return SearchResponse(mode=mode, total=len(hits), hits=hits)


def literal_column_tsv(model):
    """The generated tsvector column (created by EXTRA_DDL, not mapped on the model)."""
    from sqlalchemy import literal_column
    return literal_column(f"{model.__tablename__}.tsv")


def _inv_hit(db, i: Invoice, score: float) -> SearchHit:
    d = i.document
    return SearchHit(kind="invoice", score=round(score, 5), document_id=i.document_id,
                     document_name=d.original_name if d else "", invoice=InvoiceBrief.model_validate(i),
                     page_no=i.page_start)
