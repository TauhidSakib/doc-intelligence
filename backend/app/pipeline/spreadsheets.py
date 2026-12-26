"""Spreadsheet (XLSX / XLS / CSV) parsing.

Spreadsheets are already structured, so we *don't* send them to an LLM:
column headers are mapped to canonical invoice fields with a synonym table + fuzzy
matching. This is deterministic, instant, and cannot hallucinate. Every sheet is also
rendered to text so it is keyword/semantically searchable.

Handles: multiple sheets, header row not on row 1, ';' / '\t' / '|' delimiters,
European decimals (1.234,56), currency symbols in cells, Excel serial dates,
a separate line-items sheet joined by invoice number.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from difflib import get_close_matches

import pandas as pd

from .normalize import norm_invoice_number, parse_amount, parse_date

SYNONYMS: dict[str, list[str]] = {
    "invoice_number": ["invoice no", "invoice number", "invoice #", "inv #", "inv no", "invoice id", "bill no",
                       "document no", "doc no", "reference", "invoice", "inv"],
    "invoice_date": ["invoice date", "date", "issue date", "bill date", "document date", "inv date"],
    "supplier_name": ["vendor", "supplier", "supplier name", "vendor name", "seller", "payee", "from", "company"],
    "customer_name": ["customer", "customer name", "client", "bill to", "buyer", "sold to"],
    "currency": ["currency", "ccy", "cur"],
    "subtotal": ["net amount", "subtotal", "sub total", "net", "amount before tax", "net total", "taxable amount"],
    "tax": ["tax", "vat", "gst", "tax amount", "vat amount", "sales tax"],
    "total": ["gross amount", "total", "total amount", "amount", "grand total", "amount due", "gross", "invoice total"],
}
ITEM_SYNONYMS: dict[str, list[str]] = {
    "invoice_number": SYNONYMS["invoice_number"],
    "description": ["item", "description", "product", "service", "item description", "details"],
    "quantity": ["qty", "quantity", "units"],
    "unit_price": ["unit price", "price", "rate", "unit cost"],
    "amount": ["line total", "amount", "total", "line amount", "net worth"],
}


class SpreadsheetError(ValueError):
    pass


@dataclass
class SheetResult:
    name: str
    index: int
    text: str
    records: list[dict] = field(default_factory=list)   # canonical invoice dicts
    mapping: dict[str, str] = field(default_factory=dict)
    kind: str = "table"                                  # invoices | line_items | table


def _clean(h) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", str(h).lower()).strip()


def map_columns(columns: list, synonyms: dict[str, list[str]]) -> dict[str, str]:
    """canonical field -> source column name. Exact synonym first, then fuzzy."""
    cleaned = {_clean(c): c for c in columns}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for fld, syns in synonyms.items():          # pass 1: exact
        for s in syns:
            if s in cleaned and cleaned[s] not in used:
                mapping[fld] = cleaned[s]; used.add(cleaned[s]); break
    for fld, syns in synonyms.items():          # pass 2: fuzzy
        if fld in mapping:
            continue
        cands = [c for c in cleaned if cleaned[c] not in used]
        for s in syns:
            m = get_close_matches(s, cands, n=1, cutoff=0.85)
            if m:
                mapping[fld] = cleaned[m[0]]; used.add(cleaned[m[0]]); break
    return mapping


def _find_header_row(raw: pd.DataFrame) -> int:
    """Header may not be the first row (titles, blank rows above the table)."""
    best, best_score = 0, -1
    for i in range(min(15, len(raw))):
        vals = [_clean(v) for v in raw.iloc[i].tolist() if pd.notna(v)]
        flat = {s for syns in SYNONYMS.values() for s in syns} | {s for syns in ITEM_SYNONYMS.values() for s in syns}
        score = sum(v in flat for v in vals)
        if score > best_score:
            best, best_score = i, score
    return best


def _frame_with_header(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(how="all").dropna(axis=1, how="all")
    if raw.empty:
        return raw
    h = _find_header_row(raw.reset_index(drop=True))
    raw = raw.reset_index(drop=True)
    df = raw.iloc[h + 1:].copy()
    df.columns = [str(c) if pd.notna(c) else f"col_{j}" for j, c in enumerate(raw.iloc[h].tolist())]
    return df.dropna(how="all")


def _read_csv(data: bytes) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise SpreadsheetError("cannot decode CSV text")
    if not text.strip():
        raise SpreadsheetError("CSV file is empty")
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
        sep = dialect.delimiter
    except csv.Error:
        sep = ","
    try:
        return pd.read_csv(io.StringIO(text), sep=sep, header=None, dtype=str, keep_default_na=False,
                           na_values=[""], on_bad_lines="warn", engine="python")
    except Exception as e:
        raise SpreadsheetError(f"malformed CSV: {e}") from e


def load_sheets(data: bytes, file_type: str) -> list[tuple[str, pd.DataFrame]]:
    try:
        if file_type == "csv":
            return [("CSV", _read_csv(data))]
        engine = "openpyxl" if file_type == "xlsx" else "xlrd"
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object, engine=engine)
        return list(sheets.items())
    except SpreadsheetError:
        raise
    except Exception as e:
        raise SpreadsheetError(f"cannot read {file_type.upper()} workbook: {e}") from e


def _cell(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def parse_spreadsheet(data: bytes, file_type: str) -> list[SheetResult]:
    out: list[SheetResult] = []
    item_tables: list[tuple[pd.DataFrame, dict]] = []
    for idx, (name, raw) in enumerate(load_sheets(data, file_type)):
        df = _frame_with_header(raw)
        text = f"Sheet: {name}\n" + (df.to_csv(index=False, sep="|") if not df.empty else "(empty)")
        res = SheetResult(name=str(name), index=idx + 1, text=text[:200_000])
        if df.empty:
            out.append(res); continue
        inv_map = map_columns(list(df.columns), SYNONYMS)
        item_map = map_columns(list(df.columns), ITEM_SYNONYMS)
        money_cols = {"subtotal", "tax", "total"} & set(inv_map)
        if "invoice_number" in inv_map and (money_cols or "supplier_name" in inv_map) and \
                not {"quantity", "unit_price"} <= set(item_map):
            res.kind, res.mapping = "invoices", inv_map
            for ridx, row in df.iterrows():
                rec = {f: _cell(row[c]) for f, c in inv_map.items()}
                if not rec.get("invoice_number"):
                    continue
                rec["invoice_number"] = str(rec["invoice_number"]).strip()
                rec["invoice_date"] = parse_date(rec.get("invoice_date"))
                for k in ("subtotal", "tax", "total"):
                    rec[k] = parse_amount(rec.get(k))
                if rec.get("currency"):
                    rec["currency"] = str(rec["currency"]).upper()[:3]
                rec["line_items"] = []
                rec["_row_ref"] = f"{name}!{int(ridx) + 1}"
                res.records.append(rec)
        elif {"description", "amount"} <= set(item_map):
            res.kind, res.mapping = "line_items", item_map
            item_tables.append((df, item_map))
        out.append(res)
    # attach line items to register rows by invoice number
    if item_tables:
        by_no = {norm_invoice_number(r["invoice_number"]): r for s in out for r in s.records}
        for df, m in item_tables:
            if "invoice_number" not in m:
                continue
            for _, row in df.iterrows():
                key = norm_invoice_number(_cell(row[m["invoice_number"]]))
                if key in by_no:
                    by_no[key]["line_items"].append({
                        "description": _cell(row[m["description"]]),
                        "quantity": parse_amount(_cell(row[m["quantity"]])) if "quantity" in m else None,
                        "unit_price": parse_amount(_cell(row[m["unit_price"]])) if "unit_price" in m else None,
                        "amount": parse_amount(_cell(row[m["amount"]])),
                    })
    return out
