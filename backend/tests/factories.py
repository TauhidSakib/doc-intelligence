"""Build realistic test files in memory (no binary fixtures in the repo)."""
import io

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

INVOICE = {
    "number": "INV-20931", "date": "14/03/2026", "supplier": "Northwind Medical Supplies Ltd",
    "customer": "Cottage Care Services", "items": [("Nitrile gloves (box of 100)", 10, 12.50, 125.00),
                                                   ("Wound dressing kit", 4, 31.25, 125.00)],
    "subtotal": 250.00, "tax": 25.00, "total": 275.00,
}


def invoice_lines(inv=INVOICE, currency="£"):
    lines = [inv["supplier"], "12 Harbour Road, Leeds LS1 4AB", "", "TAX INVOICE",
             f"Invoice No: {inv['number']}", f"Invoice Date: {inv['date']}", f"Bill To: {inv['customer']}", "",
             "Description                     Qty   Unit price   Amount"]
    for d, q, u, a in inv["items"]:
        lines.append(f"{d:<32}{q:<6}{currency}{u:,.2f}     {currency}{a:,.2f}")
    lines += ["", f"Subtotal: {currency}{inv['subtotal']:,.2f}", f"VAT (10%): {currency}{inv['tax']:,.2f}",
              f"Total Due: {currency}{inv['total']:,.2f}"]
    return lines


def digital_pdf(pages: list[list[str]] | None = None) -> bytes:
    pages = pages or [invoice_lines()]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for lines in pages:
        y = A4[1] - 25 * mm
        c.setFont("Helvetica", 11)
        for ln in lines:
            c.drawString(20 * mm, y, ln.replace("£", "GBP "))
            y -= 7 * mm
        c.showPage()
    c.save()
    return buf.getvalue()


def text_image(lines: list[str] | None = None, noise=0, blur=0.0, scale=1.0) -> Image.Image:
    lines = lines or [ln.replace("£", "GBP ") for ln in invoice_lines()]
    W, H = int(1700 * scale), int(2200 * scale)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", int(34 * scale))
    except OSError:
        try:
            font = ImageFont.load_default(size=int(34 * scale))
        except TypeError:
            font = ImageFont.load_default()
    y = int(120 * scale)
    for ln in lines:
        d.text((int(120 * scale), y), ln, fill=0, font=font)
        y += int(56 * scale)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if noise:
        a = np.array(img)
        rng = np.random.default_rng(0)
        idx = rng.integers(0, a.size, noise)
        a.flat[idx] = rng.choice([0, 255], noise)
        img = Image.fromarray(a)
    return img


def image_bytes(fmt="PNG", **kw) -> bytes:
    b = io.BytesIO()
    text_image(**kw).save(b, fmt)
    return b.getvalue()


def scanned_pdf(**kw) -> bytes:
    b = io.BytesIO()
    text_image(**kw).convert("RGB").save(b, "PDF", resolution=200)
    return b.getvalue()


def register_df():
    return pd.DataFrame([
        {"Invoice No": "INV-20931", "Invoice Date": "2026-03-14", "Vendor": "Northwind Medical Supplies Ltd",
         "Customer": "Cottage Care Services", "Currency": "GBP", "Net Amount": 250.0, "Tax": 25.0, "Gross Amount": 275.0},
        {"Invoice No": "INV-20932", "Invoice Date": "2026-03-15", "Vendor": "Acme Linen Co",
         "Customer": "Cottage Care Services", "Currency": "GBP", "Net Amount": 100.0, "Tax": 10.0, "Gross Amount": 999.0},
    ])


def xlsx_bytes() -> bytes:
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as xw:
        pd.DataFrame({"Report": ["AP export"], "Generated": ["2026-03-31"]}).to_excel(xw, sheet_name="Info", index=False)
        register_df().to_excel(xw, sheet_name="Invoices", index=False)
        pd.DataFrame([{"Invoice No": "INV-20931", "Item": "Nitrile gloves", "Qty": 10, "Unit Price": 12.5, "Line Total": 125.0},
                      {"Invoice No": "INV-20931", "Item": "Wound dressing kit", "Qty": 4, "Unit Price": 31.25, "Line Total": 125.0}]
                     ).to_excel(xw, sheet_name="Line Items", index=False)
    return b.getvalue()


def xls_bytes() -> bytes:
    import xlwt
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Invoices")
    df = register_df()
    for j, c in enumerate(df.columns):
        ws.write(0, j, c)
    for i, row in enumerate(df.itertuples(index=False), 1):
        for j, v in enumerate(row):
            ws.write(i, j, v)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def messy_csv_bytes() -> bytes:
    """Title row above the header, ';' separator, decimal commas, renamed columns."""
    df = register_df().rename(columns={"Invoice No": "Inv #", "Vendor": "Supplier Name", "Gross Amount": "Total Amount"})
    body = df.to_csv(index=False, sep=";", decimal=",")
    return ("Accounts payable export Q1;;;;;;;\n" + body).encode("utf-8")
