"""Database schema.

documents 1─* pages            (raw text per page + how it was obtained + embedding)
documents 1─* invoices         (structured records; a 1000-page PDF yields many)
invoices  1─* validation_issues
invoices  1─* corrections      (audit trail of manual edits)
documents 1─* processing_events (processing history / observability)
"""
import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import get_settings
from .db import Base

DIM = get_settings().embed_dim


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    original_name: Mapped[str] = mapped_column(String(512))
    storage_path: Mapped[str] = mapped_column(String(1024))
    file_type: Mapped[str] = mapped_column(String(16))           # pdf | image | xlsx | xls | csv
    mime_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # exact-duplicate file detection
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    # queued | processing | completed | needs_review | failed
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0..1, for the UI
    stage: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    processing_ms: Mapped[int | None] = mapped_column(Integer)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    pages: Mapped[list["Page"]] = relationship(back_populates="document", cascade="all, delete-orphan", order_by="Page.page_no")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="document", cascade="all, delete-orphan", order_by="Invoice.page_start")
    events: Mapped[list["ProcessingEvent"]] = relationship(back_populates="document", cascade="all, delete-orphan", order_by="ProcessingEvent.created_at")


class Page(Base):
    __tablename__ = "pages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)                # 1-based; sheets use sheet index
    label: Mapped[str | None] = mapped_column(String(256))       # sheet name for spreadsheets
    text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(24))              # text_layer | tesseract | rapidocr | spreadsheet | failed
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    embedding = mapped_column(Vector(DIM), nullable=True)
    document: Mapped[Document] = relationship(back_populates="pages")


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    source_kind: Mapped[str] = mapped_column(String(16))         # document | register (spreadsheet row)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    row_ref: Mapped[str | None] = mapped_column(String(128))     # "Invoices!7" for spreadsheet rows

    invoice_number: Mapped[str | None] = mapped_column(String(128))
    invoice_number_norm: Mapped[str | None] = mapped_column(String(128), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, index=True)
    supplier_name: Mapped[str | None] = mapped_column(String(512))
    customer_name: Mapped[str | None] = mapped_column(String(512))
    currency: Mapped[str | None] = mapped_column(String(8))
    subtotal = mapped_column(Numeric(18, 2), nullable=True)
    tax = mapped_column(Numeric(18, 2), nullable=True)
    total = mapped_column(Numeric(18, 2), nullable=True, index=True)
    line_items: Mapped[list] = mapped_column(JSONB, default=list)

    field_confidence: Mapped[dict] = mapped_column(JSONB, default=dict)  # per-field 0..1 + reasons
    overall_confidence: Mapped[float | None] = mapped_column(Float)
    raw_extraction: Mapped[dict] = mapped_column(JSONB, default=dict)    # model output before normalisation
    extractor: Mapped[str | None] = mapped_column(String(128))           # e.g. ollama:qwen2.5:7b | rules | spreadsheet
    review_status: Mapped[str] = mapped_column(String(24), default="auto_approved", index=True)
    # auto_approved | needs_review | corrected | approved
    search_text: Mapped[str] = mapped_column(Text, default="")
    embedding = mapped_column(Vector(DIM), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    document: Mapped[Document] = relationship(back_populates="invoices")
    issues: Mapped[list["ValidationIssue"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")
    corrections: Mapped[list["Correction"]] = relationship(back_populates="invoice", cascade="all, delete-orphan", order_by="Correction.created_at")


class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(64), index=True)    # e.g. TOTAL_MISMATCH, MISSING_FIELD
    severity: Mapped[str] = mapped_column(String(16))            # error | warning | info
    field: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    invoice: Mapped[Invoice] = relationship(back_populates="issues")


class Correction(Base):
    __tablename__ = "corrections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(64))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    corrected_by: Mapped[str] = mapped_column(String(128), default="reviewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    invoice: Mapped[Invoice] = relationship(back_populates="corrections")


class ProcessingEvent(Base):
    __tablename__ = "processing_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))              # started | ok | warning | error
    message: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    document: Mapped[Document] = relationship(back_populates="events")


# Full-text (keyword) and vector (semantic) indexes that SQLAlchemy can't express declaratively.
EXTRA_DDL = [
    "ALTER TABLE pages ADD COLUMN IF NOT EXISTS tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', coalesce(text,''))) STORED",
    "CREATE INDEX IF NOT EXISTS ix_pages_tsv ON pages USING GIN (tsv)",
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', coalesce(search_text,''))) STORED",
    "CREATE INDEX IF NOT EXISTS ix_invoices_tsv ON invoices USING GIN (tsv)",
    "CREATE INDEX IF NOT EXISTS ix_invoices_supplier_trgm ON invoices USING GIN (supplier_name gin_trgm_ops)",
    "CREATE INDEX IF NOT EXISTS ix_invoices_emb ON invoices USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX IF NOT EXISTS ix_pages_emb ON pages USING hnsw (embedding vector_cosine_ops)",
]
