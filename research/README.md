# Research smoke tests

The scripts used to choose the approach (results and discussion: [docs/RESEARCH.md](../docs/RESEARCH.md)).
Run them from the repo root with the backend requirements installed, Tesseract on PATH and Ollama running.

```bash
python eval/generate_dataset.py --out research/ds --n 40          # labelled synthetic data
python eval/fetch_public.py --out research/data_public/katanaml    # public labelled invoices
python research/smoke_ocr.py          # OCR engine x preprocessing    -> results_ocr.json
python research/smoke_cascade.py      # confidence-gated cascade thresholds
python research/smoke_llm.py qwen2.5:7b,llama3.1:8b,gemma2:9b,mistral:7b 4   # naive prompting baseline
python research/bench_pipeline.py qwen2.5:7b,llama3.1:8b,gemma2:9b 4        # the real pipeline
```
`*.json` files are the raw results from the runs quoted in the docs.
