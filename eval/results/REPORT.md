# Evaluation report

Generated 2026-12-26T16:04:58 · LLM `ollama:qwen2.5:7b` · measured end-to-end through the API.

Dataset: 97 files (93 valid, 4 deliberately corrupt), 102 invoices scored field-by-field.

## Headline

| Metric | Value |
|---|---|
| Field-level extraction accuracy | **97.2%** |
| Invoices with every field correct | 86.3% |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |
| Corrupt files rejected cleanly | 4/4 |
| Processing time / document (mean · p50 · p95) | 40.37 s · 26.08 s · 136.59 s |
| Processing time / page (mean) | 37.06 s |
| Injected arithmetic errors detected | 6/8 (75.0%) |
| False arithmetic flags on clean invoices | 3/53 (5.7%) |
| Re-sent duplicate invoice flagged | yes |
| PDF↔Excel register mismatches detected | 2/2 (100.0%) |
| Multi-invoice PDF segmentation (precision · recall) | 100.0% · 100.0% |

## Accuracy per field

| Field | Accuracy |
|---|---|
| invoice_number | 99.0% |
| invoice_date | 98.0% |
| supplier_name | 99.0% |
| customer_name | 100.0% |
| currency | 93.4% |
| subtotal | 98.0% |
| tax | 99.0% |
| total | 98.0% |
| line_items | 89.2% |

## Accuracy per document group

| Group | Overall | invoice_number | invoice_date | supplier_name | customer_name | currency | subtotal | tax | total | line_items |
|---|---|---|---|---|---|---|---|---|---|---|
| digital PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| multi-invoice PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| public (real-format scans) | **98.6%** | 100.0% | 100.0% | 96.2% | 100.0% | n/a | 100.0% | 100.0% | 96.2% | 96.2% |
| scanned (easy) | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| scanned (hard) | **70.4%** | 83.3% | 66.7% | 100.0% | 100.0% | 50.0% | 66.7% | 83.3% | 83.3% | 0.0% |
| scanned (medium) | **90.5%** | 100.0% | 100.0% | 100.0% | 100.0% | 71.4% | 100.0% | 100.0% | 100.0% | 42.9% |

## Errors that remain

- `scanned/scan_001_medium.jpg` (scanned (medium)): currency
- `scanned/scan_002_hard.tiff` (scanned (hard)): line_items
- `scanned/scan_004_medium.png` (scanned (medium)): line_items
- `scanned/scan_005_hard.jpg` (scanned (hard)): currency, invoice_date, line_items, tax, total
- `scanned/scan_007_medium.pdf` (scanned (medium)): line_items
- `scanned/scan_008_hard.png` (scanned (hard)): line_items
- `scanned/scan_010_medium.tiff` (scanned (medium)): currency
- `scanned/scan_011_hard.pdf` (scanned (hard)): line_items, subtotal
- `scanned/scan_013_medium.jpg` (scanned (medium)): line_items
- `scanned/scan_014_hard.tiff` (scanned (hard)): currency, line_items
- `scanned/scan_016_medium.png` (scanned (medium)): line_items
- `scanned/scan_017_hard.jpg` (scanned (hard)): currency, invoice_date, invoice_number, line_items, subtotal
- `public/public_013.png` (public (real-format scans)): line_items, total
- `public/public_022.png` (public (real-format scans)): supplier_name
