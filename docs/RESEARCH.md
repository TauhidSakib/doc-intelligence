# Research and smoke tests: how the approach was chosen

I didn't pick tools by reputation. Each pipeline stage was chosen from what the
literature says *and then* a smoke test on labelled data. The scripts are in [`research/`](../research)
and can be re-run.

## 1. What the literature and benchmarks say

| Question | Finding | Sources |
|---|---|---|
| OCR→LLM vs vision-LLM for invoices | Vision LLMs lead on noisy/unseen layouts; OCR-then-LLM pipelines lose accuracy when OCR is noisy. Docling and similar parsers do well on clean, digital, templated documents. Most "benchmarks" are vendor blogs with small or synthetic sets. | [Invoice IE methods & evaluation (arXiv 2510.15727)](https://arxiv.org/pdf/2510.15727), [Hybrid OCR-LLM framework (arXiv 2510.10138)](https://arxiv.org/pdf/2510.10138), [OCR benchmark 2026 (Newtuple)](https://www.newtuple.com/post/ocr-benchmark-paddleocr-docling-llamaparse-surya) |
| PDF text extraction | PyMuPDF is consistently the fastest (≈0.16 s/doc) and matches heavier parsers for LLM input; Docling/Marker help with complex tables but are much slower. | [Docling tech report (arXiv 2501.17887)](https://arxiv.org/pdf/2501.17887), [8 PDF parsers benchmarked](https://levelup.gitconnected.com/i-benchmarked-8-pdf-parsers-for-llm-extraction-the-cheapest-one-won-2c9421bcfa96), [CUHK PDF tool comparison](https://scrp.econ.cuhk.edu.hk/blog/analysis/2026/07/31/pdf-processing) |
| OCR engine | PaddleOCR-family (RapidOCR = PP-OCR on ONNX) is more accurate on receipts/poor scans; Tesseract is far faster on CPU and fine on clean prints. | [PaddleOCR vs Tesseract on invoices (Hivenet)](https://www.hivenet.com/post/paddleocr-vs-tesseract-invoice-ocr), [Receipts benchmark](https://imagetotable.ai/references/tesseract-vs-paddleocr-receipt-benchmark), [RapidOCR](https://github.com/RapidAI/RapidOCR) |
| Avoiding hallucinated values | Strict schemas guarantee *shape*, not *truth*. Recommended: verify each value appears in the source (grounding), explicit null for missing, per-field confidence from external signals (not the model's self-report), validation with retry, human review for low confidence. | [Extraction hallucination detection (Nutrient)](https://www.nutrient.io/blog/extraction-hallucination-detection/), [LLM doc processing patterns](https://alivedise.github.io/backend-engineering-essentials/ai-backend-patterns/llm-powered-document-processing-and-information-extraction), [Trustworthiness scoring (arXiv 2603.18014)](https://arxiv.org/pdf/2603.18014), [JSON mode doesn't validate outputs](https://kubaik.github.io/json-mode-doesnt-validate-outputs/) |

**What I took from this:** a hybrid pipeline. Use the cheapest exact method first (text layer), escalate
only when needed (OCR cascade), constrain the LLM (schema), **verify it in code** (grounding,
arithmetic validation), and route uncertainty to people. Each claim was then tested:

## 2. Smoke test: OCR engine × preprocessing

Data: 20 synthetic scans at three degradation levels (rotation, blur, salt-and-pepper noise, JPEG
artefacts, low contrast) and 20 invoices from a **public labelled dataset**
([katanaml invoices](https://huggingface.co/datasets/katanaml-org/invoices-donut-data-v1)).
Metric: share of ground-truth key values (invoice no., amounts) that appear in the OCR text.
Script: `research/smoke_ocr.py`, `research/smoke_cascade.py`.

| Engine | easy | medium | hard | public | s / page |
|---|---|---|---|---|---|
| Tesseract | 92.5 % | 97.3 % | 0 % | 99.4 % | **0.15** |
| Tesseract + clean-up | 98.7 % | 91.7 % | 28.4 % | 99.4 % | 0.23 |
| RapidOCR | 100 % | 90.0 % | 34.8 % | 99.4 % | 0.68 |
| RapidOCR + clean-up | 100 % | 91.3 % | **71.0 %** | 99.4 % | 0.81 |
| **Cascade (chosen)**: Tesseract, fall back to RapidOCR + clean-up if conf < 80 | 92.5 % | **97.3 %** | **71.0 %** | **99.4 %** | 0.39 |

Tesseract's mean word confidence turned out to be a reliable gate: only 7 of 40 pages fell back.
The cascade gets the strongest result on every quality level except easy, where the extra 6 points come
from preprocessing that hurts medium scans. It also costs a third of "always RapidOCR".

## 3. Smoke test: which local LLM, and how to prompt it

Data: digital PDFs, scans of all qualities, public invoices. Metric: field-level exact accuracy.
Scripts: `research/smoke_llm.py` (naive prompt), `research/bench_pipeline.py` (real pipeline).

**Naive approach** (model converts formats itself, totals before line items):

| Model | Field accuracy | s / doc |
|---|---|---|
| qwen2.5 7B | 83.7 % | 19.3 |
| llama3.1 8B | 83.7 % | 20.2 |
| gemma2 9B | 83.7 % | 15.3 |
| mistral 7B | 76.9 % | 21.1 |

Error analysis showed three systematic problems, each fixed by a design change:

1. **Side-by-side blocks merged by OCR** ("Seller: X Client: Y" became one line). Fix:
   column-aware text reconstruction from word boxes keeps wide gaps as ` | `.
   Supplier/customer accuracy **67 % → 100 %**.
2. **Totals often returned as null.** Constrained decoding writes keys in schema order, and with
   totals before the line items the model "committed" before reading the table. Fix: schema in
   reading order (items, then totals). **Subtotal 6 % → 88 %, total 81 % → 94 %**, and **2× faster**
   (10 s vs 20 s per doc), because the model no longer hesitates.
3. **Format conversion errors** (European decimals, date order). Fix: the model copies values
   verbatim; deterministic code parses them and flags truly ambiguous dates.

**Final pipeline benchmark** (same 16 documents, after fixes):

| Model | Field accuracy | s / doc |
|---|---|---|
| **qwen2.5 7B (chosen)** | **90.0 %** | **10.1** |
| llama3.1 8B | 87.9 % | 12.1 |
| gemma2 9B | 87.1 % | 23.5 |

The remaining date errors in this small benchmark came from a dataset flaw (random day/month
order unrelated to locale). The generator now follows the issuer's locale, as real invoices do, and
truly ambiguous dates are flagged for review. The **full evaluation** is in
[`eval/results/REPORT.md`](../eval/results/REPORT.md).

## 4. Smoke test: should a vision LLM read poor scans?

The literature says vision models lead on noisy layouts. Tested on the 13 medium and hard scans
(the cases where OCR struggles): the same documents through the text pipeline vs. page images
sent to **qwen2.5-VL 7B** (local, via Ollama). Script: `research/bench_vision.py`.

| Path | Field accuracy (medium + hard scans) | s / doc |
|---|---|---|
| OCR text → qwen2.5 7B | 75.2 % | 18.9 |
| Page image → qwen2.5-VL 7B | **80.3 %** | 29.0 |
| Rules only (no LLM; the offline fallback) | 51.3 % | <1 |

Vision helps on the worst scans (for example 4/9 → 6/9 fields on one hard scan) and is never worse
on medium ones, but it is 1.5× slower. **Decision:** keep text as the default and use vision as a
*fallback* when OCR confidence is low (< 75) or the totals still don't reconcile after the retry
and the OCR escalation. The vision result replaces the text result only if it reconciles better
(`VISION_FALLBACK` is recorded on the invoice).

## 5. Other measured or tested decisions

* **Grounding:** in unit tests, values the model "invents" (a total that is not printed, a fake customer)
  are deleted and flagged `UNGROUNDED_VALUE`, never stored as facts.
* **Validation-guided retry:** when line items/subtotal/total don't reconcile, one retry with
  the concrete inconsistency is made, and it is kept only if it reconciles better.
* **OCR digit confusions:** in a worst-case scan, OCR read `275.00` as `27S.00`. Amount-shaped
  tokens are repaired (S→5, O→0, l→1, B→8); words are never touched.
* **OCR escalation:** when the arithmetic still fails after the retry, pages that were read by
  Tesseract alone are re-read with clean-up + RapidOCR (`OCR_ESCALATED`). This is the cascade
  again, triggered by a better signal than OCR confidence: the invoice's own maths.
* **Embeddings:** running `nomic-embed-text` through Ollama next to the chat model on a 16 GB
  laptop made embedding calls wait until they timed out (Ollama had to evict one model to load the
  other). In-process ONNX (fastembed, the same nomic-embed-text-v1.5 weights, quantised) takes
  about 20 ms per batch and ranks the same way. Sanity check: "medical supplies" → wound
  dressings, then nitrile gloves.
* **Spreadsheets** need no LLM: synonym + fuzzy header mapping handled renamed columns, title rows
  above the header, `;` delimiters and decimal commas exactly.

## 6. From the first to the final evaluation

The first full evaluation ([REPORT_baseline.md](../eval/results/REPORT_baseline.md)) was followed by
error analysis on every wrong field. Each fix below targets a cause that showed up in that analysis
and has a unit test.

| Cause found | Fix |
|---|---|
| Totals did not reconcile on some scans | Escalate OCR (clean-up + RapidOCR) when the arithmetic fails; vision fallback for poor scans |
| Line amounts unreadable on scans | Derive qty × price only if the lines then sum exactly to the printed subtotal |
| LLM dropped the last digit of an invoice number | Snap to the printed token |
| "BILL NO.INV108119": correct number rejected by token grounding | `.` and `:` count as separators; `/ - _` still join IDs |
| RapidOCR drops spaces ("January10,2026", "15Feb2026") | Date parser and grounding accept letter/digit boundaries |
| "Net worth / VAT / Gross worth" summary tables: subtotal left empty | Use total − tax only if that exact amount is printed |
| "1576,90" (decimal comma, no thousands separator) not recognised | Additional plain-number candidates for grounding |
| OCR ";" for "," ("1;492.04") | Repaired inside amount-shaped tokens only |

| Metric | First evaluation | Final |
|---|---|---|
| Field-level accuracy | 94.1 % | **97.3 %** |
| Invoices with every field correct | 74.5 % | **91.2 %** |
| Easy · medium · hard scans | 92.1 % · 90.5 % · 61.1 % | **100 % · 98.4 % · 64.8 %** |
| Public real-format invoices | 94.7 % | **98.6 %** |
| False arithmetic flags on clean invoices | 24.5 % | **13.2 %** |
| Multi-invoice segmentation (P · R) | 93.3 % · 93.3 % | **100 % · 100 %** |
| Processing time p50 · p95 | 24 s · 49 s | 23 s · 55 s |

The p95 rises slightly because the escalation steps run on the documents that need them.

One caution: the dataset is the same one used for error analysis, so these are development-set
numbers. Most of the fixes are general OCR or format rules rather than tuning to individual files,
and the public set (real formats, not generated by me) improved by as much as the synthetic one.


### 1000-page stress test

The first 1000-page run exposed a reliability bug rather than an accuracy one: the job outlived
Redis's 1-hour visibility timeout, was delivered a second time, and the duplicate reset the stored
results (only 95 of 341 invoices survived, segmentation recall 27.9 %). With a longer visibility
timeout and a per-document lock, the rerun found all 341 invoices (precision and recall 100 %),
extracted 99.7 % of fields correctly and took 4.4 s per page on a laptop.

### Stricter scoring, a held-out set, and three honesty fixes

Reviewing the 7 "false" arithmetic flags showed that 5 of them were **correct**: OCR had misread a
quantity (25 read as "3"), and the validator caught it. The scorer only compared line amounts, so it
missed the error. Line items are now scored on amount, quantity and unit price together. Three
changes followed:

| Change | Why |
|---|---|
| quantity × unit price ≠ amount counts as an arithmetic problem | triggers the self-correction retry, OCR escalation and vision re-read for misread quantities |
| a retry or vision re-read is kept only if it loses no values | a re-read could "reconcile" by dropping a total, hiding a genuine error (injected-error detection had fallen to 5/8) |
| on a digital text layer a printed line amount is never replaced | a wrong amount there is a real document error to flag, not an OCR misread to fix |
| unreadable quantity = amount ÷ unit price, whole numbers only, marked as derived | OCR turns a lone "1" into "T" |

Then a **held-out set** (71 files, seed 2027, never looked at while tuning) was evaluated:

| Metric | Development | Held-out |
|---|---|---|
| Field-level accuracy | 97.2 % | 96.3 % |
| Invoices with every field correct | 86.3 % | 84.2 % |
| Digital PDFs | 100 % | 100 % |
| Injected errors caught | 6/8 | 3/3 |
| False arithmetic flags | 5.7 % (was 13.2 %) | 3.4 % |

The gap is under one point. The two injected errors still missed are on hard scans, where the
values themselves are unreadable.
