"""Hard scans: text-only pipeline vs vision-language model (page image + OCR text)."""
import io, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
from PIL import Image
import pymupdf
from app.pipeline.documents import image_pages, pdf_pages
from app.pipeline.extract import extract_invoice
from scoring import score_invoice
DS = ROOT / "eval/dataset"
lab = json.loads((DS / "labels.json").read_text())
cases = [k for k in lab if k.startswith("scanned/") and ("hard" in k or "medium" in k)]
def png(p):
    if p.suffix == ".pdf": return pymupdf.open(p)[0].get_pixmap(dpi=120).tobytes("png")
    im = Image.open(p).convert("L"); im.thumbnail((1200, 1600)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
res = {"text": [], "vision": []}; lat = {"text": [], "vision": []}
for k in cases:
    p = DS / k; gt = lab[k]["invoices"][0]
    pages = pdf_pages(str(p), workers=1) if p.suffix == ".pdf" else image_pages(str(p))
    txt = pages[0].text; conf = pages[0].confidence
    for mode, kw in [("text", {}), ("vision", {"images": [png(p)], "model": "qwen2.5vl:7b"})]:
        t = time.perf_counter(); e = extract_invoice(txt, conf, **kw); lat[mode].append(time.perf_counter() - t)
        f = dict(e.fields); f["invoice_date"] = f["invoice_date"].isoformat() if f["invoice_date"] else None
        sc = score_invoice(f, gt); res[mode] += list(sc.values())
        print(k, mode, sum(sc.values()), "/", len(sc), [x for x, v in sc.items() if not v], flush=True)
for m in res: print(m, round(100 * sum(res[m]) / len(res[m]), 1), "%", round(sum(lat[m]) / len(lat[m]), 1), "s")
