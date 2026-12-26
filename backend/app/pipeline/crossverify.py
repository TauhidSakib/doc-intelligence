"""Cross-document verification: PDF<->PDF and PDF<->Excel/CSV register.

Records are matched by normalised invoice number (INV-00123 == inv 123), then by
supplier similarity when several suppliers share a number. Each matched pair is compared
field by field with tolerances; disagreements become explainable mismatches.

Pair kinds:
  document-document : same invoice appears in two PDFs/images (re-sent, duplicate, revised)
  document-register : invoice PDF vs the accounting spreadsheet row (the classic AP 3-way check)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .normalize import norm_name

COMPARE = ["invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "total"]


@dataclass
class Rec:
    id: str
    document_id: str
    document_name: str
    source_kind: str          # document | register
    file_type: str
    key: str | None           # normalised invoice number
    fields: dict = field(default_factory=dict)


def names_similar(a, b) -> bool:
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return True  # can't contradict
    return na == nb or na in nb or nb in na or SequenceMatcher(None, na, nb).ratio() >= 0.85


def compare(a: Rec, b: Rec, tol: float = 0.02) -> list[dict]:
    diffs = []
    for k in COMPARE:
        va, vb = a.fields.get(k), b.fields.get(k)
        if va in (None, "") or vb in (None, ""):
            continue
        if k in ("subtotal", "tax", "total"):
            if abs(float(va) - float(vb)) > tol:
                diffs.append({"field": k, "a": float(va), "b": float(vb), "difference": round(float(va) - float(vb), 2)})
        elif k.endswith("_name"):
            if not names_similar(va, vb):
                diffs.append({"field": k, "a": va, "b": vb})
        elif str(va) != str(vb):
            diffs.append({"field": k, "a": str(va), "b": str(vb)})
    la, lb = a.fields.get("line_items") or [], b.fields.get("line_items") or []
    if la and lb:
        sa = round(sum(i.get("amount") or 0 for i in la), 2)
        sb = round(sum(i.get("amount") or 0 for i in lb), 2)
        if len(la) != len(lb) or abs(sa - sb) > tol:
            diffs.append({"field": "line_items", "a": f"{len(la)} items / {sa:,.2f}", "b": f"{len(lb)} items / {sb:,.2f}"})
    return diffs


def cross_verify(records: list[Rec], tol: float = 0.02) -> dict:
    groups: dict[str, list[Rec]] = {}
    for r in records:
        if r.key:
            groups.setdefault(r.key, []).append(r)
    pairs, matched_doc_ids = [], set()
    for key, rs in groups.items():
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                a, b = rs[i], rs[j]
                if a.document_id == b.document_id:
                    continue
                if not names_similar(a.fields.get("supplier_name"), b.fields.get("supplier_name")):
                    continue  # same number, different supplier -> different invoices
                if a.source_kind == "register" and b.source_kind == "register":
                    kind = "register-register"
                elif "register" in (a.source_kind, b.source_kind):
                    kind = "document-register"
                    if a.source_kind == "register":
                        a, b = b, a
                else:
                    kind = "document-document"
                diffs = compare(a, b, tol)
                pairs.append({"kind": kind, "invoice_key": key, "status": "mismatch" if diffs else "match",
                              "a": _brief(a), "b": _brief(b), "differences": diffs})
                matched_doc_ids.update([a.id, b.id])
    docs = [r for r in records if r.source_kind == "document" and r.key]
    regs = [r for r in records if r.source_kind == "register" and r.key]
    def has_partner(r: Rec, pool: list[Rec]) -> bool:
        return any(o.key == r.key and names_similar(o.fields.get("supplier_name"), r.fields.get("supplier_name"))
                   for o in pool)
    missing_in_register = [_brief(r) for r in docs if regs and not has_partner(r, regs)]
    missing_document = [_brief(r) for r in regs if not has_partner(r, docs)]
    summary = {
        "records": len(records),
        "pairs": len(pairs),
        "matches": sum(p["status"] == "match" for p in pairs),
        "mismatches": sum(p["status"] == "mismatch" for p in pairs),
        "document_document_pairs": sum(p["kind"] == "document-document" for p in pairs),
        "document_register_pairs": sum(p["kind"] == "document-register" for p in pairs),
        "documents_missing_in_register": len(missing_in_register),
        "register_rows_without_document": len(missing_document),
    }
    return {"summary": summary, "pairs": pairs, "missing_in_register": missing_in_register,
            "register_rows_without_document": missing_document}


def _brief(r: Rec) -> dict:
    return {"invoice_id": r.id, "document_id": r.document_id, "document": r.document_name,
            "source_kind": r.source_kind, "file_type": r.file_type,
            "invoice_number": r.fields.get("invoice_number"), "supplier_name": r.fields.get("supplier_name"),
            "total": r.fields.get("total")}
