# Evaluation report

Generated 2026-12-26T04:26:06 · LLM `ollama:qwen2.5:7b` · measured end-to-end through the API.

Dataset: 97 files (93 valid, 4 deliberately corrupt), 102 invoices scored field-by-field.

## Headline

| Metric | Value |
|---|---|
| Field-level extraction accuracy | **94.1%** |
| Invoices with every field correct | 74.5% |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |
| Corrupt files rejected cleanly | 4/4 |
| Processing time / document (mean · p50 · p95) | 28.05 s · 24.0 s · 48.67 s |
| Processing time / page (mean) | 24.74 s |
| Injected arithmetic errors detected | 7/8 (87.5%) |
| False arithmetic flags on clean invoices | 13/53 (24.5%) |
| Re-sent duplicate invoice flagged | yes |
| PDF↔Excel register mismatches detected | 2/2 (100.0%) |
| Multi-invoice PDF segmentation (precision · recall) | 93.3% · 93.3% |

## Accuracy per field

| Field | Accuracy |
|---|---|
| invoice_number | 98.0% |
| invoice_date | 97.1% |
| supplier_name | 97.1% |
| customer_name | 99.0% |
| currency | 93.4% |
| subtotal | 87.3% |
| tax | 97.1% |
| total | 94.1% |
| line_items | 83.3% |

## Accuracy per document group

| Group | Overall | invoice_number | invoice_date | supplier_name | customer_name | currency | subtotal | tax | total | line_items |
|---|---|---|---|---|---|---|---|---|---|---|
| digital PDF | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| multi-invoice PDF | **92.6%** | 93.3% | 93.3% | 93.3% | 93.3% | 93.3% | 93.3% | 93.3% | 93.3% | 86.7% |
| public (real-format scans) | **94.7%** | 100.0% | 100.0% | 96.2% | 100.0% | n/a | 73.1% | 100.0% | 96.2% | 92.3% |
| scanned (easy) | **92.1%** | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 28.6% |
| scanned (hard) | **61.1%** | 83.3% | 66.7% | 83.3% | 100.0% | 50.0% | 50.0% | 66.7% | 33.3% | 16.7% |
| scanned (medium) | **90.5%** | 100.0% | 100.0% | 100.0% | 100.0% | 85.7% | 71.4% | 100.0% | 100.0% | 57.1% |

## Errors that remain

- `scanned/scan_000_easy.png` (scanned (easy)): line_items
- `scanned/scan_002_hard.tiff` (scanned (hard)): subtotal
- `scanned/scan_003_easy.pdf` (scanned (easy)): line_items
- `scanned/scan_005_hard.jpg` (scanned (hard)): currency, invoice_date, line_items, tax, total
- `scanned/scan_006_easy.tiff` (scanned (easy)): line_items
- `scanned/scan_008_hard.png` (scanned (hard)): line_items, supplier_name
- `scanned/scan_010_medium.tiff` (scanned (medium)): currency, line_items, subtotal
- `scanned/scan_011_hard.pdf` (scanned (hard)): line_items, subtotal, tax, total
- `scanned/scan_012_easy.png` (scanned (easy)): line_items
- `scanned/scan_014_hard.tiff` (scanned (hard)): currency, line_items, total
- `scanned/scan_016_medium.png` (scanned (medium)): line_items, subtotal
- `scanned/scan_017_hard.jpg` (scanned (hard)): currency, invoice_date, invoice_number, line_items, subtotal, total
- `scanned/scan_018_easy.tiff` (scanned (easy)): line_items
- `scanned/scan_019_medium.pdf` (scanned (medium)): line_items
- `multi/batch_1.pdf` (multi-invoice PDF): line_items
- `multi/batch_2.pdf` (multi-invoice PDF): currency, customer_name, invoice_date, invoice_number, line_items, subtotal, supplier_name, tax, total
- `public/public_000.png` (public (real-format scans)): subtotal
- `public/public_002.png` (public (real-format scans)): subtotal
- `public/public_004.png` (public (real-format scans)): line_items
- `public/public_005.png` (public (real-format scans)): subtotal
- `public/public_007.png` (public (real-format scans)): subtotal
- `public/public_013.png` (public (real-format scans)): line_items, total
- `public/public_019.png` (public (real-format scans)): subtotal
- `public/public_022.png` (public (real-format scans)): supplier_name
- `public/public_023.png` (public (real-format scans)): subtotal
- `public/public_024.png` (public (real-format scans)): subtotal
