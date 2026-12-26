"""Field-level scoring shared by the benchmark and the final evaluation report."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
          "subtotal", "tax", "total", "line_items"]


def _nz(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower()) if s is not None else ""


def name_match(pred, gt) -> bool:
    p, g = _nz(pred), _nz(gt)
    if not p:
        return not g
    # gt may include the address (public dataset) -> accept name prefix
    return p == g or (len(p) >= 4 and g.startswith(p)) or SequenceMatcher(None, p, g).ratio() >= 0.9


def inv_no_match(pred, gt) -> bool:
    return _nz(pred).lstrip("0") == _nz(gt).lstrip("0") and bool(_nz(gt))


def money_match(pred, gt) -> bool:
    if gt is None:
        return pred is None
    return pred is not None and abs(float(pred) - float(gt)) < 0.011


def _f(x):
    try:
        return round(float(x), 2)
    except (TypeError, ValueError):
        return None


def items_match(pred_items, gt_items) -> bool:
    """Every line's amount must match; where the ground truth has a quantity and unit price,
    those must match too (a misread quantity is an extraction error even if the amount is right)."""
    gt = sorted(_f(i["amount"]) for i in gt_items if i.get("amount") is not None)
    alt = sorted(_f(i.get("amount_alt", i["amount"])) for i in gt_items if i.get("amount") is not None)
    pr = sorted(_f(i["amount"]) for i in pred_items or [] if i.get("amount") is not None)
    if not (pr == gt or pr == alt):
        return False
    by_amt = {}
    for i in pred_items or []:
        by_amt.setdefault(_f(i.get("amount")), []).append(i)
    for g in gt_items:
        if g.get("quantity") is None or g.get("unit_price") is None:
            continue
        cands = by_amt.get(_f(g["amount"])) or by_amt.get(_f(g.get("amount_alt", g["amount"]))) or []
        if not any(_f(c.get("quantity")) == _f(g["quantity"]) and _f(c.get("unit_price")) == _f(g["unit_price"])
                   for c in cands):
            return False
    return True


def score_invoice(pred: dict, gt: dict) -> dict[str, bool]:
    """pred: normalised fields (invoice_date as ISO string or date). Fields whose GT is
    unknown (key absent) are not scored."""
    out = {}
    if "invoice_number" in gt:
        out["invoice_number"] = inv_no_match(pred.get("invoice_number"), gt["invoice_number"])
    if "invoice_date" in gt:
        out["invoice_date"] = str(pred.get("invoice_date") or "") == str(gt["invoice_date"] or "")
    for k in ("supplier_name", "customer_name"):
        if k in gt:
            out[k] = name_match(pred.get(k), gt[k])
    if gt.get("currency") is not None or "currency" in gt and gt.get("_currency_scored"):
        out["currency"] = (pred.get("currency") or None) == gt.get("currency")
    for k in ("subtotal", "tax", "total"):
        if k in gt:
            out[k] = money_match(pred.get(k), gt[k])
    if "line_items" in gt:
        out["line_items"] = items_match(pred.get("line_items"), gt["line_items"])
    return out
