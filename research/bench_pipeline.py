"""Benchmark the REAL pipeline (page text -> extract_invoice) across models / vision.
usage: python research/bench_pipeline.py MODEL[,MODEL] N_PER_GROUP [vision]"""
import json, sys, time
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
from app.pipeline.documents import pdf_pages, image_pages  # noqa
from app.pipeline.extract import extract_invoice  # noqa
from app.pipeline.normalize import parse_amount  # noqa
from scoring import score_invoice  # noqa

DS, KAT = ROOT / "research/ds", ROOT / "research/data_public/katanaml"


def kat_gt(p):
    g = json.loads(p.read_text())["gt_parse"]; h, su = g["header"], g["summary"]
    return {"invoice_number": h["invoice_no"],
            "invoice_date": datetime.strptime(h["invoice_date"], "%m/%d/%Y").date().isoformat(),
            "supplier_name": h["seller"], "customer_name": h["client"],
            "subtotal": parse_amount(su.get("total_net_worth")), "tax": parse_amount(su.get("total_vat")),
            "total": parse_amount(su.get("total_gross_worth")),
            "line_items": [{"amount": parse_amount(i.get("item_net_worth")), "amount_alt": parse_amount(i.get("item_gross_worth"))}
                           for i in g["items"]]}


def cases(n):
    labels = json.loads((DS / "labels.json").read_text())
    dig = [(DS / k, v["invoices"][0], "digital") for k, v in labels.items() if k.startswith("digital/inv_0")][-n:]
    scn = [(DS / k, v["invoices"][0], v["quality"]) for k, v in labels.items() if k.startswith("scanned/")][:2 * n]
    kat = [(p.with_suffix(".png"), kat_gt(p), "katanaml") for p in sorted(KAT.glob("*.json"))[:n]]
    return dig + scn + kat


def page_text(path):
    pages = pdf_pages(str(path), workers=1) if path.suffix == ".pdf" else image_pages(str(path))
    txt = "\n\n".join(p.text for p in pages)
    conf = min((p.confidence or 0) for p in pages)
    return txt, conf


def png_of(path):
    import pymupdf
    if path.suffix == ".pdf":
        return pymupdf.open(path)[0].get_pixmap(dpi=110).tobytes("png")
    from PIL import Image; import io
    im = Image.open(path).convert("L"); im.thumbnail((1100, 1400)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


if __name__ == "__main__":
    models = sys.argv[1].split(","); n = int(sys.argv[2]); vision = len(sys.argv) > 3
    cs = [(p, gt, q, *page_text(p)) for p, gt, q in cases(n)]
    print("cases", len(cs), flush=True)
    summary = {}
    for m in models:
        fields, lat, fails = {}, [], []
        for p, gt, q, txt, conf in cs:
            t = time.perf_counter()
            e = extract_invoice(txt, conf, images=[png_of(p)] if vision else None, model=m)
            lat.append(time.perf_counter() - t)
            pred = dict(e.fields); pred["invoice_date"] = pred["invoice_date"].isoformat() if pred["invoice_date"] else None
            sc = score_invoice(pred, gt)
            for k, v in sc.items(): fields.setdefault(k, []).append(v)
            bad = [k for k, v in sc.items() if not v]
            if bad: fails.append((p.name, q, {k: (pred.get(k) if k != "line_items" else len(pred["line_items"])) for k in bad},
                                  {k: (gt.get(k) if k != "line_items" else len(gt["line_items"])) for k in bad}))
        acc = {k: round(float(np.mean(v)), 3) for k, v in fields.items()}
        summary[m + (" +vision" if vision else "")] = {"overall": round(float(np.mean([x for v in fields.values() for x in v])), 3),
                                                        "sec": round(float(np.mean(lat)), 1), "fields": acc}
        print(m, summary, flush=True)
        for f in fails: print("   FAIL", f)
    out = ROOT / "research" / f"bench_{'_'.join(x.replace(':', '-') for x in models)}{'_vision' if vision else ''}.json"
    out.write_text(json.dumps(summary, indent=2))
