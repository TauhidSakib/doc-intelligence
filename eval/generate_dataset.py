"""Synthetic labelled invoice dataset generator.

Produces documents with *known ground truth* so extraction accuracy can be
measured exactly:

  digital/      clean, text-layer PDFs (3 layouts, 4 currencies, many date formats)
  scanned/      the same invoices rasterised and degraded (rotation, blur, noise,
                JPEG artefacts, low contrast) and saved as PNG / JPG / TIFF / image-only PDF
  multi/        multi-invoice PDFs (several invoices concatenated, some multi-page)
  sheets/       XLSX (multiple sheets), XLS-compatible CSV registers that mirror the
                PDFs with a few deliberate discrepancies (for PDF<->Excel cross-checks)
  corrupt/      truncated / garbage files for failure-path testing
  labels.json   ground truth keyed by file name

Deterministic: same --seed -> same dataset.
"""
from __future__ import annotations

import argparse
import io
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from faker import Faker
from PIL import Image, ImageFilter, ImageEnhance
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

CURRENCIES = [("USD", "$"), ("EUR", "€"), ("GBP", "£"), ("BDT", "BDT ")]
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%B %d, %Y", "%d %b %Y", "%m/%d/%Y"]
PRODUCTS = [
    "Consulting services", "Office chairs", "Laptop stand", "Cloud hosting (monthly)",
    "Printer toner cartridge", "Software licence", "Network switch 24-port",
    "Medical gloves (box of 100)", "Wound dressing kit", "Mobility walker",
    "Training session", "Logistics & delivery", "Maintenance contract", "A4 paper ream",
    "Disinfectant 5L", "Blood pressure monitor", "Data entry services", "USB-C cable",
]


def q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class LineItem:
    description: str
    quantity: float
    unit_price: float
    amount: float


@dataclass
class Invoice:
    invoice_number: str
    invoice_date: str  # ISO
    supplier_name: str
    customer_name: str
    currency: str
    subtotal: float
    tax: float
    total: float
    line_items: list[LineItem] = field(default_factory=list)
    # rendering hints (not part of ground truth)
    _symbol: str = "$"
    _date_fmt: str = "%Y-%m-%d"
    _tax_rate: float = 0.1
    _supplier_addr: str = ""
    _customer_addr: str = ""

    def truth(self) -> dict:
        d = asdict(self)
        return {k: v for k, v in d.items() if not k.startswith("_")}


def pick_date_format(rng: random.Random, currency: str) -> str:
    """Numeric dates follow the issuer's locale like real invoices: US month-first, others day-first.
    (Truly ambiguous dates are still flagged by the validator.)"""
    numeric = "%m/%d/%Y" if currency == "USD" else "%d/%m/%Y"
    return rng.choice(["%Y-%m-%d", numeric, numeric, "%B %d, %Y", "%d %b %Y"])


def make_invoice(fake: Faker, rng: random.Random, idx: int) -> Invoice:
    code, sym = rng.choice(CURRENCIES)
    n_items = rng.randint(1, 7)
    items = []
    for _ in range(n_items):
        qty = rng.choice([1, 1, 2, 3, 4, 5, 10, 12, 25])
        price = q2(Decimal(str(rng.uniform(4, 900))))
        items.append(LineItem(rng.choice(PRODUCTS), float(qty), float(price), float(q2(price * qty))))
    subtotal = q2(sum(Decimal(str(i.amount)) for i in items))
    rate = rng.choice([0.0, 0.05, 0.075, 0.1, 0.15, 0.2])
    tax = q2(subtotal * Decimal(str(rate)))
    total = q2(subtotal + tax)
    d = date(2025, 1, 1) + timedelta(days=rng.randint(0, 700))
    prefix = rng.choice(["INV-", "INV", "#", "BILL-", "", "CG/2026/"])
    number = f"{prefix}{rng.randint(1000, 999999)}"
    return Invoice(
        invoice_number=number, invoice_date=d.isoformat(),
        supplier_name=fake.company(), customer_name=fake.company() if rng.random() < .8 else fake.name(),
        currency=code, subtotal=float(subtotal), tax=float(tax), total=float(total), line_items=items,
        _symbol=sym, _date_fmt=pick_date_format(rng, code), _tax_rate=rate,
        _supplier_addr=fake.address().replace("\n", ", "), _customer_addr=fake.address().replace("\n", ", "),
    )


def money(inv: Invoice, v: float) -> str:
    s = f"{v:,.2f}"
    return f"{inv._symbol}{s}" if inv._symbol != "BDT " else f"BDT {s}"


# ---------------------------------------------------------------- rendering
FONTS = {"Helvetica": ("Helvetica", "Helvetica-Bold"), "Times": ("Times-Roman", "Times-Bold"),
         "Courier": ("Courier", "Courier-Bold")}


def _draw_items(c, inv, x0, y, widths, font="Helvetica", size=9, max_y=30 * mm, page_size=A4):
    reg, bold = FONTS[font]
    heads = ["Description", "Qty", "Unit price", "Amount"]
    c.setFont(bold, size)
    xs = [x0]
    for w in widths[:-1]:
        xs.append(xs[-1] + w)
    for h, x in zip(heads, xs):
        c.drawString(x, y, h)
    y -= 4 * mm
    c.line(x0, y + 2.5 * mm, x0 + sum(widths), y + 2.5 * mm)
    c.setFont(reg, size)
    for it in inv.line_items:
        if y < max_y:  # page break -> multi-page invoice
            c.showPage()
            y = page_size[1] - 25 * mm
            c.setFont(reg, size)
            c.drawString(x0, y + 6 * mm, f"Invoice {inv.invoice_number} (continued)")
        qty = f"{it.quantity:g}"
        c.drawString(xs[0], y, it.description[:48])
        c.drawString(xs[1], y, qty)
        c.drawString(xs[2], y, money(inv, it.unit_price))
        c.drawString(xs[3], y, money(inv, it.amount))
        y -= 5.5 * mm
    return y


def render_layout(c, inv: Invoice, layout: int, page_size=A4, force_multipage=False):
    W, H = page_size
    date_s = date.fromisoformat(inv.invoice_date).strftime(inv._date_fmt)
    tax_label = f"VAT ({inv._tax_rate*100:g}%)" if inv.currency in ("EUR", "GBP", "BDT") else f"Tax ({inv._tax_rate*100:g}%)"
    max_y = (H - 120 * mm) if force_multipage else 45 * mm
    if layout == 0:  # classic: title left, meta right
        c.setFont("Helvetica-Bold", 22); c.drawString(20 * mm, H - 25 * mm, "INVOICE")
        c.setFont("Helvetica-Bold", 11); c.drawString(20 * mm, H - 35 * mm, inv.supplier_name)
        c.setFont("Helvetica", 8); c.drawString(20 * mm, H - 40 * mm, inv._supplier_addr[:80])
        c.setFont("Helvetica", 10)
        c.drawRightString(W - 20 * mm, H - 25 * mm, f"Invoice No: {inv.invoice_number}")
        c.drawRightString(W - 20 * mm, H - 31 * mm, f"Date: {date_s}")
        c.drawRightString(W - 20 * mm, H - 37 * mm, f"Currency: {inv.currency}")
        c.setFont("Helvetica-Bold", 10); c.drawString(20 * mm, H - 52 * mm, "Bill To:")
        c.setFont("Helvetica", 10); c.drawString(20 * mm, H - 57 * mm, inv.customer_name)
        c.setFont("Helvetica", 8); c.drawString(20 * mm, H - 62 * mm, inv._customer_addr[:80])
        y = _draw_items(c, inv, 20 * mm, H - 78 * mm, [85 * mm, 20 * mm, 32 * mm, 33 * mm], max_y=max_y, page_size=page_size)
    elif layout == 1:  # banded header, labels in different words
        c.setFillColor(colors.HexColor("#1f3a5f")); c.rect(0, H - 38 * mm, W, 38 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white); c.setFont("Times-Bold", 20)
        c.drawString(18 * mm, H - 20 * mm, inv.supplier_name)
        c.setFont("Times-Roman", 9); c.drawString(18 * mm, H - 27 * mm, inv._supplier_addr[:90])
        c.setFont("Times-Bold", 14); c.drawRightString(W - 18 * mm, H - 20 * mm, "TAX INVOICE")
        c.setFillColor(colors.black); c.setFont("Times-Roman", 10)
        c.drawString(18 * mm, H - 50 * mm, f"Invoice #: {inv.invoice_number}")
        c.drawString(18 * mm, H - 56 * mm, f"Issue date: {date_s}")
        c.drawString(110 * mm, H - 50 * mm, "Customer:")
        c.setFont("Times-Bold", 10); c.drawString(110 * mm, H - 56 * mm, inv.customer_name)
        c.setFont("Times-Roman", 8); c.drawString(110 * mm, H - 61 * mm, inv._customer_addr[:60])
        y = _draw_items(c, inv, 18 * mm, H - 75 * mm, [90 * mm, 18 * mm, 32 * mm, 34 * mm], font="Times", max_y=max_y, page_size=page_size)
    else:  # compact, receipt-like, centred
        c.setFont("Courier-Bold", 14); c.drawCentredString(W / 2, H - 22 * mm, inv.supplier_name.upper())
        c.setFont("Courier", 8); c.drawCentredString(W / 2, H - 27 * mm, inv._supplier_addr[:90])
        c.setFont("Courier", 10)
        c.drawString(25 * mm, H - 40 * mm, f"BILL NO. {inv.invoice_number}")
        c.drawString(25 * mm, H - 46 * mm, f"DATE     {date_s}")
        c.drawString(25 * mm, H - 52 * mm, f"SOLD TO  {inv.customer_name}")
        y = _draw_items(c, inv, 25 * mm, H - 66 * mm, [80 * mm, 15 * mm, 32 * mm, 33 * mm], font="Courier", max_y=max_y, page_size=page_size)
    # totals block
    if y < 40 * mm:
        c.showPage(); y = H - 30 * mm
    f, fb = FONTS[{0: "Helvetica", 1: "Times", 2: "Courier"}[layout]]
    xr = W - 20 * mm
    c.setFont(f, 10)
    y -= 4 * mm
    c.drawRightString(xr - 40 * mm, y, "Subtotal:"); c.drawRightString(xr, y, money(inv, inv.subtotal)); y -= 6 * mm
    c.drawRightString(xr - 40 * mm, y, tax_label + ":"); c.drawRightString(xr, y, money(inv, inv.tax)); y -= 7 * mm
    c.setFont(fb, 11)
    c.drawRightString(xr - 40 * mm, y, "TOTAL DUE:" if layout != 1 else "Amount payable:")
    c.drawRightString(xr, y, money(inv, inv.total))
    c.setFont(f, 7); c.drawString(20 * mm, 15 * mm, "Thank you for your business. Payment due within 30 days.")
    c.showPage()


def invoice_pdf_bytes(inv: Invoice, layout: int, multipage=False) -> bytes:
    buf = io.BytesIO()
    ps = A4 if layout != 1 else LETTER
    c = canvas.Canvas(buf, pagesize=ps)
    render_layout(c, inv, layout, ps, force_multipage=multipage)
    c.save()
    return buf.getvalue()


def degrade(img: Image.Image, rng: random.Random, level: str) -> Image.Image:
    img = img.convert("L")
    if level in ("medium", "hard"):
        img = img.rotate(rng.uniform(-3, 3) if level == "medium" else rng.uniform(-6, 6), expand=True, fillcolor=255)
    if level == "hard":
        img = img.resize((int(img.width * .85), int(img.height * .85)))
        img = ImageEnhance.Contrast(img).enhance(.6)
        img = ImageEnhance.Brightness(img).enhance(1.15)
    img = img.filter(ImageFilter.GaussianBlur(radius={"easy": 0.3, "medium": 0.8, "hard": 0.9}[level]))
    # salt & pepper noise
    px = img.load()
    n = {"easy": 300, "medium": 2500, "hard": 7000}[level]
    for _ in range(n):
        px[rng.randrange(img.width), rng.randrange(img.height)] = rng.choice([0, 255])
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/dataset")
    ap.add_argument("--n", type=int, default=40, help="number of base invoices")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    import pymupdf as fitz

    rng = random.Random(args.seed)
    fake = Faker(); Faker.seed(args.seed)
    out = Path(args.out)
    for d in ["digital", "scanned", "multi", "sheets", "corrupt"]:
        (out / d).mkdir(parents=True, exist_ok=True)
    labels: dict[str, dict] = {}
    invoices = [make_invoice(fake, rng, i) for i in range(args.n)]

    # inject realistic errors into ~15% so validation has something to catch
    errors: dict[str, list[str]] = {}
    for inv in invoices:
        r = rng.random()
        if r < 0.06:
            inv.total = float(q2(Decimal(str(inv.total)) + Decimal("10.00")))
            errors[inv.invoice_number] = ["total_mismatch"]
        elif r < 0.10:
            inv.line_items[0].amount = float(q2(Decimal(str(inv.line_items[0].amount)) + Decimal("5.00")))
            errors[inv.invoice_number] = ["line_items_mismatch"]

    # 1) digital PDFs
    for i, inv in enumerate(invoices):
        layout = i % 3
        name = f"digital/inv_{i:03d}.pdf"
        (out / name).write_bytes(invoice_pdf_bytes(inv, layout, multipage=(i % 10 == 9)))
        labels[name] = {"type": "invoice", "invoices": [inv.truth()], "injected_errors": errors.get(inv.invoice_number, [])}

    # 2) scanned variants of the first half, in every image format
    fmts = ["png", "jpg", "tiff", "pdf"]
    for i, inv in enumerate(invoices[: args.n // 2]):
        level = ["easy", "medium", "hard"][i % 3]
        doc = fitz.open(stream=invoice_pdf_bytes(inv, i % 3), filetype="pdf")
        pix = doc[0].get_pixmap(dpi=150 if level != "hard" else 140)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        img = degrade(img, rng, level)
        fmt = fmts[i % 4]
        name = f"scanned/scan_{i:03d}_{level}.{fmt}"
        if fmt == "jpg":
            img.save(out / name, quality=55 if level == "hard" else 75)
        elif fmt == "pdf":  # image-only PDF = typical scanner output
            img.convert("RGB").save(out / name, "PDF", resolution=150)
        else:
            img.save(out / name)
        labels[name] = {"type": "invoice", "invoices": [inv.truth()], "quality": level,
                        "injected_errors": errors.get(inv.invoice_number, [])}

    # 3) multi-invoice PDFs (batch scans / statements)
    for b in range(3):
        group = invoices[b * 5:(b * 5) + 5]
        merged = fitz.open()
        for j, inv in enumerate(group):
            merged.insert_pdf(fitz.open(stream=invoice_pdf_bytes(inv, (b + j) % 3, multipage=(j == 2)), filetype="pdf"))
        name = f"multi/batch_{b}.pdf"
        merged.save(out / name)
        labels[name] = {"type": "invoice_batch", "invoices": [g.truth() for g in group]}

    # duplicate (same invoice re-sent) for duplicate detection
    dup = invoices[3]
    name = "digital/inv_003_resent.pdf"
    (out / name).write_bytes(invoice_pdf_bytes(dup, 1))
    labels[name] = {"type": "invoice", "invoices": [dup.truth()], "duplicate_of": "digital/inv_003.pdf"}

    # 4) spreadsheets: an accounting register (one row per invoice) + line items sheet
    import pandas as pd
    reg_rows, item_rows, mismatches = [], [], []
    for i, inv in enumerate(invoices[:20]):
        row = {"Invoice No": inv.invoice_number, "Invoice Date": inv.invoice_date, "Vendor": inv.supplier_name,
               "Customer": inv.customer_name, "Currency": inv.currency, "Net Amount": inv.subtotal,
               "Tax": inv.tax, "Gross Amount": inv.total}
        if i in (2, 11):  # register disagrees with the PDF -> cross-verification must catch it
            row["Gross Amount"] = round(inv.total + 100, 2); mismatches.append(inv.invoice_number)
        reg_rows.append(row)
        for it in inv.line_items:
            item_rows.append({"Invoice No": inv.invoice_number, "Item": it.description, "Qty": it.quantity,
                              "Unit Price": it.unit_price, "Line Total": it.amount})
    reg = pd.DataFrame(reg_rows)
    with pd.ExcelWriter(out / "sheets/ap_register.xlsx") as xw:
        reg.to_excel(xw, sheet_name="Invoices", index=False)
        pd.DataFrame(item_rows).to_excel(xw, sheet_name="Line Items", index=False)
        pd.DataFrame({"Note": ["Q1 accounts payable export"]}).to_excel(xw, sheet_name="Info", index=False)
    reg.to_csv(out / "sheets/ap_register.csv", index=False)
    # messy CSV: different headers, semicolon delimiter, European decimals
    messy = reg.rename(columns={"Invoice No": "Inv #", "Vendor": "Supplier Name", "Gross Amount": "Total Amount"})
    messy.to_csv(out / "sheets/ap_register_messy.csv", index=False, sep=";", decimal=",")
    reg_truth = {r["Invoice No"]: r for r in reg_rows}
    for nm in ["sheets/ap_register.xlsx", "sheets/ap_register.csv", "sheets/ap_register_messy.csv"]:
        labels[nm] = {"type": "register", "rows": len(reg_rows), "register": reg_truth,
                      "pdf_mismatches": mismatches}

    # 5) corrupt / unsupported
    good = (out / "digital/inv_000.pdf").read_bytes()
    (out / "corrupt/truncated.pdf").write_bytes(good[: len(good) // 3])
    (out / "corrupt/garbage.png").write_bytes(bytes(rng.randrange(256) for _ in range(2048)))
    (out / "corrupt/empty.csv").write_bytes(b"")
    (out / "corrupt/not_really.xlsx").write_bytes(b"this is plain text pretending to be excel")
    for nm in ["corrupt/truncated.pdf", "corrupt/garbage.png", "corrupt/empty.csv", "corrupt/not_really.xlsx"]:
        labels[nm] = {"type": "corrupt"}

    (out / "labels.json").write_text(json.dumps(labels, indent=2, default=str))
    print(f"wrote {len(labels)} files to {out}")


if __name__ == "__main__":
    main()
