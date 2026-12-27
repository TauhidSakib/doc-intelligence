"""Score Claude Opus 5.5 vs the local pipeline on the 12 hard scans (6 development + 6 held-out).
Claude's answers: research/results/claude_opus_hard12_predictions.json (Claude Opus 5.5 read each page image
directly; it never saw the labels). Local answers: the committed evaluation reports. Scoring: eval/scoring.py
(same strict rules as the main evaluation). Needs eval/holdout/labels.json (held-out set is not committed).
Run:  research/.venv/bin/python research/score_claude_hard12.py  ->  research/results/claude_opus_hard12.json
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from scoring import FIELDS, score_invoice  # noqa: E402

preds = json.loads((ROOT / "research/results/claude_opus_hard12_predictions.json").read_text())
out = {"n_invoices": 0, "claude": {f: [] for f in FIELDS}, "local": {f: [] for f in FIELDS},
       "claude_exact": [], "local_exact": [], "documents": []}
for tag, root, rep in (("d", "eval/dataset", "eval/results/report.json"), ("h", "eval/holdout", "eval/results/holdout/report.json")):
    labels = json.loads((ROOT / root / "labels.json").read_text())
    local = {d["file"]: d for d in json.loads(subprocess.check_output(["git", "-C", str(ROOT), "show", f"HEAD:{rep}"]))["documents"]}
    for name, lab in labels.items():
        if not (name.startswith("scanned/") and "_hard" in name):
            continue
        key = f"scanned/{tag}_{name.split('/')[1]}"
        sc = score_invoice(preds[key], lab["invoices"][0])
        lerr = set(local[name].get("field_errors", []))
        out["n_invoices"] += 1
        for f in sc:
            out["claude"][f].append(sc[f])
            out["local"][f].append(f not in lerr)
        out["claude_exact"].append(all(sc.values()))
        out["local_exact"].append(all(f not in lerr for f in sc))
        out["documents"].append({"file": key, "claude_errors": [f for f, v in sc.items() if not v], "local_errors": sorted(lerr)})
pct = lambda v: round(100 * sum(v) / len(v), 1)  # noqa: E731
summary = {"n_invoices": out["n_invoices"],
           "claude_model": "claude-opus-5-5", "local_model": "ollama:qwen2.5:7b (+ qwen2.5vl:7b fallback)",
           "per_field": {f: {"claude": pct(out["claude"][f]), "local": pct(out["local"][f])} for f in FIELDS if out["claude"][f]},
           "field_accuracy": {"claude": pct(sum(out["claude"].values(), [])), "local": pct(sum(out["local"].values(), []))},
           "invoices_fully_correct": {"claude": pct(out["claude_exact"]), "local": pct(out["local_exact"])},
           "documents": out["documents"]}
(ROOT / "research/results/claude_opus_hard12.json").write_text(json.dumps(summary, indent=2))
print(json.dumps({k: v for k, v in summary.items() if k != "documents"}, indent=1))
