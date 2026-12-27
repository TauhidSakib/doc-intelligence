"""Invoice field extraction: LLM (schema-constrained) + rules + grounding + confidence.

Pipeline for one invoice segment (text of 1..n pages):
  1. LLM returns every field *verbatim as printed* (or null) under a strict JSON schema.
  2. Independent regex/keyword extractor produces its own guesses (no LLM).
  3. Each LLM value is normalised in code (amounts, dates, currency) and GROUNDED:
     it must occur in the source text (literally, or as the same number / same date).
     Ungrounded values are *removed* (set to null) and flagged -> no invented data.
  4. Per-field confidence = grounding + agreement with the rules extractor + OCR quality.
If the LLM is unavailable the rules extractor is used alone (degraded mode, flagged).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date

from ..config import get_settings
from ..llm.providers import LLMError, generate_json, llm_label, split_model
from .normalize import (
    detect_currency, norm_invoice_number, norm_name, normalize_currency, parse_amount, parse_date_ex, squash,
)

log = logging.getLogger(__name__)

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "total"]
MONEY = ("subtotal", "tax", "total")
S = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object",
    # ORDER MATTERS: constrained decoding emits keys in schema order; putting line_items before
    # the totals (= reading order) raised totals recall from ~0.1 to ~1.0 in our smoke test.
    "properties": {
        "invoice_number": S, "invoice_date": S, "supplier_name": S, "customer_name": S, "currency": S,
        "line_items": {"type": "array", "items": {"type": "object", "properties": {
            "description": S, "quantity": S, "unit_price": S, "amount": S},
            "required": ["description", "quantity", "unit_price", "amount"]}},
        "subtotal": S, "tax": S, "total": S,
    },
    "required": ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
                 "line_items", "subtotal", "tax", "total"],
}

SYSTEM_PROMPT = """You are a meticulous accounts-payable clerk extracting data from ONE invoice.
The text may come from OCR and contain noise. Return JSON matching the schema.

STRICT RULES
1. Copy every value EXACTLY as it is printed in the text (same digits, same date format, same symbols).
   Do NOT reformat, convert, calculate or translate anything.
2. If a field is not clearly printed, return null. Never guess, never compute a missing total/tax/subtotal.
3. invoice_number: the value after a label like "Invoice No", "Invoice #", "Bill No", "Inv". Not a PO, order, tax ID or phone number.
4. invoice_date: the issue/invoice date as printed (not the due date).
5. supplier_name: the company that ISSUED the invoice (seller/vendor, usually at the top). Name only, no address.
6. customer_name: the party being billed ("Bill To", "Customer", "Client", "Sold To"). Name only, no address.
7. currency: the currency symbol or code exactly as printed (e.g. "$", "€", "GBP", "BDT"), else null.
8. subtotal = net amount before tax (may be labelled "Subtotal", "Net amount", "Net worth", "Total net", "Taxable amount").
   tax = tax/VAT/GST amount, not the rate ("VAT", "Tax", "GST", "Total VAT").
   total = final amount payable ("Total", "Total due", "Amount payable", "Gross worth", "Grand total").
   In a summary table with columns like "Net worth | VAT | Gross worth", read the values from its Total row.
9. line_items: one entry per product/service row, in order; amount = the line total as printed.
   Do not include subtotal/tax/total rows as line items."""


@dataclass
class Extraction:
    fields: dict                      # normalised values (python types)
    raw: dict                         # verbatim model/rules output
    confidence: dict                  # field -> {"score": float, "reasons": [...]}
    overall: float
    extractor: str
    notes: list[dict] = field(default_factory=list)   # issues discovered during extraction


# ------------------------------------------------------------------ rules extractor
_NUM = r"[-(]?[$€£৳]?\s?\d[\d.,\s]*\d(?:\.\d{1,2})?\)?|\d"
LABELS = {
    "invoice_number": r"\b(?:invoice|inv|bill|receipt)[ \t]*(?:no\.?|number|num|#|id)?[ \t]*[:#.]?[ \t]*(?:\|[ \t]*)?((?=[A-Z0-9/\-_.]*\d)[A-Z0-9][A-Z0-9/\-_.]{2,})",
    "invoice_date": r"(?:invoice\s+date|date\s+of\s+issue|issue\s+date|bill\s+date|date)\s*[:\-;]?\s*(?:\|\s*)?([0-9]{1,4}[./\-][0-9]{1,2}[./\-][0-9]{1,4}|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4})",
    "subtotal": r"(?:sub\s*-?\s*total|net\s+(?:amount|total|worth)|total\s+net(?:\s+worth)?|amount\s+before\s+tax)\s*[:\-;]?\s*(?:\|\s*)?((?:[A-Z]{3}\s?)?" + _NUM + ")",
    "tax": r"(?:(?:vat|tax|gst|sales\s+tax)(?:\s*\(?\s*\d{1,2}(?:\.\d+)?\s*%\s*\)?)?|total\s+vat)\s*[:\-;]?\s*(?:\|\s*)?((?:[A-Z]{3}\s?)?" + _NUM + ")",
    "total": r"(?:grand\s+total|total\s+due|amount\s+(?:due|payable)|total\s+amount|balance\s+due|total\s+gross(?:\s+worth)?|^\s*total)\s*[:\-;]?\s*(?:\|\s*)?((?:[A-Z]{3}\s?)?" + _NUM + ")",
}


def rules_extract(text: str) -> dict:
    out: dict = {k: None for k in FIELDS}
    for k, pat in LABELS.items():
        flags = re.I | re.M
        ms = list(re.finditer(pat, text, flags))
        if not ms:
            continue
        if k == "invoice_number":  # first candidate that actually contains a digit
            ms = [m for m in ms if re.search(r"\d", m.group(1))]
            if not ms:
                continue
        # totals: last occurrence wins (summary block is at the bottom); others: first
        m = ms[-1] if k in MONEY else ms[0]
        out[k] = m.group(1).strip()
    out["currency"] = detect_currency(text[:4000])
    m = re.search(r"(?:bill(?:ed)?\s*to|customer|client|sold\s*to|buyer)\s*[:\-]?\s*\n?\s*([^\n]{3,80})", text, re.I)
    if m:
        out["customer_name"] = re.split(r"\s{2,}", m.group(1).strip())[0]
    first = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in first[:6]:  # supplier is usually the first non-title line
        if not re.search(r"invoice|bill|receipt|date|no\.|#|^\W*$", ln, re.I) and len(ln) > 3:
            out["supplier_name"] = re.split(r"\s{2,}", ln)[0]
            break
    out["line_items"] = []
    return out


# ------------------------------------------------------------------ grounding
_num_re = re.compile(r"\(?-?[$€£৳]?\s?\d{1,3}(?:[ ,.\u00a0]\d{3})*(?:[.,]\d{1,2})?\)?|\d+(?:[.,]\d{1,2})?")


_plain_num_re = re.compile(r"(?<![\d.,])\d+(?:[.,]\d{1,2})?(?![\d])")  # "1576,90" (no thousands sep)


def numbers_in(text: str) -> set[float]:
    vals = set()
    for rx in (_num_re, _plain_num_re):
        for m in rx.finditer(text):
            v = parse_amount(m.group(0))
            if v is not None:
                vals.add(round(abs(v), 2))
    return vals


def dates_in(text: str, prefer_mf: bool) -> set[date]:
    out = set()
    pats = [r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b", r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b",
            # \s* not \s+: OCR may drop spaces ("January10,2026", "15Feb2026")
            r"\b[A-Za-z]{3,9}\.?\s*\d{1,2}(?:st|nd|rd|th)?,?\s*\d{4}\b", r"\b\d{1,2}(?:st|nd|rd|th)?\s*[A-Za-z]{3,9}\.?,?\s*\d{4}\b",
            # "05-Mar-2025", "05/Mar/25", "Mar-05-2025"
            r"\b\d{1,2}[-/.][A-Za-z]{3,9}\.?[-/.](?:\d{4}|\d{2})\b", r"\b[A-Za-z]{3,9}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})\b"]
    for p in pats:
        for m in re.finditer(p, text):
            d, amb = parse_date_ex(m.group(0), prefer_mf)
            if d:
                out.add(d)
            if amb:
                d2, _ = parse_date_ex(m.group(0), not prefer_mf)
                if d2:
                    out.add(d2)
    return out


def invoice_number_tokens(text: str) -> list[str]:
    return re.findall(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9/\-_.]*\d[A-Za-z0-9/\-_.]*(?<![./\-_])", text)


def snap_invoice_number(value: str, text: str) -> str | None:
    """Return the printed token for this invoice number: exact token match, or the single printed token
    that the model's value is a truncated prefix of (LLMs sometimes drop a trailing digit)."""
    v = value.strip()
    if not v:
        return None
    # printed as a whole ID: not glued to letters/digits or ID joiners (/ - _) on either side.
    # '.' and ':' count as separators, so "BILL NO.INV108119" grounds "INV108119", while a
    # truncated "BILL-7" (printed "BILL-77672") does not.
    if re.search(rf"(?<![A-Za-z0-9/\-_]){re.escape(v)}(?![A-Za-z0-9/\-_])", text):
        return v
    toks = invoice_number_tokens(text)
    toks += [t.split(sep)[-1] for t in toks for sep in ".:" if sep in t]  # "NO.INV1081" -> "INV1081"
    ext = {t for t in toks if t.startswith(v) and len(t) - len(v) <= 2 and len(v) >= 4}
    return ext.pop() if len(ext) == 1 else None


def grounded(field_name: str, raw, value, text: str, sq_text: str, nums: set, dts: set) -> bool:
    if value is None:
        return True
    if field_name == "invoice_number":
        return snap_invoice_number(str(value), text) == str(value)
    if field_name in MONEY or field_name in ("quantity", "unit_price", "amount"):
        return round(abs(float(value)), 2) in nums
    if field_name == "invoice_date":
        return value in dts
    if field_name == "currency":
        return detect_currency(text) == value or value in text.upper() or squash(str(raw)) in sq_text
    if field_name in ("supplier_name", "customer_name"):
        r = squash(raw)
        if r and r in sq_text:
            return True
        toks = [t for t in norm_name(raw).split() if len(t) > 2]  # OCR may break words; token overlap
        return bool(toks) and sum(squash(t) in sq_text for t in toks) / len(toks) >= 0.8
    return bool(squash(raw)) and squash(raw) in sq_text


# ------------------------------------------------------------------ main entry
def _normalise(raw: dict, text: str, prefer_mf: bool) -> tuple[dict, list[dict]]:
    notes = []
    f: dict = {}
    f["invoice_number"] = (str(raw["invoice_number"]).strip().lstrip(":#. ") or None) if raw.get("invoice_number") else None
    d, amb = parse_date_ex(raw.get("invoice_date"), prefer_mf)
    if raw.get("invoice_date") and d is None:
        notes.append({"code": "UNPARSEABLE_DATE", "severity": "warning", "field": "invoice_date",
                      "message": f"Could not parse date '{raw.get('invoice_date')}'"})
    if amb:
        notes.append({"code": "AMBIGUOUS_DATE", "severity": "warning", "field": "invoice_date",
                      "message": f"Date '{raw.get('invoice_date')}' is ambiguous (day/month order); interpreted as {d}"})
    f["invoice_date"] = d
    f["supplier_name"] = (raw.get("supplier_name") or "").strip() or None
    f["customer_name"] = (raw.get("customer_name") or "").strip() or None
    f["currency"] = normalize_currency(raw.get("currency")) or None
    for k in MONEY:
        v = parse_amount(raw.get(k))
        if raw.get(k) not in (None, "") and v is None:
            notes.append({"code": "INVALID_NUMBER", "severity": "error", "field": k,
                          "message": f"'{raw.get(k)}' is not a valid amount"})
        f[k] = v
    items = []
    for it in raw.get("line_items") or []:
        li = {"description": (it.get("description") or "").strip() or None,
              "quantity": parse_amount(it.get("quantity")), "unit_price": parse_amount(it.get("unit_price")),
              "amount": parse_amount(it.get("amount"))}
        if li["description"] or li["amount"] is not None:
            items.append(li)
    f["line_items"] = items
    return f, notes


def _nfilled(f: dict) -> int:
    return sum(f.get(k) is not None for k in FIELDS) + sum(
        sum(v is not None for k, v in li.items() if k in ("quantity", "unit_price", "amount"))
        for li in f.get("line_items") or [])


def _arith_problems(f: dict, tol: float = 0.02) -> list[str]:
    out = []
    sub, tax, tot = f.get("subtotal"), f.get("tax"), f.get("total")
    if sub is not None and tax is not None and tot is not None and abs(sub + tax - tot) > tol:
        out.append(f"subtotal {sub} + tax {tax} != total {tot}")
    amts = [i["amount"] for i in f.get("line_items") or [] if i.get("amount") is not None]
    if amts and sub is not None and len(amts) == len(f["line_items"]) and abs(sum(amts) - sub) > tol:
        out.append(f"line item amounts sum to {round(sum(amts), 2)} but subtotal is {sub}")
    if not amts and (sub is not None or tot is not None):
        out.append("no line items were extracted although the invoice has totals")
    # quantity x unit price must equal the amount: catches misread quantities (OCR "25" -> "3")
    for n, i in enumerate(f.get("line_items") or [], 1):
        q, up, a = i.get("quantity"), i.get("unit_price"), i.get("amount")
        if None not in (q, up, a) and abs(q * up - a) > max(tol, 0.005 * abs(a)):
            out.append(f"line {n}: quantity {q} x unit price {up} = {round(q * up, 2)}, but amount is {a}")
    return out


def extract_invoice(text: str, ocr_conf: float | None = None, images: list[bytes] | None = None,
                    model: str | None = None, use_llm: bool = True) -> Extraction:
    s = get_settings()
    text = text[: s.llm_max_input_chars]
    rules_raw = rules_extract(text)
    # US-dollar documents usually print month-first; others day-first (used only for ambiguous dates)
    prefer_mf = (detect_currency(text) == "USD")
    extractor = llm_label() if not model else ":".join(split_model(model))
    notes: list[dict] = []
    user = "INVOICE TEXT:\n<<<\n" + text + "\n>>>"
    try:
        if s.llm_provider == "none" or not use_llm:
            raise LLMError("LLM disabled")
        if images:
            user = ("The invoice page image(s) are attached; the OCR text below may contain errors - "
                    "trust the image for layout and characters.\n" + user)
        raw = generate_json(SYSTEM_PROMPT, user, SCHEMA, images=images, model=model)
    except LLMError as e:
        log.warning("LLM unavailable, falling back to rules: %s", e)
        raw, extractor = dict(rules_raw), "rules"
        notes.append({"code": "LLM_UNAVAILABLE", "severity": "warning", "field": None,
                      "message": "LLM extraction unavailable; used rule-based fallback"})
    fields, n2 = _normalise(raw, text, prefer_mf)
    # validation-guided self-correction: if the totals don't reconcile, give the model ONE retry
    # with the concrete arithmetic problem; keep the retry only if it reconciles better.
    if extractor != "rules":
        probs = _arith_problems(fields)
        if probs:
            try:
                retry_user = user + "\n\nYour previous answer was:\n" + json.dumps(raw) + \
                    "\nIt has these inconsistencies: " + "; ".join(probs) + \
                    ".\nRe-read the document carefully (line-item rows, subtotal, tax and total rows) and answer again. " \
                    "Still copy values exactly as printed; if the document itself is inconsistent, keep the printed values."
                raw2 = generate_json(SYSTEM_PROMPT, retry_user, SCHEMA, images=images, model=model)
                f2, n2b = _normalise(raw2, text, prefer_mf)
                # a retry that "reconciles" by dropping a value would hide a real error: it must keep
                # every field the first pass found
                if len(_arith_problems(f2)) < len(probs) and _nfilled(f2) >= _nfilled(fields):
                    raw, fields, n2 = raw2, f2, n2b
                    notes.append({"code": "SELF_CORRECTED", "severity": "info", "field": None,
                                  "message": "Initial extraction did not reconcile (" + "; ".join(probs) +
                                             "); a validation-guided second pass fixed it"})
            except LLMError:
                pass
    notes += n2
    rules, _ = _normalise(rules_raw, text, prefer_mf)

    sq_text, nums, dts = squash(text), numbers_in(text), dates_in(text, prefer_mf)
    if fields.get("invoice_number"):
        snapped = snap_invoice_number(fields["invoice_number"], text)
        if snapped and snapped != fields["invoice_number"]:
            notes.append({"code": "VALUE_REPAIRED", "severity": "info", "field": "invoice_number",
                          "message": f"Model returned '{fields['invoice_number']}', a truncated copy of the printed "
                                     f"'{snapped}'; the printed value was used"})
            fields["invoice_number"] = snapped
    if ocr_conf is None:
        ocr_conf = 100.0
    conf: dict = {}
    for k in FIELDS:
        v = fields.get(k)
        if v is None:
            conf[k] = {"score": 0.0, "reasons": ["not found"]}
            continue
        reasons = []
        g = grounded(k, raw.get(k), v, text, sq_text, nums, dts)
        if not g:
            notes.append({"code": "UNGROUNDED_VALUE", "severity": "warning", "field": k,
                          "message": f"Extracted {k} '{raw.get(k)}' not found in document text; removed to avoid inventing data",
                          "details": {"rejected_value": str(raw.get(k))}})
            fields[k] = None
            conf[k] = {"score": 0.0, "reasons": ["rejected: not grounded in source text"]}
            continue
        score = 0.6
        reasons.append("grounded in text")
        rv = rules.get(k)
        if k.endswith("_name"):
            # the rule-based name heuristic is weak (layout-dependent); a grounded name is strong evidence
            # on its own, so a missing/disagreeing heuristic must not push a correct name into review.
            score = 0.85
            if rv is not None and (norm_name(rv) == norm_name(v) or norm_name(v) in norm_name(rv)):
                score = 1.0; reasons.append("matches rule-based extractor")
            score *= 0.75 + 0.25 * min(ocr_conf, 100) / 100
            if extractor == "rules":
                score = min(score, 0.6)
            conf[k] = {"score": round(min(score, 1.0), 3), "reasons": reasons}
            continue
        if rv is not None:
            same = (abs(rv - v) < 0.011) if k in MONEY else \
                (norm_invoice_number(rv) == norm_invoice_number(v)) if k == "invoice_number" else \
                (norm_name(rv) == norm_name(v) or norm_name(v) in norm_name(rv)) if k.endswith("_name") else rv == v
            if same:
                score += 0.4; reasons.append("matches rule-based extractor")
            else:
                score += 0.1; reasons.append("disagrees with rule-based extractor")
        else:
            score += 0.25; reasons.append("no independent rule-based confirmation")
        score *= 0.75 + 0.25 * min(ocr_conf, 100) / 100
        if ocr_conf < 100:
            reasons.append(f"OCR confidence {ocr_conf:.0f}")
        if extractor == "rules":
            score = min(score, 0.6)
        conf[k] = {"score": round(min(score, 1.0), 3), "reasons": reasons}
    # line items: keep only items whose amount is grounded
    kept, dropped = [], 0
    for li in fields["line_items"]:
        if li["amount"] is not None and round(abs(li["amount"]), 2) not in nums:
            dropped += 1
            li["amount"] = None
        kept.append(li)
    fields["line_items"] = kept
    # Subtotal missing (e.g. a "Net worth | VAT | Gross worth" summary table the model did not map):
    # use total - tax, but ONLY if that exact amount is printed in the document.
    if fields.get("subtotal") is None and fields.get("total") is not None and fields.get("tax") is not None:
        cand = round(fields["total"] - fields["tax"], 2)
        if cand > 0 and cand in nums:
            fields["subtotal"] = cand
            conf["subtotal"] = {"score": 0.8, "reasons": ["derived as total - tax", "derived value is printed in the document"]}
            notes.append({"code": "DERIVED_VALUE", "severity": "info", "field": "subtotal",
                          "message": f"Subtotal not labelled; total - tax = {cand:.2f}, which is printed in the document"})
    # Recover unreadable line amounts from printed qty x unit price, but ONLY if the result makes the
    # line items add up exactly to the printed subtotal (independent verification).
    # A printed amount that disagrees with quantity x unit price is replaced only on OCR text (where it is
    # probably a misread); on a digital text layer it is exactly what is printed, i.e. a real document
    # error that must be flagged, never silently "fixed".
    digital = ocr_conf >= 100
    missing = [li for li in kept if li["quantity"] is not None and li["unit_price"] is not None
               and round(abs(li["unit_price"]), 2) in nums
               and (li["amount"] is None or (not digital and abs(li["quantity"] * li["unit_price"] - li["amount"]) > 0.02))]
    replaced_printed = sum(li["amount"] is not None for li in missing)
    sub = fields.get("subtotal")
    if missing and sub is not None:
        derived = {id(li): round(li["quantity"] * li["unit_price"], 2) for li in missing}
        total_items = sum(derived.get(id(li), li["amount"] or 0) for li in kept)
        if all(li["amount"] is not None or id(li) in derived for li in kept) and abs(total_items - sub) <= 0.02:
            for li in missing:
                li["amount"] = derived[id(li)]
                li["derived"] = True
            dropped = max(0, dropped - len(missing))
            notes.append({"code": "DERIVED_VALUE", "severity": "warning" if replaced_printed else "info",
                          "field": "line_items",
                          "message": f"{len(missing)} unreadable/misread line amount(s) recomputed as quantity × unit price; "
                                     f"verified: line items now sum exactly to the printed subtotal {sub:,.2f}"})
    # Quantity unreadable (OCR turns a lone "1" into "T", "I" or "|"): amount / unit price, both printed,
    # gives it exactly. Only whole numbers are accepted, and the value is marked as derived.
    qfix = 0
    for li in kept:
        if li["quantity"] is None and li["unit_price"] and li["amount"] is not None \
                and round(abs(li["unit_price"]), 2) in nums and round(abs(li["amount"]), 2) in nums:
            r = li["amount"] / li["unit_price"]
            if 1 <= round(r) <= 100000 and abs(r - round(r)) < 0.0005:
                li["quantity"] = float(round(r))
                li["derived"] = True
                qfix += 1
    if qfix:
        notes.append({"code": "DERIVED_VALUE", "severity": "info", "field": "line_items",
                      "message": f"{qfix} unreadable quantit{'y' if qfix == 1 else 'ies'} recomputed as amount ÷ unit price "
                                 "(both printed; whole numbers only)"})
    if dropped:
        notes.append({"code": "UNGROUNDED_VALUE", "severity": "warning", "field": "line_items",
                      "message": f"{dropped} line-item amount(s) not found in text were removed"})
    conf["line_items"] = {"score": round(0.8 * (1 - dropped / max(len(kept), 1)), 3) if kept else 0.0,
                          "reasons": [f"{len(kept)} items"]}
    key = ["invoice_number", "invoice_date", "supplier_name", "total"]
    overall = round(sum(conf[k]["score"] for k in key) / len(key), 3)
    return Extraction(fields, raw, conf, overall, extractor, notes)
