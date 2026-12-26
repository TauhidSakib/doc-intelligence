# Evaluation report

Generated 2026-12-26T15:32:48 · LLM `ollama:qwen2.5:7b` · measured end-to-end through the API.

Dataset: 71 files (67 valid, 4 deliberately corrupt), 76 invoices scored field-by-field.

## Headline

| Metric | Value |
|---|---|
| Field-level extraction accuracy | **96.3%** |
| Invoices with every field correct | 84.2% |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |
| Corrupt files rejected cleanly | 4/4 |
| Processing time / document (mean · p50 · p95) | 34.43 s · 23.58 s · 99.48 s |
| Processing time / page (mean) | 30.58 s |
| Injected arithmetic errors detected | 3/3 (100.0%) |
| False arithmetic flags on clean invoices | 2/58 (3.4%) |
| Re-sent duplicate invoice flagged | yes |
| PDF↔Excel register mismatches detected | 2/2 (100.0%) |
| Multi-invoice PDF segmentation (precision · recall) | 100.0% · 100.0% |

## Accuracy per field

| Field | Accuracy |
|---|---|
| invoice_number | 98.7% |
| invoice_date | 97.4% |
| supplier_name | 97.4% |
| customer_name | 96.1% |
| currency | 94.7% |
| subtotal | 98.7% |
| tax | 96.1% |
| total | 100.0% |
| line_items | 88.2% |

## Accuracy per document group

| Group | Overall | invoice_number | invoice_date | supplier_name | customer_name | currency | subtotal | tax | total | line_items |
|---|---|---|---|---|---|---|---|---|---|---|
| digital PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| multi-invoice PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| scanned (easy) | **95.2%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 57.1% |
| scanned (hard) | **66.7%** | 83.3% | 66.7% | 83.3% | 50.0% | 50.0% | 83.3% | 50.0% | 100.0% | 33.3% |
| scanned (medium) | **93.7%** | 100.0% | 100.0% | 85.7% | 100.0% | 85.7% | 100.0% | 100.0% | 100.0% | 71.4% |

## Errors that remain

- `scanned/scan_002_hard.tiff` (scanned (hard)): customer_name
- `scanned/scan_003_easy.pdf` (scanned (easy)): line_items
- `scanned/scan_005_hard.jpg` (scanned (hard)): customer_name, invoice_number, line_items, tax
- `scanned/scan_006_easy.tiff` (scanned (easy)): line_items
- `scanned/scan_008_hard.png` (scanned (hard)): currency, line_items
- `scanned/scan_010_medium.tiff` (scanned (medium)): currency, line_items
- `scanned/scan_011_hard.pdf` (scanned (hard)): customer_name, tax
- `scanned/scan_013_medium.jpg` (scanned (medium)): supplier_name
- `scanned/scan_014_hard.tiff` (scanned (hard)): currency, invoice_date, line_items
- `scanned/scan_015_easy.pdf` (scanned (easy)): line_items
- `scanned/scan_016_medium.png` (scanned (medium)): line_items
- `scanned/scan_017_hard.jpg` (scanned (hard)): currency, invoice_date, line_items, subtotal, supplier_name, tax
