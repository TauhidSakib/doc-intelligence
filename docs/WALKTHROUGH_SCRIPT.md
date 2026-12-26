# Recorded walkthrough: suggested script (8–10 min)

Record the screen with audio (QuickTime → File → New Screen Recording, or OBS). Have the stack
running (`docker compose up -d`), the database empty (`make reset`), and these files ready in a
folder: `eval/dataset/digital/inv_000.pdf`, `inv_003.pdf`, `inv_003_resent.pdf`,
`scanned/scan_002_hard.tiff`, `scanned/scan_001_medium.jpg`, `multi/batch_0.pdf`,
`sheets/ap_register.xlsx`, `sheets/ap_register_messy.csv`, `corrupt/truncated.pdf`, `corrupt/not_really.xlsx`.

**1. Intro (30 s).** "This is my document intelligence system for invoices, receipts, scans and spreadsheets.
It runs fully locally with Docker: Next.js, FastAPI, a Celery worker, PostgreSQL with pgvector, Redis, and a local LLM."
Show the architecture diagram in `docs/ARCHITECTURE.md`.

**2. Upload (1 min).** Drag all the files onto the dashboard at once. Point out: uploads return
immediately, each file is processed in the background, and the progress bars and stages update live.
Point out that the two corrupt files fail with a clear reason and the rest continue.

**3. Digital vs scanned (1.5 min).** Open `inv_000.pdf`. Show the original, the extracted text
(method: `text_layer`), the fields with per-field confidence (the number beside each field label), and the
JSON tab. Open `scan_002_hard.tiff`. Show the OCR text (method `rapidocr`, its confidence) and that
the fields are still extracted, with an OCR-quality warning.

**4. Never inventing values (45 s).** Explain grounding: every value must literally appear in the document,
or it is removed and flagged `UNGROUNDED_VALUE`. Explain that missing fields stay empty.

**5. Validation and review (1.5 min).** Open the Review queue. Show a `TOTAL_MISMATCH` or
`LINE_ITEMS_SUM_MISMATCH` with the exact numbers, and a `LINE_ITEM_MATH` that suggests the probable quantity.
Fix a value in the editor, click Save, and show that it re-validates, the record leaves the queue, and the
correction history records old → new.

**6. Duplicates and cross-verification (1.5 min).** `inv_003_resent.pdf` is flagged `DUPLICATE_INVOICE`.
Open Cross-verification and show PDF ↔ PDF matches and the **PDF ↔ Excel mismatches** (the register's total
differs from the PDF by 100.00), plus invoices missing from the register.

**7. Multi-invoice PDF (45 s).** Open `batch_0.pdf`. It contains 5 invoices, including a multi-page one, and
was split automatically. Click through them.

**8. Search (1 min).** Keyword: an invoice number. Semantic: "medical supplies" finds gloves and wound dressing
invoices without those words. Filters: supplier plus an amount range. Page-text hits show highlighted snippets.

**9. API and reliability (45 s).** Open http://localhost:8000/docs and show the endpoints: upload, status,
results, search, corrections, reprocess and reprocess-failed. Click "Retry failed" in the UI.

**10. Tests and evaluation (1 min).** Run `make test` (all pass). Open `eval/results/REPORT.md`: the
real measured accuracy per field and per document group, processing time, success and failure rate, and the
1000-page stress test. Close with the design decisions from `docs/RESEARCH.md`.
