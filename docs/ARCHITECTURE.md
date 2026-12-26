# Architecture

## System overview

```mermaid
flowchart LR
    U[Browser<br/>Next.js UI] -- "REST + X-API-Key" --> API[FastAPI<br/>REST API]
    API -- "store file (UUID name)" --> FS[(Upload volume)]
    API -- "metadata / results / search" --> PG[(PostgreSQL 16<br/>+ pgvector + pg_trgm)]
    API -- "enqueue job" --> R[(Redis<br/>broker)]
    R --> W1[Celery worker 1]
    R --> W2[Celery worker N<br/>scale horizontally]
    W1 --> PG
    W1 --> FS
    W1 -- "schema-constrained JSON<br/>(+ page images for vision fallback)" --> LLM[LLM provider<br/>Ollama local · OpenAI · Anthropic · Gemini]
    W1 -. "in-process ONNX" .-> EMB[Embeddings<br/>nomic-embed-text-v1.5]
    API -. "query embedding" .-> EMB
```

* **API** never does heavy work: it validates the upload (size, extension, magic bytes), stores the
  file under a random UUID, writes a `documents` row and returns **202 Accepted** immediately.
* **Workers** pick jobs from Redis (acks-late, so a crashed worker's job is re-delivered; automatic
  retry with exponential backoff). Inside a job, page OCR fans out to a **process pool** (all CPU
  cores) and LLM calls run with **bounded concurrency**. Add capacity with
  `docker compose up --scale worker=N`.
* **PostgreSQL** is the single source of truth: relational data, JSONB (line items, confidence,
  raw model output), full-text search (`tsvector` + GIN), fuzzy matching (`pg_trgm`) and vector
  search (`pgvector`, HNSW indexes). One database instead of Postgres + a separate vector DB means
  transactional consistency and one less service to operate.

## Processing pipeline (one document)

```mermaid
flowchart TD
    A[Upload] --> B{Detect type<br/>by magic bytes}
    B -- PDF --> C{Per page:<br/>text layer ≥ 40 chars?}
    C -- yes --> D[PyMuPDF text layer<br/>column-aware layout]
    C -- no, scanned --> E[Render 200 dpi]
    B -- PNG/JPG/TIFF --> E2[Decode frames<br/>EXIF rotation]
    E --> F[Tesseract LSTM]
    E2 --> F
    F --> G{mean conf ≥ 80<br/>and ≥ 15 words?}
    G -- yes --> H[OCR text]
    G -- no --> I[Clean-up: upscale, denoise,<br/>CLAHE, deskew → RapidOCR]
    I --> H
    D --> J[Segment pages into invoices<br/>invoice-no changes, continuation, totals]
    H --> J
    B -- XLSX/XLS/CSV --> S[Header detection +<br/>synonym/fuzzy column mapping<br/>multi-sheet, line-item join]
    J --> K[LLM extraction<br/>verbatim values, strict JSON schema]
    K --> L[Normalise in code<br/>amounts · dates · currency]
    L --> M[Grounding check<br/>value must exist in source text<br/>else → null + flag]
    M --> N{Totals reconcile?}
    N -- no --> K2[One validation-guided retry<br/>with the concrete error] --> L
    N -- "still no" --> X1[Escalate OCR: re-read Tesseract<br/>pages with clean-up + RapidOCR] --> L
    N -- "still no, or OCR conf < 75" --> X2[Vision fallback: page images<br/>→ vision LLM, kept only if better] --> L
    N -- yes --> O[Confidence per field<br/>grounding + rule agreement + OCR quality]
    S --> P
    O --> P[Validation rules]
    P --> Q[Duplicate + cross-document checks<br/>PDF↔PDF, PDF↔Excel]
    Q --> R2[Embeddings → pgvector]
    R2 --> T{Errors / low confidence?}
    T -- yes --> RV[needs_review → review queue]
    T -- no --> OK[auto_approved]
```

### Why these choices (each was measured, see [RESEARCH.md](RESEARCH.md))

| Decision | Alternatives considered | Reason |
|---|---|---|
| **Text layer first, OCR only for scanned pages** (decided per page) | OCR everything; vision-LLM everything | Digital PDFs are exact and orders of magnitude faster via the text layer (milliseconds vs ~0.2 s+ per page for OCR); mixed PDFs work. |
| **Tesseract → RapidOCR cascade, gated by Tesseract confidence** | Tesseract only; PaddleOCR/RapidOCR only | Smoke test: Tesseract 0.15 s/page but 0–28 % key-value recall on poor scans; RapidOCR+clean-up 71 % on those but 4× slower. Gate at conf 80 → best of both: 0.39 s/page average, 99 % on normal scans. |
| **Column-aware text reconstruction** | Plain reading order | Side-by-side "Seller / Client" blocks were merged by OCR; keeping column gaps raised supplier/customer accuracy from 67 % → 100 % in the smoke test. |
| **LLM copies values verbatim; code parses them** | Ask LLM for normalised numbers/dates | Makes every value *groundable* (provably present in the document) and removes LLM locale/arithmetic errors. |
| **Strict JSON schema with line items *before* totals** | Free-form JSON, or totals first | Constrained decoding emits keys in schema order; reading order (items → totals) raised subtotal accuracy from 6 % → 88 % and total from 81 % → 94 % in the pipeline benchmark. |
| **Grounding check deletes unsupported values** | Trust the LLM / self-reported confidence | "Do not invent values" is enforced in code, not hoped for in a prompt. |
| **Validation-guided single retry** | Self-consistency voting (N calls) | Only costs an extra call on the few documents that don't reconcile. |
| **Escalate only when the arithmetic fails** (stronger OCR, then a vision LLM on the page images) | Always run the strongest OCR / vision model | The invoice's own arithmetic (lines → subtotal → tax → total) tells us when the extraction is wrong, so expensive steps run only on the few documents that need them. Vision bench on medium/hard scans: 80.3 % vs 75.2 % for text, but 1.5× slower, so it is a fallback, not the default. A vision result replaces the text result only if it reconciles better. |
| **Verified derived line amounts** | Leave missing amounts empty; always compute qty × price | A line amount is derived from qty × unit price only if the derived lines then sum *exactly* to the printed subtotal, so it is proven by the document. Marked `DERIVED_VALUE`. |
| **Embeddings in-process (fastembed/ONNX, nomic-embed-text-v1.5)** | Embeddings through Ollama | On a 16 GB machine Ollama cannot keep the chat model and the embedding model in memory at once, so embedding calls waited behind extraction (minutes per document). In-process ONNX takes about 20 ms per batch with no GPU contention. Same model as Ollama's `nomic-embed-text`, baked into the image. |
| **Spreadsheets parsed deterministically** (no LLM) | Send sheets to the LLM | Already structured: instant, exact, cannot hallucinate. |
| **Local LLM by default (Ollama, qwen2.5 7B), any cloud provider by env var** | Cloud-only | Invoices contain personal and financial data, and a home-care business must think about HIPAA: running locally keeps the data on your own infrastructure. Benchmarked 4 local models; qwen2.5 was most accurate and fastest. |
| **FastAPI + Celery (Python)** instead of NestJS + BullMQ | NestJS/BullMQ (suggested) | OCR, PDF, pandas and ML tooling are Python-native; one language for API and pipeline means no cross-language job contracts. Same architecture (REST API + Redis queue + workers). |
| **PostgreSQL + pgvector** instead of Mongo + separate vector DB | Mongo, Pinecone, Qdrant | Relational integrity (documents → invoices → issues), full-text and vector search in one transactional store. |

## Scaling to "thousands of documents a day, 1000-page PDFs"

* **Throughput** scales linearly with workers (`--scale worker=N`); Redis decouples ingestion spikes.
* **1000-page PDFs:** text layer is read for all pages in seconds; only scanned pages are OCR'd, in
  a process pool, chunked so memory stays flat; segmentation is O(pages) with no LLM calls; LLM
  extraction runs per *invoice segment* (not per page) with bounded concurrency. Each page result is
  persisted, and a single unreadable page is recorded and skipped rather than failing the job.
* **Measured:** one 1000-page PDF (341 invoices, 896 text-layer pages, 104 OCR'd) ran end-to-end
  in 73 min on one laptop worker (4.4 s/page): segmentation precision and recall 100 %, 99.7 % of
  fields correct, 64 invoices routed to review. Results: `eval/results/stress_1000_pages.json`.
* **Long segments** are windowed (head + tail) so the totals block is always seen.
* **Back-pressure:** `worker_prefetch_multiplier=1`, hard/soft time limits per task.
* **GPU / cloud:** point `LLM_BASE_URL` to a GPU Ollama/vLLM server or switch `LLM_PROVIDER` to a
  cloud API; no code change.

## Reliability

* Idempotent processing: re-processing wipes and rebuilds a document's results.
* **Exactly one run per document.** Jobs are acked late (a crashed worker's job is re-delivered),
  and Redis re-delivers any unacked message after its visibility timeout. Found in the 1000-page
  stress test: with the default 1-hour timeout, an 80-minute job was delivered a second time and the
  copy reset the results mid-run. Two guards now: the visibility timeout (3.5 h) exceeds the task
  time limit (3 h), and a per-document Redis lock (`SET NX EX`) makes any duplicate delivery a no-op.
* Failed jobs keep their error and traceback in `processing_events` and can be retried one at a time
  (`POST /api/documents/{id}/reprocess`) or all together (`POST /api/documents/reprocess-failed`).
* LLM outage → automatic **rule-based fallback** extractor (flagged, low confidence, sent to review),
  so the pipeline degrades instead of stopping.
* Embedding outage → hashed-feature fallback keeps search working.

## Security

* API-key authentication (constant-time comparison) on every endpoint except `/health`. The
  dependency can be swapped for OIDC/JWT.
* Uploads: extension allow-list, **magic-byte sniffing** (a `.xlsx` that is really text is
  rejected), size and count limits, files stored under random UUIDs (no path traversal), originals
  served only through an authenticated endpoint.
* Pydantic validation with `extra="forbid"` on corrections; SQLAlchemy parameterised queries only.
* Generic 500 responses (no stack traces leaked), CORS restricted to the UI origin.
* **Hostile files:** images over 100 MP are refused before decoding (decompression bombs); PDF pages
  with absurd dimensions render at a capped dpi; workbooks that unpack to > 300 MB or > 200× their
  size are refused (zip bombs).
* **CSV export** neutralises spreadsheet formula injection (`=`, `+`, `-`, `@` text is prefixed with `'`),
  because invoice text comes from untrusted documents and the export is opened in Excel.
* **Rate limits** on upload (60/min) and search (120/min). Behind the UI proxy every user shares one
  budget; production would rate-limit per user at the gateway.
* **Browser hardening:** strict Content-Security-Policy (no third-party origins at all), framing denied,
  `nosniff`, no referrer, camera/mic/location disabled, HSTS; API JSON is sent `Cache-Control: no-store`.
* **Fail closed:** with `APP_ENV=production` the API refuses to start on the default or a short key.
* Containers run as non-root users; Postgres, Redis and the API bind to localhost only.
* All manual corrections are written to an audit trail (`corrections` table: who, when, old → new).
* Data stays local with the default Ollama setup.

## Database schema

```mermaid
erDiagram
    documents ||--o{ pages : has
    documents ||--o{ invoices : yields
    documents ||--o{ processing_events : logs
    invoices ||--o{ validation_issues : has
    invoices ||--o{ corrections : audited_by
    documents {
        uuid id PK
        text original_name
        text storage_path
        text file_type "pdf|image|xlsx|xls|csv"
        text sha256 "exact duplicate files"
        text status "queued|processing|completed|needs_review|failed"
        float progress
        text stage
        text error
        int page_count
        int attempts
        int processing_ms
        uuid duplicate_of
    }
    pages {
        int id PK
        uuid document_id FK
        int page_no
        text label "sheet name"
        text text
        text method "text_layer|tesseract|rapidocr|spreadsheet|failed"
        float ocr_confidence
        vector embedding "768-d, HNSW"
        tsvector tsv "GIN"
    }
    invoices {
        uuid id PK
        uuid document_id FK
        text source_kind "document|register"
        int page_start
        int page_end
        text row_ref "Sheet!row"
        text invoice_number
        text invoice_number_norm "matching key"
        date invoice_date
        text supplier_name "trigram index"
        text customer_name
        text currency
        numeric subtotal
        numeric tax
        numeric total
        jsonb line_items
        jsonb field_confidence
        float overall_confidence
        jsonb raw_extraction
        text extractor
        text review_status "auto_approved|needs_review|corrected|approved"
        vector embedding
        tsvector tsv
    }
    validation_issues {
        int id PK
        uuid invoice_id FK
        text code
        text severity "error|warning|info"
        text field
        text message
        jsonb details
        bool resolved
    }
    corrections {
        int id PK
        uuid invoice_id FK
        text field
        text old_value
        text new_value
        text corrected_by
        timestamptz created_at
    }
    processing_events {
        int id PK
        uuid document_id FK
        text stage
        text status
        text message
        int duration_ms
    }
```

The full DDL generated from the running database is in [schema.sql](schema.sql).
