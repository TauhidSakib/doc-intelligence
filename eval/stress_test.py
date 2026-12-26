"""1000-page PDF stress test, measured through the running system.

Builds one large PDF like a month-end batch scan: invoices (some multi-page), each followed by
supporting pages (delivery note / terms) and with a share of pages rasterised (= scanned, needs OCR).
Uploads it, polls progress, then reports wall-clock time, per-page time, per-stage durations
(from the processing history) and segmentation/extraction accuracy against the known invoices.

usage: python eval/stress_test.py --pages 1000 --scanned 0.3
"""
import argparse
import io
import json
import random
import sys
import time
from pathlib import Path

import httpx
import pymupdf
from faker import Faker

sys.path.insert(0, str(Path(__file__).parent))
from generate_dataset import invoice_pdf_bytes, make_invoice  # noqa: E402
from scoring import inv_no_match, score_invoice  # noqa: E402

SUPPORT = ["DELIVERY NOTE\nGoods received in good condition.\nSigned: ____________",
           "TERMS AND CONDITIONS\nPayment is due within 30 days. Late payments incur 1.5% monthly interest.\n"
           "Goods remain property of the seller until paid in full."]


def build(pages_target: int, scanned_ratio: float, seed=11):
    rng = random.Random(seed)
    fake = Faker(); Faker.seed(seed)
    out = pymupdf.open()
    truth = []
    i = 0
    while out.page_count < pages_target:
        inv = make_invoice(fake, rng, i)
        src = pymupdf.open(stream=invoice_pdf_bytes(inv, i % 3, multipage=(i % 15 == 14)), filetype="pdf")
        start = out.page_count + 1
        scanned = rng.random() < scanned_ratio
        if scanned:  # rasterise the invoice pages -> image-only pages
            for p in src:
                pix = p.get_pixmap(dpi=150)
                pg = out.new_page(width=p.rect.width, height=p.rect.height)
                pg.insert_image(pg.rect, stream=pix.tobytes("png"))
        else:
            out.insert_pdf(src)
        for _ in range(rng.choice([1, 2, 3])):  # supporting pages
            if out.page_count >= pages_target:
                break
            pg = out.new_page()
            pg.insert_text((72, 90), rng.choice(SUPPORT), fontsize=11)
        truth.append({**inv.truth(), "_start": start, "_scanned": scanned})
        i += 1
    buf = io.BytesIO()
    out.save(buf, garbage=3, deflate=True)
    return buf.getvalue(), truth


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--key", default="change-me-dev-key")
    ap.add_argument("--pages", type=int, default=1000)
    ap.add_argument("--scanned", type=float, default=0.3)
    a = ap.parse_args()
    data, truth = build(a.pages, a.scanned)
    print(f"built {a.pages}-page PDF ({len(data) / 1e6:.1f} MB) with {len(truth)} invoices, "
          f"{sum(t['_scanned'] for t in truth)} scanned", flush=True)
    c = httpx.Client(base_url=a.api, headers={"X-API-Key": a.key}, timeout=300)
    t0 = time.time()
    doc = c.post("/api/documents", files=[("files", ("batch_1000_pages.pdf", data))]).json()["accepted"][0]
    while True:
        s = c.get(f"/api/documents/{doc['id']}/status").json()
        print(f"  {time.time() - t0:7.0f}s  {s['status']:<12} {s['progress']:.0%}  {s['stage']}", flush=True)
        if s["status"] not in ("queued", "processing"):
            break
        time.sleep(15)
    wall = time.time() - t0
    det = c.get(f"/api/documents/{doc['id']}").json()
    res = c.get(f"/api/documents/{doc['id']}/results").json()["invoices"]
    stages = {e["stage"]: e["duration_ms"] for e in det["events"] if e["duration_ms"]}
    matched, scores = 0, []
    for t in truth:
        cand = [p for p in res if inv_no_match(p.get("invoice_number"), t["invoice_number"])]
        if cand:
            matched += 1
            scores.append(score_invoice(cand[0], t))
    vals = [v for sc in scores for v in sc.values()]
    pages = c.get(f"/api/documents/{doc['id']}/pages").json()
    methods = {}
    for p in pages:
        methods[p["method"]] = methods.get(p["method"], 0) + 1
    rep = {"pages": s["page_count"], "invoices_in_pdf": len(truth), "invoices_extracted": len(res),
           "invoices_matched": matched, "segmentation_recall": round(100 * matched / len(truth), 1),
           "segmentation_precision": round(100 * matched / max(len(res), 1), 1),
           "field_accuracy_on_matched": round(100 * sum(vals) / max(len(vals), 1), 1),
           "status": s["status"], "wall_clock_s": round(wall, 1), "seconds_per_page": round(wall / s["page_count"], 3),
           "stage_ms": stages, "page_methods": methods,
           "needs_review": sum(r["review_status"] == "needs_review" for r in res)}
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / "stress_1000_pages.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
