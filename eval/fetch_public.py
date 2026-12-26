"""Download a slice of a PUBLIC labelled invoice dataset (independent of our generator):
katanaml-org/invoices-donut-data-v1 (Hugging Face) - scanned invoice images with JSON ground truth.
We use the official *test* split only."""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/dataset/public")
    ap.add_argument("--n", type=int, default=26)
    a = ap.parse_args()
    from datasets import load_dataset

    ds = load_dataset("katanaml-org/invoices-donut-data-v1", split="test")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(ds.select(range(min(a.n, len(ds))))):
        r["image"].convert("RGB").save(out / f"public_{i:03d}.png")
        (out / f"public_{i:03d}.json").write_text(r["ground_truth"])
    print(f"saved {min(a.n, len(ds))} public invoices to {out}")


if __name__ == "__main__":
    main()
