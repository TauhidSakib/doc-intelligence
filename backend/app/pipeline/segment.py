"""Split a long multi-page document (e.g. a 1000-page batch scan) into invoice segments.

Cheap, deterministic signals per page (no LLM call per page, so it scales linearly):
  * an invoice-number label with a value  -> candidate start of a new invoice
  * the value differs from the current segment's number -> boundary
  * "continued" / "page 2 of 3" / same number repeated -> continuation
  * page with a total-like line closes the current invoice; the next page with an
    invoice header starts a new one
  * pages with no invoice signal at all (cover letters, T&Cs) are attached to the
    running segment, or kept as non-invoice pages (still searchable) if none is open
Segments are capped at MAX_SEGMENT_PAGES; anything longer is split and flagged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .normalize import norm_invoice_number

MAX_SEGMENT_PAGES = 12

_INV_NO = re.compile(
    r"(?:invoice|inv|bill|tax\s+invoice)\s*(?:no\.?|number|num|#|id)?\s*[:#.]?\s*(?:\|\s*)?([A-Z0-9][A-Z0-9/\-_.]{2,})",
    re.I)
_HEADER = re.compile(r"\b(tax\s+invoice|invoice|bill\s+no|receipt)\b", re.I)
_CONT = re.compile(r"\(continued\)|continued|page\s+([2-9]|\d{2,})\s+of\s+\d+", re.I)
_TOTAL = re.compile(r"\b(total\s+due|grand\s+total|amount\s+(?:due|payable)|balance\s+due|total)\b", re.I)
_MONEY = re.compile(r"\d[\d,.\s]*[.,]\d{2}\b")


@dataclass
class Segment:
    pages: list[int] = field(default_factory=list)   # 1-based page numbers
    invoice_hint: str | None = None
    is_invoice: bool = True
    truncated: bool = False


def page_signals(text: str) -> dict:
    m, head, pos = None, text[:3000], 0
    while (cand := _INV_NO.search(head, pos)) is not None:
        if re.search(r"\d", cand.group(1)):
            m = cand
            break
        # no digit (e.g. the title 'INVOICE' read together with the 'Invoice No:' label below
        # it): retry just after this match's start, so the real label is not skipped
        pos = cand.start() + 1
    return {
        "inv_no": norm_invoice_number(m.group(1)) if m else None,
        "header": bool(_HEADER.search(text[:1500])),
        "continued": bool(_CONT.search(text[:600])),
        "has_total": bool(_TOTAL.search(text)) and bool(_MONEY.search(text)),
        "money": len(_MONEY.findall(text)),
    }


def segment_pages(texts: list[str]) -> list[Segment]:
    segs: list[Segment] = []
    cur: Segment | None = None
    closed = False   # current segment already showed its totals block
    for i, t in enumerate(texts, start=1):
        s = page_signals(t)
        invoice_like = s["header"] or s["inv_no"] or s["money"] >= 2
        new_start = False
        if cur is None:
            new_start = bool(invoice_like)
        elif s["continued"] and not (s["inv_no"] and cur.invoice_hint and s["inv_no"] != cur.invoice_hint):
            new_start = False
        elif s["inv_no"] and cur.invoice_hint and s["inv_no"] != cur.invoice_hint:
            new_start = True
        elif s["inv_no"] and s["inv_no"] == cur.invoice_hint and len(cur.pages) < MAX_SEGMENT_PAGES:
            new_start = False   # same number repeated on the next page: a continuation page
        elif s["inv_no"] and cur.invoice_hint is None and closed:
            new_start = True
        elif s["header"] and closed and not s["continued"]:
            new_start = True
        elif len(cur.pages) >= MAX_SEGMENT_PAGES:
            new_start = True
            cur.truncated = True
        if new_start or cur is None:
            if not invoice_like and cur is None:
                segs.append(Segment([i], None, is_invoice=False))
                continue
            cur = Segment([i], s["inv_no"])
            segs.append(cur)
            closed = s["has_total"]
            continue
        cur.pages.append(i)
        if cur.invoice_hint is None and s["inv_no"]:
            cur.invoice_hint = s["inv_no"]
        closed = closed or s["has_total"]
    # a segment that never showed any money/invoice signal is not an invoice
    for sg in segs:
        if sg.is_invoice:
            joined = "\n".join(texts[p - 1] for p in sg.pages)
            sig = page_signals(joined)
            sg.is_invoice = bool(sig["inv_no"] or (sig["header"] and sig["money"] >= 1) or sig["has_total"])
    return segs
