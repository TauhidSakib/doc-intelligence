# AI usage disclosure and prompts

## 1. AI inside the product (runtime)

| Where | Model | Purpose |
|---|---|---|
| Invoice field extraction | Local **qwen2.5 7B** via Ollama (default). Switchable to OpenAI / Anthropic / Gemini with `LLM_PROVIDER` | Turns page text into the invoice JSON schema |
| Vision fallback (optional, `VISION_MODEL`) | Local **qwen2.5-VL 7B** via Ollama | Re-reads poor scans from the page image when OCR confidence is low or totals don't reconcile; result kept only if it reconciles better |
| Semantic search | **nomic-embed-text-v1.5** (768-d), in-process via fastembed/ONNX | Embeddings of invoice summaries and page text |
| OCR | Tesseract 5 (LSTM) + RapidOCR (PP-OCR ONNX) | Text from scanned pages and images |

Not delegated to AI: amount/date parsing, grounding checks, validation rules, duplicate detection,
cross-verification and spreadsheet parsing are all deterministic code, so they can be audited and tested.

### Extraction system prompt (verbatim, `backend/app/pipeline/extract.py`)

```text
You are a meticulous accounts-payable clerk extracting data from ONE invoice.
The text may come from OCR and contain noise. Return JSON matching the schema.

STRICT RULES
1. Copy every value EXACTLY as it is printed in the text (same digits, same date format, same symbols).
   Do NOT reformat, convert, calculate or translate anything.
2. If a field is not clearly printed, return null. Never guess, never compute a missing total/tax/subtotal.
3. invoice_number: the value after a label like "Invoice No", "Invoice #", "Bill No", "Inv". Not a PO, order, tax ID or phone number.
4. invoice_date: the issue/invoice date as printed (not the due date).
5. supplier_name: the company that ISSUED the invoice (seller/vendor, usually at the top). Name only, no address.
6. customer_name: the party being billed ("Bill To", "Customer", "Client", "Sold To"). Name only, no address.
7. currency: the currency symbol or code exactly as printed (e.g. "$", "€", "GBP", "BDT"), else null.
8. subtotal = net amount before tax. tax = tax/VAT/GST amount (not the rate). total = final amount payable.
9. line_items: one entry per product/service row, in order; amount = the line total as printed.
   Do not include subtotal/tax/total rows as line items.
```

User message: `INVOICE TEXT:\n<<<\n{page text}\n>>>`. Output is constrained to a JSON schema
(all values strings or null, `line_items` *before* `subtotal/tax/total`). Temperature 0, fixed seed.

### Self-correction prompt (only when totals do not reconcile)

```text
{original user message}

Your previous answer was:
{previous JSON}
It has these inconsistencies: {e.g. "line item amounts sum to 125.0 but subtotal is 250.0"}.
Re-read the document carefully (line-item rows, subtotal, tax and total rows) and answer again.
Still copy values exactly as printed; if the document itself is inconsistent, keep the printed values.
```

### Vision fallback prefix (prepended to the user message, page images attached)

```text
The invoice page image(s) are attached; the OCR text below may contain errors - trust the image for layout and characters.
```

The system prompt, JSON schema and grounding checks are the same as for the text path, so a vision
answer is still deleted field by field if the value is not in the document text.

## 2. AI used to build the project (development)

I used **Claude (Anthropic) via Claude Code** as a pair-programming assistant during development.

* **What AI helped with:** scaffolding boilerplate (FastAPI routers, SQLAlchemy models, React
  pages), writing the first drafts of tests, the synthetic dataset generator, and documentation
  drafts.
* **What I did and decided:** the research questions and smoke-test design, choosing the approach
  from measured results (OCR cascade threshold, column-aware layout, schema field order,
  grounding policy, model choice), reviewing and debugging the code, and running and interpreting
  every evaluation. All metrics in this repository were **measured by running the code**. None are
  estimated or AI-generated.
* **Representative prompts I gave the assistant:**
  - "Research which approach works best for invoice extraction (OCR engines, PDF parsers, LLM vs
    vision models) using reputable sources, then smoke-test the options on labelled data before
    building."
  - "Build the system so it covers every task in the assignment PDF: document processing, AI
    extraction, validation, REST API with background jobs, Postgres with keyword and semantic
    search, a Next.js UI, tests and an evaluation with real metrics."
  - "Values must never be invented: if the model returns something not in the document, remove it
    and flag it."
  - "Debug why subtotal is almost always null in the benchmark." (This led to the schema-order finding.)

Every AI-produced change was reviewed, executed and tested before it was kept. The test suite
(147 tests, run in CI on every push) and the evaluation scripts are how the work was verified.

**Other AI-assisted parts, for full transparency:**
* **Fig. 8 (Claude comparison):** Claude Opus 5.5 read the 12 hardest scans directly in a Claude Code
  session, without access to the labels; its answers are committed and scored by the same script as the
  main evaluation ([RESULTS.md §8](RESULTS.md)). It was not run through the app's pipeline.
* **Figures:** generated by `research/make_figures.py` from the committed result files.
* **Walkthrough video:** the screen recording was driven by an automated Playwright script; the
  narration is my own.
* **UI motion and security hardening:** implemented with the assistant, then reviewed and covered by
  tests (`backend/tests/test_security.py`).
