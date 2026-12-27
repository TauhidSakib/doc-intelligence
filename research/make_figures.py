"""Figures for docs/RESULTS.md. Every number is measured:
* research smoke tests: values from the tables in docs/RESEARCH.md (produced by the scripts in research/)
* evaluation: read from eval/results/report.json, eval/results/holdout/report.json, report_baseline.json,
  stress_1000_pages.json
Run:  research/.venv/bin/python research/make_figures.py   ->  docs/figures/*.png
"""
import json
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

# reference palette (validated: slots 1-2 light mode; orange gets direct labels)
BLUE, ORANGE, GREY = "#257de0", "#f47230", "#c8ccd4"
INK, INK2, GRID = "#191919", "#666666", "#e6e8ec"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10.5, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.titlesize": 12.5, "axes.titleweight": "bold",
    "axes.titlecolor": INK, "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "figure.dpi": 100, "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.facecolor": "white",
})


def report(path: str, committed=True) -> dict:
    """The committed version is what README/RESEARCH quote."""
    if committed:
        try:
            return json.loads(subprocess.check_output(["git", "-C", str(ROOT), "show", f"HEAD:{path}"]))
        except subprocess.CalledProcessError:
            pass
    return json.loads((ROOT / path).read_text())


def note(fig, text, y=-0.02):
    fig.text(0.0, y, text, ha="left", va="top", fontsize=8.5, color=INK2)


def save(fig, name):
    fig.savefig(OUT / name)
    plt.close(fig)
    print("wrote", name)


# ---------------------------------------------------------------- Fig 1: local LLM choice
naive = {"qwen2.5 7B": (19.3, 83.7), "llama3.1 8B": (20.2, 83.7), "gemma2 9B": (15.3, 83.7), "mistral 7B": (21.1, 76.9)}
final = {"qwen2.5 7B": (10.1, 90.0), "llama3.1 8B": (12.1, 87.9), "gemma2 9B": (23.5, 87.1)}
fig, ax = plt.subplots(figsize=(7.4, 4.3))
for d, col, lab in ((naive, ORANGE, "Naive prompt"), (final, BLUE, "Final pipeline")):
    xs, ys = zip(*d.values())
    ax.scatter(xs, ys, s=70, color=col, edgecolor="white", linewidth=2, zorder=3, label=lab)
offs = {("Naive prompt", "qwen2.5 7B"): (6, -13), ("Naive prompt", "llama3.1 8B"): (6, 5),
        ("Naive prompt", "gemma2 9B"): (-8, 7)}
for d, lab in ((naive, "Naive prompt"), (final, "Final pipeline")):
    for m, (x, y) in d.items():
        dx, dy = offs.get((lab, m), (7, 4))
        ax.annotate(m, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=9, color=INK,
                    ha="right" if dx < 0 else "left")
for m in final:
    (x0, y0), (x1, y1) = naive[m], final[m]
    ax.annotate("", (x1, y1), (x0, y0), arrowprops=dict(arrowstyle="->", color=GREY, lw=1.2), zorder=1)
ax.set_xlabel("Seconds per document (lower is better)")
ax.set_ylabel("Field-level accuracy (%)")
ax.set_ylim(74, 93); ax.set_xlim(8, 26)
ax.set_title("Fig. 1  Local LLM comparison: pipeline design matters more than the model")
ax.legend(frameon=False, loc="lower left")
note(fig, "Same 16 documents (digital, scanned, public). Arrows: naive prompt → final pipeline (reading-order schema,\n"
          "column-aware OCR text, verbatim copying). qwen2.5 7B chosen: most accurate and fastest. Source: docs/RESEARCH.md §3.")
save(fig, "fig1_llm_comparison.png")

# ---------------------------------------------------------------- Fig 2: OCR engine x preprocessing
cfg = ["Tesseract", "Tesseract + clean-up", "RapidOCR", "RapidOCR + clean-up", "Cascade (chosen)"]
vals = {"Easy scans": [92.5, 98.7, 100, 100, 92.5], "Medium scans": [97.3, 91.7, 90.0, 91.3, 97.3],
        "Hard scans": [0, 28.4, 34.8, 71.0, 71.0], "Public invoices": [99.4] * 5}
speed = [0.15, 0.23, 0.68, 0.81, 0.39]
fig, axes = plt.subplots(1, 5, figsize=(12.5, 3.6), sharey=True, gridspec_kw={"width_ratios": [1, 1, 1, 1, 0.8]})
for ax, (g, v) in zip(axes, list(vals.items()) + [("Seconds / page", speed)]):
    cols = [BLUE if c.startswith("Cascade") else GREY for c in cfg]
    ax.barh(range(len(cfg)), v, color=cols, height=0.62)
    for i, x in enumerate(v):
        ax.text(x + (0.015 if g.startswith("Sec") else 1.5), i, f"{x:.2f}" if g.startswith("Sec") else f"{x:.0f}%",
                va="center", fontsize=8.5, color=INK if cols[i] == BLUE else INK2)
    ax.set_title(g, fontsize=10.5); ax.grid(axis="y", visible=False)
    ax.set_xlim(0, 1.0 if g.startswith("Sec") else 118)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
axes[0].set_yticks(range(len(cfg)), cfg); axes[0].invert_yaxis()
fig.suptitle("Fig. 2  OCR engine × preprocessing: share of key values recovered in the OCR text",
             x=0.0, ha="left", fontsize=12.5, fontweight="bold", color=INK)
note(fig, "20 synthetic scans at three degradation levels + 20 public labelled invoices. The cascade runs fast Tesseract first and falls back to\n"
          "RapidOCR with image clean-up only when confidence < 80: best on medium, hard and public invoices at half the cost of always using\nRapidOCR + clean-up (plain RapidOCR scores higher on easy scans).")
fig.tight_layout()
save(fig, "fig2_ocr_cascade.png")

# ---------------------------------------------------------------- Fig 3: vision vs text on poor scans
paths = ["Rules only (offline fallback)", "OCR text → qwen2.5 7B", "Page image → qwen2.5-VL 7B"]
acc = [51.3, 75.2, 80.3]; sec = ["< 1 s/doc", "18.9 s/doc", "29.0 s/doc"]
fig, ax = plt.subplots(figsize=(7.4, 2.8))
ax.barh(paths, acc, color=[GREY, GREY, BLUE], height=0.55)
for i, (a, s) in enumerate(zip(acc, sec)):
    ax.text(a + 1, i, f"{a:.1f}%   ·   {s}", va="center", fontsize=9.5, color=INK)
ax.set_xlim(0, 105); ax.grid(axis="y", visible=False); ax.set_xlabel("Field-level accuracy on medium + hard scans (%)")
ax.set_title("Fig. 3  Reading poor scans: a local vision model beats OCR text")
note(fig, "13 medium and hard scans. Result: vision is used as a fallback only for low-quality pages (it is slower), and every value it\n"
          "returns must still be found in the OCR text (grounding). Source: docs/RESEARCH.md §4.", y=-0.1)
save(fig, "fig3_vision_fallback.png")

# ---------------------------------------------------------------- Fig 4: first vs final evaluation
first, fin = report("eval/results/report_baseline.json", committed=False), report("eval/results/report.json")
def g(r, *k):
    for x in k:
        r = r[x]
    return r
rows = [
    ("Field-level accuracy", g(first, "extraction", "field_accuracy_overall"), g(fin, "extraction", "field_accuracy_overall"), True),
    ("Public real-format invoices", g(first, "extraction", "per_group", "public (real-format scans)", "overall"),
     g(fin, "extraction", "per_group", "public (real-format scans)", "overall"), True),
    ("Invoices with every field correct", g(first, "extraction", "invoice_exact_match_rate"), g(fin, "extraction", "invoice_exact_match_rate"), True),
    ("Hard scans", g(first, "extraction", "per_group", "scanned (hard)", "overall"), g(fin, "extraction", "per_group", "scanned (hard)", "overall"), True),
    ("False arithmetic flags (lower is better)", g(first, "validation", "false_flag_rate"), g(fin, "validation", "false_flag_rate"), False),
]
fig, ax = plt.subplots(figsize=(7.6, 3.6))
for i, (lab, a, b, up) in enumerate(rows):
    ax.plot([a, b], [i, i], color=GREY, lw=2.2, zorder=1)
    ax.scatter([a], [i], s=60, color=ORANGE, edgecolor="white", linewidth=2, zorder=3)
    ax.scatter([b], [i], s=70, color=BLUE, edgecolor="white", linewidth=2, zorder=3)
    lo, hi = (a, b) if a < b else (b, a)
    ax.text(lo - 1.2, i, f"{lo:.1f}", ha="right", va="center", fontsize=9, color=INK2 if lo == a else INK)
    ax.text(hi + 1.2, i, f"{hi:.1f}", ha="left", va="center", fontsize=9, color=INK if hi == b else INK2)
ax.set_yticks(range(len(rows)), [r[0] for r in rows]); ax.invert_yaxis()
ax.set_xlim(-6, 112); ax.grid(axis="y", visible=False); ax.set_xlabel("%")
ax.scatter([], [], s=60, color=ORANGE, label="First evaluation"); ax.scatter([], [], s=70, color=BLUE, label="Final")
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=9.5)
ax.set_title("Fig. 4  Error analysis loop: first → final evaluation", pad=26)
note(fig, "97 files, 102 invoices, end-to-end through the API. Each fix came from reading the errors (docs/RESEARCH.md §6), and the final\n"
          "scoring is stricter (a line item counts only if amount, quantity and unit price all match).")
save(fig, "fig4_first_vs_final.png")

# ---------------------------------------------------------------- Fig 5: development vs held-out by document type
dev, hold = report("eval/results/report.json"), report("eval/results/holdout/report.json")
groups = [("digital PDF", "Digital PDF"), ("multi-invoice PDF", "Multi-invoice PDF"), ("scanned (easy)", "Easy scans"),
          ("scanned (medium)", "Medium scans"), ("scanned (hard)", "Hard scans")]
fig, ax = plt.subplots(figsize=(8.2, 3.9))
w = 0.36
for j, (r, col, lab) in enumerate(((dev, BLUE, "Development set"), (hold, ORANGE, "Held-out set (unseen, new seed)"))):
    ys = [r["extraction"]["per_group"][k]["overall"] for k, _ in groups]
    xs = [i + (j - 0.5) * (w + 0.03) for i in range(len(groups))]
    ax.bar(xs, ys, width=w, color=col, label=lab)
    for x, y in zip(xs, ys):
        ax.text(x, y + 1.2, f"{y:.0f}", ha="center", fontsize=8.5, color=INK)
ax.set_xticks(range(len(groups)), [n for _, n in groups]); ax.set_ylim(0, 112); ax.set_ylabel("Field-level accuracy (%)")
ax.grid(axis="x", visible=False)
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=9.5)
ax.set_title(f"Fig. 5  Generalisation: {dev['extraction']['field_accuracy_overall']:.1f}% development vs "
             f"{hold['extraction']['field_accuracy_overall']:.1f}% held-out overall", pad=26)
note(fig, "The held-out set (71 files) was generated with a different random seed after development froze, and never used for tuning.\n"
          "Digital and multi-invoice PDFs are perfect on both; heavily degraded scans remain the honest limitation (OCR is the bottleneck).")
save(fig, "fig5_dev_vs_holdout.png")

# ---------------------------------------------------------------- Fig 6: per-field accuracy
pf = dev["extraction"]["per_field"]; pfh = hold["extraction"]["per_field"]
names = {"invoice_number": "Invoice number", "invoice_date": "Invoice date", "supplier_name": "Supplier", "customer_name": "Customer",
         "currency": "Currency", "subtotal": "Subtotal", "tax": "Tax", "total": "Total", "line_items": "Line items (all of qty, price, amount)"}
keys = list(names)
fig, ax = plt.subplots(figsize=(7.6, 4.0))
for i, k in enumerate(keys):
    ax.plot([pf[k], pfh[k]], [i, i], color=GREY, lw=2, zorder=1)
for j, (d, col, lab) in enumerate(((pf, BLUE, "Development"), (pfh, ORANGE, "Held-out"))):
    ax.scatter([d[k] for k in keys], range(len(keys)), s=64, color=col, edgecolor="white", linewidth=2, zorder=3, label=lab)
for i, k in enumerate(keys):
    lo, hi = sorted((pf[k], pfh[k]))
    ax.text(lo - 0.5, i, f"{lo:.1f}", ha="right", va="center", fontsize=8.5, color=INK)
    if hi != lo:
        ax.text(hi + 0.5, i, f"{hi:.1f}", ha="left", va="center", fontsize=8.5, color=INK)
ax.set_yticks(range(len(keys)), [names[k] for k in keys]); ax.invert_yaxis()
ax.set_xlim(84, 103); ax.grid(axis="y", visible=False); ax.set_xlabel("Accuracy (%) - axis starts at 84")
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=9.5)
ax.set_title("Fig. 6  Accuracy per field", pad=26)
note(fig, "Line items are scored strictly: a line counts only if amount, quantity and unit price all match the ground truth.")
save(fig, "fig6_per_field.png")

# ---------------------------------------------------------------- Fig 7: 1000-page stress test
st = report("eval/results/stress_1000_pages.json")
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.2), gridspec_kw={"width_ratios": [1.15, 1]})
stages = st["stage_ms"]; tot = sum(stages.values())
lab_s = {"text extraction / OCR": "Text extraction / OCR", "segmentation": "Invoice segmentation", "AI extraction + validation": "AI extraction + validation", "embeddings": "Search index (embeddings)"}
order = sorted(stages, key=lambda k: -stages[k])
a1.barh([lab_s[k] for k in order], [100 * stages[k] / tot for k in order], color=[BLUE] + [GREY] * 3, height=0.55)
for i, k in enumerate(order):
    p = 100 * stages[k] / tot
    a1.text(p + 1, i, f"{p:.1f}%  ({stages[k] / 60000:.1f} min)" if p >= 0.1 else "< 0.1%", va="center", fontsize=8.5, color=INK)
a1.invert_yaxis(); a1.set_xlim(0, 125); a1.grid(axis="y", visible=False); a1.set_xticks([])
a1.spines["bottom"].set_visible(False)
a1.set_title("Where the time goes (share of processing time)", fontsize=10.5)
pm = st["page_methods"]
plab = {"text_layer": "Digital text layer", "tesseract": "OCR: Tesseract", "rapidocr": "OCR: RapidOCR (escalated)"}
a2.barh([plab[k] for k in pm], list(pm.values()), color=GREY, height=0.55)
for i, v in enumerate(pm.values()):
    a2.text(v + 10, i, f"{v} pages", va="center", fontsize=8.5, color=INK)
a2.invert_yaxis(); a2.set_xlim(0, 1150); a2.grid(axis="y", visible=False); a2.set_xticks([])
a2.spines["bottom"].set_visible(False)
a2.set_title("How each page was read", fontsize=10.5)
fig.suptitle(f"Fig. 7  1000-page PDF stress test: {st['invoices_matched']}/{st['invoices_in_pdf']} invoices found, "
             f"{st['field_accuracy_on_matched']}% fields correct, {st['seconds_per_page']:.1f} s/page on a laptop",
             x=0.0, ha="left", fontsize=12.5, fontweight="bold", color=INK)
note(fig, "One PDF, 1000 pages (digital and scanned pages mixed), processed as a single background job. OCR runs only where a page has no usable text layer;\n"
          "the local LLM dominates the time, so a GPU server or a cloud model scales throughput without code changes.")
fig.tight_layout()
save(fig, "fig7_stress_1000_pages.png")

# ---------------------------------------------------------------- Fig 8: local vs Claude Opus 5.5 on the hardest scans
cl = json.loads((ROOT / "research/results/claude_opus_hard12.json").read_text())
names8 = {"invoice_number": "Invoice number", "invoice_date": "Invoice date", "supplier_name": "Supplier",
          "customer_name": "Customer", "currency": "Currency", "subtotal": "Subtotal", "tax": "Tax", "total": "Total",
          "line_items": "Line items (qty, price, amount)"}
rows8 = [(names8[k], cl["per_field"][k]["local"], cl["per_field"][k]["claude"]) for k in names8]
rows8.append(("Invoices with every field correct", cl["invoices_fully_correct"]["local"], cl["invoices_fully_correct"]["claude"]))
fig, ax = plt.subplots(figsize=(8.2, 5.0))
h = 0.36
for i, (lab, lo, cv) in enumerate(rows8):
    ax.barh(i - h / 2 - 0.02, lo, height=h, color=BLUE)
    ax.barh(i + h / 2 + 0.02, cv, height=h, color=ORANGE)
    ax.text(lo + 1, i - h / 2 - 0.02, f"{lo:.0f}", va="center", fontsize=8.5, color=INK)
    ax.text(cv + 1, i + h / 2 + 0.02, f"{cv:.0f}", va="center", fontsize=8.5, color=INK)
ax.axhline(len(rows8) - 1.5, color=GRID, lw=1)
ax.set_yticks(range(len(rows8)), [r[0] for r in rows8]); ax.invert_yaxis()
ax.set_xlim(0, 112); ax.grid(axis="y", visible=False); ax.set_xlabel("% correct")
from matplotlib.patches import Patch  # noqa: E402
ax.legend(handles=[Patch(color=BLUE, label=f"Local qwen2.5 7B (free, offline): {cl['field_accuracy']['local']:.1f}% of fields"),
                   Patch(color=ORANGE, label=f"Claude Opus 5.5: {cl['field_accuracy']['claude']:.1f}% of fields")],
          frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=1, fontsize=9.5)
ax.set_title(f"Fig. 8  The hardest scans: local model vs Claude Opus 5.5 ({cl['n_invoices']} invoices)", pad=44)
note(fig, "The 12 most degraded scans (6 development + 6 held-out). Claude Opus 5.5 read each page image directly, run from a Claude Code session\n"
          "(not through the app's pipeline; it never saw the labels). The app's built-in Claude option (VISION_MODEL=anthropic:claude-opus-5-5) calls the\n"
          "same model. Same strict scoring (eval/scoring.py). Small sample: a strong signal, not a precise rate. Reproduce: research/score_claude_hard12.py")
save(fig, "fig8_local_vs_claude_hard_scans.png")
