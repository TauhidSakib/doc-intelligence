"""Smoke test 2: which local LLM extracts invoice fields best (schema-constrained JSON)?"""
import json, re, sys, time
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
import pymupdf, requests, numpy as np
sys.path.insert(0, "research")
from smoke_ocr import load_img, preprocess, ocr_rapid, DS, KAT
import pytesseract

SCHEMA = {
  "type": "object",
  "properties": {
    "invoice_number": {"type": ["string", "null"]},
    "invoice_date": {"type": ["string", "null"], "description": "ISO YYYY-MM-DD"},
    "supplier_name": {"type": ["string", "null"]},
    "customer_name": {"type": ["string", "null"]},
    "currency": {"type": ["string", "null"], "description": "ISO 4217 code"},
    "subtotal": {"type": ["number", "null"]},
    "tax": {"type": ["number", "null"]},
    "total": {"type": ["number", "null"]},
    "line_items": {"type": "array", "items": {"type": "object", "properties": {
        "description": {"type": ["string", "null"]}, "quantity": {"type": ["number", "null"]},
        "unit_price": {"type": ["number", "null"]}, "amount": {"type": ["number", "null"]}},
        "required": ["description", "quantity", "unit_price", "amount"]}},
  },
  "required": ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
               "subtotal", "tax", "total", "line_items"],
}
SYSTEM = """You extract data from invoices. Output JSON matching the schema.
Rules:
- Copy values exactly as printed. NEVER guess or compute a value that is not printed; use null instead.
- supplier_name = the company issuing the invoice (seller/vendor), name only, no address.
- customer_name = the billed party (bill to / client / sold to), name only, no address.
- invoice_date: convert to YYYY-MM-DD. Numbers: plain decimals, no currency symbols or thousands separators
  (note: some invoices use a comma as decimal separator, e.g. 1 234,50 -> 1234.50).
- currency: ISO code (USD, EUR, GBP, BDT...) only if a symbol/code is printed, else null.
- subtotal = net amount before tax; tax = tax/VAT amount; total = final amount payable."""

def call_ollama(model, text):
    t = time.perf_counter()
    r = requests.post("http://localhost:11434/api/chat", json={
        "model": model, "stream": False, "format": SCHEMA, "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "INVOICE TEXT:\n" + text}]}, timeout=600)
    return json.loads(r.json()["message"]["content"]), time.perf_counter() - t

def text_of(path: Path):
    if path.suffix == ".pdf":
        doc = pymupdf.open(path)
        t = "\n".join(p.get_text("text", sort=True) for p in doc)
        if len(t.strip()) > 50: return t
    g = load_img(path)
    t = pytesseract.image_to_string(g, config="--oem 1 --psm 6")
    return t if len(t.strip()) > 80 else ocr_rapid(preprocess(g))

# ---------------- scoring
def money(s):
    if s is None: return None
    if isinstance(s, (int, float)): return float(s)
    s = re.sub(r"[^\d,.\-]", "", s)
    if "," in s and (s.rfind(",") > s.rfind(".")): s = s.replace(".", "").replace(" ", "").replace(",", ".")
    else: s = s.replace(",", "")
    try: return float(s)
    except: return None
nz = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower()) if s is not None else ""
def name_ok(pred, gt):
    p, g = nz(pred), nz(gt)
    return bool(p) and (p == g or (len(p) > 3 and g.startswith(p)) or SequenceMatcher(None, p, g).ratio() > .9)

def score(pred, gt):
    s = {"invoice_number": nz(pred.get("invoice_number")).lstrip("0") == nz(gt["invoice_number"]).lstrip("0"),
         "invoice_date": pred.get("invoice_date") == gt["invoice_date"],
         "supplier_name": name_ok(pred.get("supplier_name"), gt["supplier_name"]),
         "customer_name": name_ok(pred.get("customer_name"), gt["customer_name"])}
    for k in ["subtotal", "tax", "total"]:
        g = gt.get(k); p = money(pred.get(k))
        s[k] = (g is None and p is None) or (g is not None and p is not None and abs(p - g) < 0.011)
    if gt.get("currency"): s["currency"] = (pred.get("currency") or "").upper() == gt["currency"]
    gi = [round(x["amount"], 2) for x in gt["line_items"] if x.get("amount") is not None]
    pi = [round(money(x.get("amount")) or -1, 2) for x in pred.get("line_items") or []]
    s["line_items"] = sorted(gi) == sorted(pi)
    return s

def kat_gt(p):
    g = json.loads(p.read_text())["gt_parse"]; h, su = g["header"], g["summary"]
    return {"invoice_number": h["invoice_no"],
            "invoice_date": datetime.strptime(h["invoice_date"], "%m/%d/%Y").date().isoformat(),
            "supplier_name": h["seller"], "customer_name": h["client"],
            "subtotal": money(su.get("total_net_worth")), "tax": money(su.get("total_vat")),
            "total": money(su.get("total_gross_worth")), "currency": None,
            "line_items": [{"amount": money(i.get("item_gross_worth"))} for i in g["items"]]}

def cases(n_each=4):
    labels = json.loads((DS / "labels.json").read_text())
    dig = [(DS / k, v["invoices"][0], "digital") for k, v in labels.items() if k.startswith("digital/inv_0")][:n_each]
    scn = [(DS / k, v["invoices"][0], v["quality"]) for k, v in labels.items() if k.startswith("scanned/")][:n_each]
    kat = [(p.with_suffix(".png"), kat_gt(p), "katanaml") for p in sorted(KAT.glob("*.json"))[:n_each]]
    return dig + scn + kat

if __name__ == "__main__":
    models = sys.argv[1].split(",")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    cs = [(p, gt, q, text_of(p)) for p, gt, q in cases(n)]
    out = {}
    for m in models:
        call_ollama(m, "warmup")  # load model
        fields, lat, per_doc = {}, [], []
        for p, gt, q, txt in cs:
            try: pred, dt = call_ollama(m, txt)
            except Exception as e: pred, dt = {}, 0; print("ERR", m, p, e)
            sc = score(pred, gt); lat.append(dt)
            for k, v in sc.items(): fields.setdefault(k, []).append(v)
            per_doc.append({"file": p.name, "q": q, "ok": sum(sc.values()), "n": len(sc), "fail": [k for k, v in sc.items() if not v]})
        out[m] = {"field_acc": {k: round(float(np.mean(v)), 3) for k, v in fields.items()},
                  "overall": round(float(np.mean([x for v in fields.values() for x in v])), 3),
                  "sec_per_doc": round(float(np.mean(lat)), 1), "docs": per_doc}
        print(m, out[m]["overall"], out[m]["sec_per_doc"], out[m]["field_acc"], flush=True)
        for d in per_doc:
            if d["fail"]: print("   ", d)
    Path(f"research/results_llm_{'_'.join(x.replace(':','-') for x in models)}.json").write_text(json.dumps(out, indent=2))
