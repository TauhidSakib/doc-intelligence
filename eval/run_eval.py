"""End-to-end evaluation THROUGH THE RUNNING SYSTEM (API + worker + DB + LLM).

1. uploads every file of the labelled dataset via POST /api/documents
2. waits for background processing to finish
3. pulls results via the API and scores them against ground truth
4. writes eval/results/report.json + eval/results/REPORT.md

Metrics: field-level extraction accuracy (overall / per field / per document group),
document exact-match rate, segmentation precision/recall on multi-invoice PDFs,
processing time (mean / p50 / p95 per document and per page), document success rate,
failure rate, corrupt-file handling, validation-error detection (injected errors),
duplicate detection and PDF<->Excel cross-verification detection.

usage: python eval/run_eval.py --api http://localhost:8000 --key change-me-dev-key
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from scoring import FIELDS, inv_no_match, score_invoice  # noqa: E402

ROOT = Path(__file__).parent


def parse_amount(s):
    import re
    if s is None:
        return None
    s = re.sub(r"[^\d,.\-]", "", str(s))
    if "," in s and s.rfind(",") > s.rfind("."):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def public_labels(folder: Path) -> dict:
    out = {}
    for p in sorted(folder.glob("*.json")):
        g = json.loads(p.read_text())["gt_parse"]
        h, s = g["header"], g["summary"]
        out[f"public/{p.stem}.png"] = {"type": "invoice", "group": "public (real-format scans)", "invoices": [{
            "invoice_number": h["invoice_no"],
            "invoice_date": datetime.strptime(h["invoice_date"], "%m/%d/%Y").date().isoformat(),
            "supplier_name": h["seller"], "customer_name": h["client"],
            "subtotal": parse_amount(s.get("total_net_worth")), "tax": parse_amount(s.get("total_vat")),
            "total": parse_amount(s.get("total_gross_worth")),
            "line_items": [{"amount": parse_amount(i.get("item_net_worth")), "amount_alt": parse_amount(i.get("item_gross_worth"))}
                           for i in g["items"]]}]}
    return out


def group_of(name: str, lab: dict) -> str:
    if "group" in lab:
        return lab["group"]
    if name.startswith("digital/"):
        return "digital PDF"
    if name.startswith("scanned/"):
        return f"scanned ({lab.get('quality')})"
    if name.startswith("multi/"):
        return "multi-invoice PDF"
    if name.startswith("sheets/"):
        return "spreadsheet"
    return "corrupt"


def pct(x):
    return round(100 * x, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--key", default="change-me-dev-key")
    ap.add_argument("--dataset", default=str(ROOT / "dataset"))
    ap.add_argument("--timeout", type=int, default=7200)
    ap.add_argument("--out", default=str(ROOT / "results"), help="where report.json / REPORT.md go")
    a = ap.parse_args()
    H = {"X-API-Key": a.key}
    ds = Path(a.dataset)
    labels = json.loads((ds / "labels.json").read_text())
    if (ds / "public").exists():
        labels.update(public_labels(ds / "public"))
    c = httpx.Client(base_url=a.api, headers=H, timeout=120)
    llm = c.get("/health").json().get("llm")

    # ---------------------------------------------------------------- upload (spreadsheets last so that
    # register<->PDF cross checks run against already-extracted PDFs, like a real month-end)
    order = sorted(labels, key=lambda n: (n.startswith("sheets/"), n))
    ids: dict[str, str] = {}
    t_start = time.time()
    for i in range(0, len(order), 10):
        batch = order[i:i + 10]
        files = [("files", (Path(n).name if not n.startswith("digital/inv_003_resent") else "inv_003_resent.pdf",
                            (ds / n).read_bytes())) for n in batch]
        r = c.post("/api/documents", files=files)
        r.raise_for_status()
        body = r.json()
        for n, d in zip([b for b in batch if Path(b).suffix.lower() in
                         {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}], body["accepted"]):
            ids[n] = d["id"]
    print(f"uploaded {len(ids)} files", flush=True)

    # ---------------------------------------------------------------- wait
    while True:
        sts = {n: c.get(f"/api/documents/{i}/status").json() for n, i in ids.items()}
        pending = [n for n, s in sts.items() if s["status"] in ("queued", "processing")]
        print(f"  {len(ids) - len(pending)}/{len(ids)} done", flush=True)
        if not pending or time.time() - t_start > a.timeout:
            break
        time.sleep(10)
    wall = time.time() - t_start

    # ---------------------------------------------------------------- score
    per_field: dict[str, list[bool]] = {f: [] for f in FIELDS}
    per_group: dict[str, dict[str, list[bool]]] = {}
    exact, docs_out, seg = [], [], {"gt": 0, "pred": 0, "matched": 0}
    val = {"injected": 0, "detected": 0, "clean": 0, "false_flags": 0}
    for n, lab in labels.items():
        s = sts.get(n)
        if s is None:
            continue
        g = group_of(n, lab)
        res = c.get(f"/api/documents/{ids[n]}/results").json()
        detail = c.get(f"/api/documents/{ids[n]}").json()
        entry = {"file": n, "group": g, "status": s["status"], "processing_ms": s["processing_ms"],
                 "pages": s["page_count"], "error": s["error"]}
        if lab["type"] in ("invoice", "invoice_batch"):
            preds = res["invoices"]
            gts = lab["invoices"]
            seg["gt"] += len(gts) if lab["type"] == "invoice_batch" else 0
            seg["pred"] += len(preds) if lab["type"] == "invoice_batch" else 0
            doc_scores = []
            for gt in gts:
                cand = [p for p in preds if inv_no_match(p.get("invoice_number"), gt["invoice_number"])]
                p = cand[0] if cand else (preds[0] if lab["type"] == "invoice" and preds else {})
                if lab["type"] == "invoice_batch" and cand:
                    seg["matched"] += 1
                sc = score_invoice(p, gt)
                doc_scores.append(sc)
                for k, v in sc.items():
                    per_field[k].append(v)
                    per_group.setdefault(g, {}).setdefault(k, []).append(v)
                exact.append(all(sc.values()))
            entry["field_errors"] = sorted({k for sc in doc_scores for k, v in sc.items() if not v})
            # validation detection on injected arithmetic errors
            codes = {i["code"] for inv in detail["invoices"] for i in inv["issues"]}
            inj = lab.get("injected_errors") or []
            if inj:
                val["injected"] += 1
                if codes & {"TOTAL_MISMATCH", "LINE_ITEMS_SUM_MISMATCH", "LINE_ITEM_MATH"}:
                    val["detected"] += 1
            elif lab["type"] == "invoice" and not n.startswith("public/"):
                val["clean"] += 1
                if codes & {"TOTAL_MISMATCH", "LINE_ITEMS_SUM_MISMATCH", "LINE_ITEM_MATH"}:
                    val["false_flags"] += 1
            entry["issues"] = sorted(codes)
        elif lab["type"] == "register":
            entry["rows_extracted"] = len(res["invoices"])
            entry["rows_expected"] = lab["rows"]
        docs_out.append(entry)

    # duplicates: the re-sent invoice must be flagged
    dup_doc = c.get(f"/api/documents/{ids['digital/inv_003_resent.pdf']}").json()
    dup_flagged = any(i["code"] == "DUPLICATE_INVOICE" for inv in dup_doc["invoices"] for i in inv["issues"])
    # cross verification: register rows that were deliberately altered must be detected
    rep = c.get("/api/cross-verification").json()
    reg_lab = labels["sheets/ap_register.xlsx"]
    expected_mism = {x for x in reg_lab["pdf_mismatches"]}
    from scoring import _nz
    mism_found = {p["a"]["invoice_number"] for p in rep["pairs"] if p["kind"] == "document-register" and p["status"] == "mismatch"
                  and any(d["field"] == "total" for d in p["differences"])}
    mism_found_n = {_nz(x).lstrip("0") for x in mism_found if x}
    cross_recall = sum(_nz(x).lstrip("0") in mism_found_n for x in expected_mism) / max(len(expected_mism), 1)
    dr_pairs = [p for p in rep["pairs"] if p["kind"] == "document-register"]
    unexpected = [p for p in dr_pairs if p["status"] == "mismatch" and _nz(p["a"]["invoice_number"]).lstrip("0")
                  not in {_nz(x).lstrip("0") for x in expected_mism}]

    valid = [d for d in docs_out if d["group"] != "corrupt"]
    corrupt = [d for d in docs_out if d["group"] == "corrupt"]
    ok = [d for d in valid if d["status"] in ("completed", "needs_review")]
    times = [d["processing_ms"] / 1000 for d in ok if d["processing_ms"]]
    per_page = [d["processing_ms"] / 1000 / d["pages"] for d in ok if d["processing_ms"] and d["pages"]]
    all_vals = [v for vs in per_field.values() for v in vs]
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "system": {"llm": llm, "api": a.api},
        "dataset": {"files": len(labels), "valid_files": len(valid), "corrupt_files": len(corrupt),
                    "invoices_scored": len(exact), "groups": sorted({d["group"] for d in docs_out})},
        "extraction": {
            "field_accuracy_overall": pct(sum(all_vals) / len(all_vals)),
            "per_field": {k: pct(sum(v) / len(v)) for k, v in per_field.items() if v},
            "per_group": {g: {"overall": pct(sum(x for v in fs.values() for x in v) / sum(len(v) for v in fs.values())),
                              **{k: pct(sum(v) / len(v)) for k, v in fs.items()}} for g, fs in sorted(per_group.items())},
            "invoice_exact_match_rate": pct(sum(exact) / len(exact)),
            "segmentation": {"gt_invoices_in_batches": seg["gt"], "predicted": seg["pred"], "matched": seg["matched"],
                             "recall": pct(seg["matched"] / max(seg["gt"], 1)), "precision": pct(seg["matched"] / max(seg["pred"], 1))},
        },
        "reliability": {
            "document_success_rate": pct(len(ok) / len(valid)),
            "document_failure_rate": pct(1 - len(ok) / len(valid)),
            "failed_valid_documents": [d["file"] for d in valid if d not in ok],
            "corrupt_files_rejected_cleanly": f"{sum(d['status'] == 'failed' and bool(d['error']) for d in corrupt)}/{len(corrupt)}",
            "needs_review_share": pct(sum(d["status"] == "needs_review" for d in ok) / max(len(ok), 1)),
        },
        "performance": {
            "wall_clock_s_all_files": round(wall, 1),
            "doc_seconds_mean": round(st.mean(times), 2), "doc_seconds_p50": round(st.median(times), 2),
            "doc_seconds_p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 2),
            "seconds_per_page_mean": round(st.mean(per_page), 2),
        },
        "validation": {
            "injected_error_docs": val["injected"], "detected": val["detected"],
            "error_detection_recall": pct(val["detected"] / max(val["injected"], 1)),
            "clean_docs": val["clean"], "false_arithmetic_flags": val["false_flags"],
            "false_flag_rate": pct(val["false_flags"] / max(val["clean"], 1)),
            "duplicate_resent_invoice_flagged": dup_flagged,
        },
        "cross_verification": {"summary": rep["summary"], "expected_register_mismatches": sorted(expected_mism),
                               "detected": sorted(mism_found), "recall": pct(cross_recall),
                               "unexpected_mismatch_pairs": len(unexpected),
                               "unexpected_examples": [{"invoice": p["a"]["invoice_number"], "diffs": p["differences"]} for p in unexpected[:10]]},
        "documents": docs_out,
    }
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str))
    (out / "REPORT.md").write_text(render_md(report))
    print(render_md(report))


def render_md(r: dict) -> str:
    e, rel, perf, v, cv = r["extraction"], r["reliability"], r["performance"], r["validation"], r["cross_verification"]
    L = [f"# Evaluation report", "", f"Generated {r['generated_at']} · LLM `{r['system']['llm']}` · measured end-to-end through the API.", "",
         f"Dataset: {r['dataset']['files']} files ({r['dataset']['valid_files']} valid, {r['dataset']['corrupt_files']} deliberately corrupt), "
         f"{r['dataset']['invoices_scored']} invoices scored field-by-field.", "",
         "## Headline", "", "| Metric | Value |", "|---|---|",
         f"| Field-level extraction accuracy | **{e['field_accuracy_overall']}%** |",
         f"| Invoices with every field correct | {e['invoice_exact_match_rate']}% |",
         f"| Document success rate | {rel['document_success_rate']}% |",
         f"| Document failure rate | {rel['document_failure_rate']}% |",
         f"| Corrupt files rejected cleanly | {rel['corrupt_files_rejected_cleanly']} |",
         f"| Processing time / document (mean · p50 · p95) | {perf['doc_seconds_mean']} s · {perf['doc_seconds_p50']} s · {perf['doc_seconds_p95']} s |",
         f"| Processing time / page (mean) | {perf['seconds_per_page_mean']} s |",
         f"| Injected arithmetic errors detected | {v['detected']}/{v['injected_error_docs']} ({v['error_detection_recall']}%) |",
         f"| False arithmetic flags on clean invoices | {v['false_arithmetic_flags']}/{v['clean_docs']} ({v['false_flag_rate']}%) |",
         f"| Re-sent duplicate invoice flagged | {'yes' if v['duplicate_resent_invoice_flagged'] else 'NO'} |",
         f"| PDF↔Excel register mismatches detected | {len(cv['detected'])}/{len(cv['expected_register_mismatches'])} ({cv['recall']}%) |",
         f"| Multi-invoice PDF segmentation (precision · recall) | {e['segmentation']['precision']}% · {e['segmentation']['recall']}% |",
         "", "## Accuracy per field", "", "| Field | Accuracy |", "|---|---|"]
    L += [f"| {k} | {val}% |" for k, val in e["per_field"].items()]
    L += ["", "## Accuracy per document group", "", "| Group | Overall | " + " | ".join(FIELDS) + " |", "|---|---|" + "---|" * len(FIELDS)]
    for g, fs in e["per_group"].items():
        L.append(f"| {g} | **{fs['overall']}%** | " + " | ".join(f"{fs[k]}%" if k in fs else "n/a" for k in FIELDS) + " |")
    L += ["", "## Errors that remain", ""]
    errs = [d for d in r["documents"] if d.get("field_errors")]
    L += [f"- `{d['file']}` ({d['group']}): {', '.join(d['field_errors'])}" for d in errs] or ["- none"]
    if rel["failed_valid_documents"]:
        L += ["", "Failed valid documents: " + ", ".join(rel["failed_valid_documents"])]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
