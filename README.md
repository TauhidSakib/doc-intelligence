# DocIntel: AI-Powered Document Intelligence System

[![CI](https://github.com/TauhidSakib/doc-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/TauhidSakib/doc-intelligence/actions/workflows/ci.yml)

Built by **Tauhidur Rahman Sakib** · [Portfolio](https://agentsplayground.me) · [GitHub](https://github.com/TauhidSakib)

**Live demo (read-only):** [tauhidsakib.github.io/doc-intelligence](https://tauhidsakib.github.io/doc-intelligence/). It is the real web UI showing
the saved results of the 8 sample documents processed by the full pipeline. Uploading, editing and reprocessing
need the full stack, which runs locally (see [Quick start](#quick-start)).

Upload invoices, receipts, scanned PDFs, images and spreadsheets. DocIntel extracts the text
(OCR only where needed), extracts invoice fields with an LLM **without inventing values**, validates the
arithmetic, detects duplicates, **cross-verifies PDF↔PDF and PDF↔Excel**, sends doubtful records to a
review queue and makes everything searchable by keyword and by meaning, through a REST API and a web UI.

![Loading the sample set: eight files are read, extracted and checked; an invoice whose total is wrong is flagged](docs/screenshots/demo.gif)

*Above, at 8× speed: "Try the sample set" queues eight synthetic files (digital and multi-invoice
PDFs, clean to degraded scans, an AP register, a corrupt file). They are processed in the background
in about 2.5 minutes on a laptop, and the invoice whose printed total is wrong is flagged.*

| | |
|---|---|
| ![A degraded, noisy scan read correctly; the AP register disagrees on the total](docs/screenshots/degraded-scan.png) | ![Cross-check: the same invoice in the PDF and in the AP register, compared field by field](docs/screenshots/cross-check.png) |
| A degraded scan read correctly. The AP register disagrees on the total, and that is flagged. | PDF↔PDF and PDF↔Excel cross-verification. |
| ![Review queue, lowest confidence first](docs/screenshots/review-queue.png) | ![Hybrid keyword + semantic search](docs/screenshots/search.png) |
| Review queue: every record that does not add up, lowest confidence first. | Hybrid search: keyword and meaning, fused. |

**Cost per invoice:** $0 by default (everything runs locally: OCR, `qwen2.5:7b` through Ollama,
in-process embeddings; no document leaves the machine). With the optional Claude vision re-read,
only the hard scans that fail validation go to the API, about 3 cents each (one page image plus text).

> **Tested with Claude: 100% accuracy on the hardest scans.** On the 12 most degraded scans, Claude Opus 5.5
> got every field of every invoice right, line items included (the free local model: 68.5%). The app's
> Claude API option uses the same model, so it is expected to match; switch it on with one line in `.env`
> (see [Choose your model](#choose-your-model)). How it was measured: [Fig. 8](docs/RESULTS.md).

<!-- RESULTS:START -->
**Measured end-to-end through the running API**, local LLM `qwen2.5:7b`, no cloud calls. Two sets:
the **development set** (97 files / 102 invoices: synthetic with exact ground truth plus a public
real-format invoice set) and a **held-out set** (71 files generated with a different seed, never used
while tuning). A line item counts as correct only if its amount, quantity *and* unit price all match.
Reports: [development](eval/results/REPORT.md) · [held-out](eval/results/holdout/REPORT.md).

| Metric | Development | Held-out |
|---|---|---|
| Field-level extraction accuracy | **97.2 %** | **96.3 %** |
| Invoices with every field correct | 86.3 % | 84.2 % |
| Digital PDFs · multi-invoice PDFs | 100 % · 100 % | 100 % · 100 % |
| Easy · medium · hard scans | 100 % · 98.4 % · 70.4 % | 95.2 % · 93.7 % · 66.7 % |
| Public real-format invoices | 98.6 % | n/a |
| Injected arithmetic errors caught | 6/8 | 3/3 |
| False arithmetic flags on clean invoices | 5.7 % | 3.4 % |
| Document success rate · corrupt files rejected cleanly | 100 % · 4/4 | 100 % · 4/4 |
| PDF↔Excel mismatches detected · re-sent duplicate flagged | 2/2 · yes | 2/2 · yes |
| Multi-invoice PDF segmentation (precision · recall) | 100 % · 100 % | 100 % · 100 % |
| Processing time per document (p50, laptop, local LLM) | 26 s | 24 s |
| 1000-page PDF stress test (341 invoices, digital and scanned pages mixed) | 341/341 found · 99.7 % fields correct · 4.4 s/page | |
| Automated tests | 147 passing (CI on every push) | |

The held-out score is within one point of the development score, so the fixes generalise rather than
fit the development files ([RESEARCH.md §6](docs/RESEARCH.md#6-from-the-first-to-the-final-evaluation)).
Hard, heavily degraded scans remain the weak spot; those records go to the review queue rather than
through as fact, and the optional Claude vision re-read (`VISION_MODEL=anthropic:claude-opus-5-5`)
targets exactly them.
<!-- RESULTS:END -->

**Contents:** [Quick start](#quick-start) · [What it does](#what-it-does-mapped-to-the-assignment) ·
[Architecture](docs/ARCHITECTURE.md) · [Research & smoke tests](docs/RESEARCH.md) ·
[DB schema](docs/schema.sql) · [API](#rest-api) · [Tests](#tests) · [Evaluation](eval/results/REPORT.md) ·
[AI disclosure](docs/AI_DISCLOSURE.md)

---

## Quick start

Requirements: Docker (Docker Desktop or Colima) and [Ollama](https://ollama.com) for the default fully
local LLM. A cloud LLM works instead with one env var.

```bash
git clone https://github.com/TauhidSakib/doc-intelligence.git
cd doc-intelligence
cp .env.example .env              # Colima users: set LLM_BASE_URL=http://host.lima.internal:11434
ollama pull qwen2.5:7b            # extraction
ollama pull qwen2.5vl:7b          # optional: vision fallback for poor scans (VISION_MODEL)
docker compose up -d --build
```

- **Windows:** install Docker Desktop and Ollama for Windows, then run the same commands in PowerShell
  (`copy .env.example .env` instead of `cp`). No WSL setup or code changes needed.
- **Linux (Docker Engine):** start Ollama with `OLLAMA_HOST=0.0.0.0` so the containers can reach it, or run
  Ollama in a container: set `LLM_BASE_URL=http://ollama:11434` and use `docker compose --profile ollama up -d --build`
  (then `docker compose exec ollama ollama pull qwen2.5:7b`).
- **Ports taken?** Set `UI_PORT`, `API_PORT` or `DB_PORT` in `.env` (defaults 3000, 8000, 5432).

| | URL |
|---|---|
| Web UI | http://localhost:3000 |
| API + interactive docs (Swagger) | http://localhost:8000/docs (header `X-API-Key: change-me-dev-key`) |

**Use a cloud LLM instead** (no Ollama needed): in `.env`, one setting per line, for example
```bash
LLM_PROVIDER=anthropic          # or openai / gemini
LLM_MODEL=claude-opus-5-5       # or gpt-4o-mini / gemini-2.5-flash
LLM_API_KEY=sk-ant-...
VISION_MODEL=                   # empty = no vision fallback, or anthropic:claude-opus-5-5 (+ ANTHROPIC_API_KEY)
```

**Hybrid:** keep extraction local and send only the hard scans to Claude's vision model:
`VISION_MODEL=anthropic:claude-opus-5-5` plus `ANTHROPIC_API_KEY=sk-ant-...`.

### Choose your model

Pick by preference (cost, privacy, accuracy); only `.env` changes, no code:

| You want | Set in `.env` |
|---|---|
| Free, private, offline (default) | `LLM_PROVIDER=ollama` |
| Claude for everything (highest accuracy) | `LLM_PROVIDER=anthropic` `LLM_MODEL=claude-opus-5-5` `LLM_API_KEY=sk-ant-...` |
| GPT | `LLM_PROVIDER=openai` `LLM_MODEL=gpt-4o-mini` `LLM_API_KEY=sk-...` |
| Gemini | `LLM_PROVIDER=gemini` `LLM_MODEL=gemini-2.5-flash` `LLM_API_KEY=...` |
| Best of both: local by default, Claude only for bad scans | `VISION_MODEL=anthropic:claude-opus-5-5` `ANTHROPIC_API_KEY=sk-ant-...` |

Cloud providers are used through their official APIs with your own key. Whatever the model, the same
grounding and validation run on its output, so no provider can invent a value unflagged.

Try it with the labelled sample data: `make dataset`, then drag files from `eval/dataset/` onto the UI, or press **Try the sample set** on the empty Documents page (`POST /api/documents/samples`).

## What it does, mapped to the assignment

| Task | Implementation |
|---|---|
| **1. Document processing** | PDF, JPG, PNG, TIFF (multi-frame), XLSX, XLS, CSV, several files per upload. File type is detected from **magic bytes**, not the extension. Digital PDF pages use the text layer (≈10 ms/page); scanned pages and images go through an **OCR cascade**: Tesseract, then for low-confidence pages image clean-up (upscale, denoise, CLAHE, deskew) and RapidOCR. The decision is made **per page**, so mixed PDFs work. Page OCR runs in a process pool. Column-aware text reconstruction keeps side-by-side blocks apart. Multiple sheets, header rows not on line 1, `;` delimiters and decimal commas are handled. Corrupted, encrypted, empty or disguised files fail cleanly with a reason, and one unreadable page never fails a 1000-page job. |
| **2. AI extraction** | invoice number, date, supplier, customer, subtotal, tax, total, currency and line items as **strict JSON-schema** output. The LLM copies values **verbatim**; code parses amounts, dates and currency. **Grounding:** a value that does not occur in the document is **removed (null) and flagged**, so values are never invented. Per-field confidence comes from grounding, agreement with an independent rule-based extractor, and OCR quality. Long multi-invoice PDFs are **segmented** into individual invoices first. If totals don't reconcile, one **validation-guided retry** runs. If the LLM is down, the rule-based fallback is used and flagged. |
| **3. Validation** | Missing required fields, invalid or negative numbers, subtotal + tax ≠ total, Σ line items ≠ subtotal, qty × price ≠ amount (with a suggested fix), unusual tax rate, future or very old dates, ambiguous dates, low confidence, poor OCR quality, **duplicates** (same normalised invoice no. + similar supplier in another document; identical files by SHA-256), and **cross-document mismatches**. Records with any error go to the **manual review queue**. |
| **Cross-verification** (from the scenario) | **PDF↔PDF** (re-sent or revised invoices) and **PDF↔Excel/CSV register**: matched by normalised invoice number (INV-00123 = 123) plus supplier similarity, compared field by field with tolerances. Reports mismatches, invoices missing from the register, and register rows with no invoice. |
| **4. Backend API** | FastAPI. Upload (202 + background job), status/progress, results JSON, pages, original file, search, manual corrections (re-validated and audited), approve, dismiss issue, reprocess one, **reprocess all failed**, review queue, cross-verification, stats, CSV export. Celery + Redis workers with acks-late and retry/backoff, horizontally scalable. |
| **5. Database & search** | PostgreSQL 16: documents, pages, invoices, validation_issues, corrections (audit), processing_events (history). **Keyword**: full-text `tsvector`/GIN + trigram fuzzy + structured filters (supplier, customer, currency, status, date range, amount range). **Semantic**: pgvector HNSW over embeddings of invoice summaries and page text. **Hybrid**: reciprocal rank fusion. |
| **6. Frontend** | Next.js, a dense operations-tool layout (sidebar, sortable tables, keyboard focus, loading, empty and error states, reduced-motion support). Multi-file drag-and-drop upload, live pipeline status, document viewer (rendered original pages, OCR text, JSON, processing log), editable fields with per-field confidence and line items, validation issues, save/approve, review queue, search with filters and highlighted snippets, cross-verification report, retry failed, CSV export. The API key stays server-side behind a backend-for-frontend proxy. |
| **7. Tests & evaluation** | 147 automated tests (unit and API integration against real Postgres): processing, OCR, spreadsheets, extraction (grounding, fallback, retry), validation, cross-checks, API endpoints and failure scenarios. End-to-end evaluation **through the running system** on a labelled dataset (synthetic with exact ground truth plus a **public** invoice dataset), plus a **1000-page PDF** stress test. Results: [eval/results/REPORT.md](eval/results/REPORT.md). |

## How the approach was chosen

The tools weren't picked by reputation. Each stage was smoke-tested on labelled data first
([docs/RESEARCH.md](docs/RESEARCH.md)). The four findings that shaped the design:

1. **OCR cascade.** Tesseract is 4× faster, but RapidOCR with clean-up is far better on poor scans
   (71 % vs 28 % key-value recall). Gating on Tesseract's confidence gives the best of both at 0.39 s/page.
2. **Column-aware layout.** OCR merged "Seller | Client" blocks; keeping column gaps took
   supplier/customer accuracy from 67 % to 100 %.
3. **Schema field order matters.** With constrained decoding, putting line items *before* totals
   (reading order) took subtotal accuracy from 6 % to 88 % and halved latency.
4. **Verbatim copy, then deterministic parsing and grounding.** This removes locale and arithmetic errors and
   makes "don't invent values" enforceable in code.

Four local LLMs were benchmarked. **qwen2.5 7B** was both the most accurate and the fastest.

## REST API

All endpoints except `/health` need the `X-API-Key` header. Full OpenAPI docs are at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/documents` | Upload one or many files (multipart `files`), returns 202 + ids |
| POST | `/api/documents/samples` | Queue the bundled synthetic sample set (8 files) |
| GET | `/api/documents` · `/api/documents/{id}` | List (filter by status) · detail with invoices, issues, history |
| GET | `/api/documents/{id}/status` | Processing status, progress, stage, error |
| GET | `/api/documents/{id}/results` | Clean structured JSON for downstream systems |
| GET | `/api/documents/{id}/pages` · `/file` | Extracted text per page (method, OCR confidence) · original file |
| PATCH | `/api/invoices/{id}` | Manual correction / approve (re-validates, audit trail) |
| POST | `/api/issues/{id}/resolve` | Dismiss a validation issue |
| POST | `/api/documents/{id}/reprocess` · `/api/documents/reprocess-failed` | Re-run one / all failed jobs |
| GET | `/api/search` | `q`, `mode=keyword|semantic|hybrid`, `scope`, filters (supplier, customer, currency, status, date_from/to, min/max_total) |
| GET | `/api/review-queue` | Records needing manual review |
| GET | `/api/cross-verification` | PDF↔PDF and PDF↔Excel comparison report |
| GET | `/api/stats` · `/api/export/invoices.csv` | Dashboard numbers · flat export |

```bash
curl -H "X-API-Key: change-me-dev-key" -F "files=@invoice.pdf" -F "files=@register.xlsx" localhost:8000/api/documents
curl -H "X-API-Key: change-me-dev-key" "localhost:8000/api/search?q=medical%20supplies&mode=semantic"
```

## Security

Invoices carry names, addresses and amounts, so the system treats every upload as hostile and
every output as sensitive. Built in, and covered by `tests/test_security.py`:

| Threat | Protection |
|---|---|
| Stolen API key in the browser | The key lives only on the Next.js server; the browser talks to a same-origin proxy |
| Disguised or malicious files | Type checked from the file's bytes, not its name; random names on disk; size and count limits |
| Decompression / zip bombs | Images over 100 MP refused, giant PDF pages rendered at capped dpi, workbooks that unpack too far refused |
| Excel formula injection via export | Text starting with `= + - @` is neutralised in the CSV |
| Script injection, clickjacking | Strict Content-Security-Policy, framing denied, React escapes all text |
| SQL injection | Parameterised queries only (SQLAlchemy) |
| Flooding | Rate limits on upload and search |
| Data at rest in caches | API responses are `no-store` |
| Weak deployment | Ports bound to localhost; `APP_ENV=production` refuses the default key; non-root containers |
| Data leaving the building | The default model runs locally; no document goes to a third party |

**Not included, on purpose** (production work, not an assessment demo): user login with roles
(OIDC/SSO), encryption at rest, per-user audit and rate limits at a gateway, and a HIPAA review if
the system ever touches patient records. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#security).

## Tests

```bash
make test      # inside the API container: unit + integration (real Postgres), writes eval/results/junit.xml
```
Latest run: see [eval/results/TEST_RESULTS.md](eval/results/TEST_RESULTS.md).

## Evaluation

```bash
make eval-deps # once: Python packages for the host-side scripts (eval/requirements.txt)
make dataset   # labelled synthetic set (exact ground truth) + public invoice test set
make eval      # uploads everything through the API, waits, scores -> eval/results/REPORT.md
make stress    # one 1000-page PDF (30 % scanned pages) through the API
```

## Results in figures

Figures 1–7 measured on this system with local models only (Fig. 8 adds Claude Opus 5.5 on the hardest scans); full write-up with all figures in
**[docs/RESULTS.md](docs/RESULTS.md)** (regenerate with `research/.venv/bin/python research/make_figures.py`).

![Generalisation: development vs held-out](docs/figures/fig5_dev_vs_holdout.png)

![Local LLM comparison](docs/figures/fig1_llm_comparison.png)

![Error analysis loop](docs/figures/fig4_first_vs_final.png)

![1000-page stress test](docs/figures/fig7_stress_1000_pages.png)

![Hardest scans: local vs Claude Opus 5.5](docs/figures/fig8_local_vs_claude_hard_scans.png)

*Fig. 8 is a separate comparison: Claude Opus 5.5 read the 12 hardest scans directly (run from a Claude Code
session, not through the app's pipeline; same strict scoring). The app's optional Claude mode
(`VISION_MODEL=anthropic:claude-opus-5-5`) uses the same model. Details: [docs/RESULTS.md §8](docs/RESULTS.md).*

## Project layout

```
backend/app/
  api/            documents.py (upload/status/results/corrections/reprocess), search.py, review.py
  pipeline/       filetypes · documents (PDF/images) · ocr (cascade) · spreadsheets · segment
                  extract (LLM + rules + grounding + confidence) · normalize · validate · crossverify · service
  llm/providers.py   Ollama / OpenAI / Anthropic / Gemini, schema-constrained JSON + embeddings
  models.py · worker.py (Celery) · security.py · main.py
backend/tests/    unit + API integration tests
frontend/         Next.js UI (+ server-side API proxy)
eval/             dataset generator, public-data fetcher, end-to-end evaluation, stress test, results
research/         smoke-test scripts and raw results used to choose the approach
docs/             ARCHITECTURE.md · RESEARCH.md · schema.sql · AI_DISCLOSURE.md · WALKTHROUGH_SCRIPT.md
```

## Limitations and next steps

* Very poor scans remain the hardest case. The pipeline already escalates (stronger OCR, then a local
  vision LLM when `VISION_MODEL` is set), but a 7B vision model still misses fields on the worst scans.
  Next steps: a stronger cloud vision model for these few pages only, and fine-tuning a layout model
  (LayoutLMv3/Donut) once real labelled invoices exist.
* Ambiguous numeric dates (05/06/2026) are resolved by the issuer's locale and **flagged for review**,
  not silently guessed.
* Auth is a single API key. Production would use OIDC/SSO with roles (reviewer vs. admin) and
  per-user audit.
* Local LLM throughput is GPU-bound (≈8–15 s per invoice on a laptop). Production would scale out
  workers on a GPU server or use a cloud LLM; no code change is needed.

---

Built by **Tauhidur Rahman Sakib**: [agentsplayground.me](https://agentsplayground.me) · [github.com/TauhidSakib](https://github.com/TauhidSakib)
