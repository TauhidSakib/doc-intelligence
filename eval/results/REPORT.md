# Evaluation report

Generated 2026-12-26T08:47:27 · LLM `ollama:qwen2.5:7b` · measured end-to-end through the API.

Dataset: 97 files (93 valid, 4 deliberately corrupt), 102 invoices scored field-by-field.

## Headline

| Metric | Value |
|---|---|
| Field-level extraction accuracy | **97.3%** |
| Invoices with every field correct | 91.2% |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |
| Corrupt files rejected cleanly | 4/4 |
| Processing time / document (mean · p50 · p95) | 40.08 s · 23.2 s · 55.27 s |
| Processing time / page (mean) | 36.74 s |
| Injected arithmetic errors detected | 7/8 (87.5%) |
| False arithmetic flags on clean invoices | 7/53 (13.2%) |
| Re-sent duplicate invoice flagged | yes |
| PDF↔Excel register mismatches detected | 2/2 (100.0%) |
| Multi-invoice PDF segmentation (precision · recall) | 100.0% · 100.0% |

## Accuracy per field

| Field | Accuracy |
|---|---|
| invoice_number | 99.0% |
| invoice_date | 98.0% |
| supplier_name | 98.0% |
| customer_name | 100.0% |
| currency | 94.7% |
| subtotal | 98.0% |
| tax | 98.0% |
| total | 96.1% |
| line_items | 93.1% |

## Accuracy per document group

| Group | Overall | invoice_number | invoice_date | supplier_name | customer_name | currency | subtotal | tax | total | line_items |
|---|---|---|---|---|---|---|---|---|---|---|
| digital PDF | **99.7%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 97.6% |
| multi-invoice PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| public (real-format scans) | **98.6%** | 100.0% | 100.0% | 96.2% | 100.0% | n/a | 100.0% | 100.0% | 96.2% | 96.2% |
| scanned (easy) | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| scanned (hard) | **64.8%** | 83.3% | 66.7% | 83.3% | 100.0% | 50.0% | 66.7% | 66.7% | 50.0% | 16.7% |
| scanned (medium) | **98.4%** | 100.0% | 100.0% | 100.0% | 100.0% | 85.7% | 100.0% | 100.0% | 100.0% | 100.0% |

## Errors that remain

- `digital/inv_039.pdf` (digital PDF): line_items
- `scanned/scan_005_hard.jpg` (scanned (hard)): currency, invoice_date, line_items, tax, total
- `scanned/scan_008_hard.png` (scanned (hard)): line_items, supplier_name
- `scanned/scan_010_medium.tiff` (scanned (medium)): currency
- `scanned/scan_011_hard.pdf` (scanned (hard)): line_items, subtotal, tax, total
- `scanned/scan_014_hard.tiff` (scanned (hard)): currency, line_items
- `scanned/scan_017_hard.jpg` (scanned (hard)): currency, invoice_date, invoice_number, line_items, subtotal, total
- `public/public_013.png` (public (real-format scans)): line_items, total
- `public/public_022.png` (public (real-format scans)): supplier_name
