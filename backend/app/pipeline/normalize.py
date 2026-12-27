"""Deterministic normalisation of values the LLM copied verbatim from the document.

Design choice: the model returns values *as printed* (strings); parsing amounts/dates
happens here in code. That makes every value groundable (it must literally occur in the
source text) and removes a whole class of LLM arithmetic / locale-conversion errors.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

CURRENCY_SYMBOLS = {
    "$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT", "¥": "JPY", "₹": "INR",
    "A$": "AUD", "C$": "CAD", "CHF": "CHF", "Tk": "BDT", "TK": "BDT",
    "S$": "SGD", "HK$": "HKD", "NZ$": "NZD", "R$": "BRL",
}
ISO_CODES = {"USD", "EUR", "GBP", "BDT", "INR", "JPY", "CNY", "AUD", "CAD", "CHF", "SGD", "AED", "SAR",
             "MYR", "PKR", "SEK", "NOK", "DKK", "NZD", "HKD", "ZAR", "BRL"}

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


_CUR_WORD = r"(?:" + "|".join(sorted(ISO_CODES)) + r"|Tk|Rs|RS|Fr|SFr|kr|Kr|Rp|RM|Dhs?|US|HK|NZ|[ACSR](?=\$))"


def parse_amount(v) -> float | None:
    """'$1,234.50' '1.234,50 €' '(120.00)' 'BDT 5 000' -> float. None if not a number."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    s = s.replace("\u00a0", " ")
    eur_suffix = bool(re.search(r"\d\s*€\s*$", s))
    # currency words/abbreviations around the number: "Tk. 5,000", "Rs.1,500", "USD -50", "S$ 12", "5,000 Tk."
    # (their dot must not be read as a decimal point)
    s = re.sub(rf"^(\(?)\s*{_CUR_WORD}\$?\.?\s*(?=[\d(\-\u2212\u2013$€£¥₹৳])", r"\1", s)
    s = re.sub(rf"(?<=[\d\s)]){_CUR_WORD}\.?\s*(?=\)?\s*$)", "", s)
    # sign may sit after a currency symbol ("$-50", "USD -50"), at the end ("50.00-") or in parentheses
    core = re.sub(r"[\s$€£¥₹৳]", "", s).replace("\u2212", "-").replace("\u2013", "-")
    neg = core.startswith("(") and core.endswith(")") or core.startswith(("-", "(-")) or core.endswith("-")
    s = re.sub(r"[^\d.,]", "", s)
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):      # 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:                                 # 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        # "1,234" (thousands) vs "12,50" (decimal comma)
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:                   # 1.234.567 (thousands dots)
        s = s.replace(".", "")
    elif eur_suffix and re.fullmatch(r"\d{1,3}\.\d{3}", s):  # "1.000 €" is one thousand in euro notation
        s = s.replace(".", "")
    try:
        val = float(Decimal(s))
    except (InvalidOperation, ValueError):
        return None
    return -val if neg else val


def detect_currency(*texts) -> str | None:
    """ISO code from an explicit code or a symbol in the given strings."""
    for t in texts:
        if not t:
            continue
        t = str(t)
        for code in re.findall(r"\b[A-Z]{3}\b", t):
            if code in ISO_CODES:
                return code
        for sym in sorted(CURRENCY_SYMBOLS, key=len, reverse=True):
            if sym in t:
                return CURRENCY_SYMBOLS[sym]
    return None


def normalize_currency(v, context: str | None = None) -> str | None:
    if v:
        s = str(v).strip().upper()
        if s in ISO_CODES:
            return s
        c = detect_currency(str(v).strip())
        if c:
            return c
    return None


DateParse = tuple[date | None, bool]  # (value, ambiguous?)


def parse_date_ex(v, prefer_month_first: bool = False) -> DateParse:
    """Parse many printed date formats. Returns (date, ambiguous) where ambiguous=True for
    e.g. 05/06/2025 which could be 5 June or May 6 (resolved by prefer_month_first)."""
    if v is None:
        return None, False
    if isinstance(v, datetime):
        return v.date(), False
    if isinstance(v, date):
        return v, False
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:  # Excel serial date
        return (datetime(1899, 12, 30) + timedelta(days=float(v))).date(), False
    s = str(v).strip().replace(",", " ")
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s, flags=re.I)
    s = re.sub(r"\s+", " ", s)
    if not s:
        return None, False
    # ISO / Y-M-D
    m = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", s)
    if m:
        return _mk(int(m[1]), int(m[2]), int(m[3])), False
    # numeric D/M/Y or M/D/Y
    m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        y = y + 2000 if y < 100 else y
        if a > 12 and b <= 12:
            return _mk(y, b, a), False
        if b > 12 and a <= 12:
            return _mk(y, a, b), False
        ambiguous = a != b
        return (_mk(y, a, b) if prefer_month_first else _mk(y, b, a)), ambiguous
    # textual month: "March 5 2025", "5 Mar 2025", "Mar-05-2025"; OCR often drops the spaces
    # ("January10,2026", "15Feb2026"), so split letter/digit boundaries first
    s = re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", s)
    tokens = re.split(r"[\s\-/.]+", s.lower())
    mon = next((MONTHS[t[:3]] for t in tokens if t[:3] in MONTHS and t.isalpha()), None)
    digits = [t for t in tokens if t.isdigit()]
    nums = [int(t) for t in digits]
    if mon and nums:
        year = next((n for n in nums if n > 31), None)
        day = next((n for n in nums if n <= 31), None)
        if year is None and len(digits) >= 2 and len(digits[-1]) == 2:  # "05-Mar-25", "Mar 5, 25"
            year, day = 2000 + nums[-1], nums[0]
        if year and day:
            return _mk(year, mon, day), False
    return None, False


def parse_date(v, prefer_month_first: bool = False) -> date | None:
    return parse_date_ex(v, prefer_month_first)[0]


def _mk(y, m, d) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def norm_invoice_number(v) -> str | None:
    """Canonical key for duplicate detection / cross-document matching:
    'INV-00123', 'inv 123', '#123' -> '123' ; 'CG/2026/77' -> 'CG202677'."""
    if v is None:
        return None
    s = str(v).strip().upper()
    if isinstance(v, float) and v.is_integer():
        s = str(int(v))
    s = re.sub(r"^(INVOICE|INV|BILL|NO|NUMBER)[\s.:#\-]*", "", s)
    s = re.sub(r"[^A-Z0-9]", "", s)
    s = s.lstrip("0") or s
    return s or None


def norm_name(v) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", str(v or "").lower())
    s = re.sub(r"\b(inc|ltd|llc|plc|limited|corp|corporation|co|gmbh|and|the)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def squash(s: str) -> str:
    """Whitespace/punctuation-insensitive form for grounding checks."""
    return re.sub(r"[\s,.:;'\"|_\-]", "", str(s).lower())
