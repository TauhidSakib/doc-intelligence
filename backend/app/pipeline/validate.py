"""Deterministic validation rules. Every rule returns explainable issues with a code,
severity and the numbers involved, so a reviewer sees *why* a record was flagged.

error   -> record goes to the manual-review queue
warning -> shown, goes to review only if confidence is also low
"""
from __future__ import annotations

from datetime import date, timedelta

REQUIRED_ERROR = ["invoice_number", "total"]
REQUIRED_WARN = ["invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "currency"]


def _issue(code, severity, field, message, **details):
    return {"code": code, "severity": severity, "field": field, "message": message, "details": details}


def validate_fields(f: dict, tol: float = 0.02, confidence: dict | None = None,
                    review_threshold: float = 0.75, today: date | None = None) -> list[dict]:
    today = today or date.today()
    out: list[dict] = []
    for k in REQUIRED_ERROR:
        if f.get(k) in (None, ""):
            out.append(_issue("MISSING_FIELD", "error", k, f"Required field '{k}' is missing"))
    for k in REQUIRED_WARN:
        if f.get(k) in (None, ""):
            out.append(_issue("MISSING_FIELD", "warning", k, f"Field '{k}' was not found"))

    sub, tax, tot = f.get("subtotal"), f.get("tax"), f.get("total")
    for k, v in (("subtotal", sub), ("tax", tax), ("total", tot)):
        if v is not None and v < 0:
            out.append(_issue("NEGATIVE_AMOUNT", "error", k, f"{k} is negative ({v:.2f}); credit notes need manual review", value=v))
    if tot is not None and tot == 0:
        out.append(_issue("ZERO_TOTAL", "warning", "total", "Total amount is zero"))

    # subtotal + tax = total
    if sub is not None and tax is not None and tot is not None:
        diff = round(sub + tax - tot, 2)
        if abs(diff) > tol:
            out.append(_issue("TOTAL_MISMATCH", "error", "total",
                              f"subtotal {sub:,.2f} + tax {tax:,.2f} = {sub + tax:,.2f}, but total is {tot:,.2f} (diff {diff:+,.2f})",
                              subtotal=sub, tax=tax, total=tot, difference=diff))
    elif sub is not None and tot is not None and tax is None and abs(sub - tot) > tol:
        out.append(_issue("TAX_MISSING_BUT_TOTAL_DIFFERS", "warning", "tax",
                          f"No tax found but total {tot:,.2f} differs from subtotal {sub:,.2f}", subtotal=sub, total=tot))

    # line items
    items = f.get("line_items") or []
    amounts = [i["amount"] for i in items if i.get("amount") is not None]
    if items:
        for n, it in enumerate(items, 1):
            q, up, a = it.get("quantity"), it.get("unit_price"), it.get("amount")
            if q is not None and up is not None and a is not None and abs(round(q * up, 2) - a) > max(tol, 0.005 * abs(a)):
                hint = ""
                details = {"line": n, "quantity": q, "unit_price": up, "amount": a}
                if up:
                    implied = a / up
                    if abs(implied - round(implied)) < 0.005 and round(implied) > 0:  # likely OCR misread of the qty
                        hint = f" — amount ÷ unit price = {round(implied):g}, so the quantity is probably {round(implied):g}"
                        details["suggested_quantity"] = round(implied)
                out.append(_issue("LINE_ITEM_MATH", "error", "line_items",
                                  f"Line {n}: {q:g} × {up:,.2f} = {q * up:,.2f}, but amount is {a:,.2f}{hint}", **details))
            if q is not None and q < 0 or (a is not None and a < 0):
                out.append(_issue("NEGATIVE_LINE_ITEM", "warning", "line_items", f"Line {n} has a negative quantity/amount", line=n))
        if amounts and len(amounts) == len(items):
            s = round(sum(amounts), 2)
            target, label = (sub, "subtotal") if sub is not None else (tot if (tax in (None, 0)) else None, "total")
            if target is not None and abs(s - target) > tol:
                out.append(_issue("LINE_ITEMS_SUM_MISMATCH", "error", "line_items",
                                  f"Line items sum to {s:,.2f} but {label} is {target:,.2f} (diff {s - target:+,.2f})",
                                  line_sum=s, expected=target, compared_to=label))
        elif amounts:
            out.append(_issue("INCOMPLETE_LINE_ITEMS", "warning", "line_items",
                              f"{len(items) - len(amounts)} line item(s) have no amount"))
    else:
        out.append(_issue("NO_LINE_ITEMS", "warning", "line_items", "No line items were extracted"))

    # tax plausibility
    if sub and tax is not None and sub > 0:
        rate = tax / sub
        if rate > 0.35:
            out.append(_issue("UNUSUAL_TAX_RATE", "warning", "tax", f"Tax rate {rate:.1%} is unusually high", rate=round(rate, 4)))

    # dates
    d = f.get("invoice_date")
    if isinstance(d, date):
        if d > today + timedelta(days=1):
            out.append(_issue("FUTURE_DATE", "warning", "invoice_date", f"Invoice date {d} is in the future"))
        if d < today - timedelta(days=365 * 7):
            out.append(_issue("OLD_DATE", "warning", "invoice_date", f"Invoice date {d} is more than 7 years old"))

    # confidence
    for k, c in (confidence or {}).items():
        if f.get(k) not in (None, "", []) and isinstance(c, dict) and c.get("score", 1) < review_threshold:
            out.append(_issue("LOW_CONFIDENCE", "warning", k, f"Low extraction confidence for {k} ({c['score']:.2f})",
                              score=c["score"]))
    return out


def needs_review(issues: list[dict], overall_conf: float | None, threshold: float) -> bool:
    if any(i["severity"] == "error" for i in issues):
        return True
    if any(i["code"] in ("UNGROUNDED_VALUE", "AMBIGUOUS_DATE", "LLM_UNAVAILABLE", "DUPLICATE_INVOICE",
                         "CROSS_CHECK_MISMATCH", "OCR_LOW_QUALITY") for i in issues):
        return True
    return overall_conf is not None and overall_conf < threshold
