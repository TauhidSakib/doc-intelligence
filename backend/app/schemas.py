from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# corrections must be real, finite numbers (NaN/Infinity would be stored and break exports)
Money = Annotated[float, Field(allow_inf_nan=False, ge=-1e12, le=1e12)]


class LineItem(BaseModel):
    description: str | None = Field(default=None, max_length=2000)
    quantity: Money | None = None
    unit_price: Money | None = None
    amount: Money | None = None


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    severity: str
    field: str | None
    message: str
    details: dict = {}
    resolved: bool


class CorrectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    field: str
    old_value: str | None
    new_value: str | None
    corrected_by: str
    created_at: datetime


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    document_id: UUID
    source_kind: str
    page_start: int | None
    page_end: int | None
    row_ref: str | None
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    subtotal: float | None
    tax: float | None
    total: float | None
    line_items: list[LineItem] = []
    field_confidence: dict = {}
    overall_confidence: float | None
    extractor: str | None
    review_status: str
    issues: list[IssueOut] = []
    corrections: list[CorrectionOut] = []


class InvoiceBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    document_id: UUID
    source_kind: str
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    total: float | None
    overall_confidence: float | None
    review_status: str


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    stage: str
    status: str
    message: str | None
    duration_ms: int | None
    created_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    original_name: str
    file_type: str
    mime_type: str | None
    size_bytes: int
    status: str
    progress: float
    stage: str | None
    error: str | None
    page_count: int | None
    attempts: int
    processing_ms: int | None
    duplicate_of: UUID | None
    created_at: datetime
    updated_at: datetime
    invoice_count: int = 0
    issue_count: int = 0


class DocumentDetail(DocumentOut):
    invoices: list[InvoiceOut] = []
    events: list[EventOut] = []


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    page_no: int
    label: str | None
    method: str
    ocr_confidence: float | None
    text: str


class UploadResult(BaseModel):
    accepted: list[DocumentOut]
    rejected: list[dict]


class CorrectionIn(BaseModel):
    """Only the fields present are changed. Set a value to null to clear it."""
    model_config = ConfigDict(extra="forbid")
    invoice_number: str | None = Field(default=None, max_length=128)
    invoice_date: date | None = None
    supplier_name: str | None = Field(default=None, max_length=512)
    customer_name: str | None = Field(default=None, max_length=512)
    currency: str | None = Field(default=None, max_length=8)
    subtotal: Money | None = None
    tax: Money | None = None
    total: Money | None = None
    line_items: list[LineItem] | None = Field(default=None, max_length=5000)
    approve: bool = False                # mark as reviewed even if no field changed
    corrected_by: str = Field(default="reviewer", max_length=128)


class SearchHit(BaseModel):
    kind: str                            # invoice | page
    score: float
    document_id: UUID
    document_name: str
    invoice: InvoiceBrief | None = None
    page_no: int | None = None
    snippet: str | None = None


class SearchResponse(BaseModel):
    mode: str
    total: int
    hits: list[SearchHit]


class Stats(BaseModel):
    documents: dict[str, int]
    invoices: int
    needs_review: int
    open_issues: int
    issues_by_code: dict[str, int]
    avg_processing_ms: float | None
    extra: dict[str, Any] = {}
