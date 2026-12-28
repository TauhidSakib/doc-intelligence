"""Capture a read-only snapshot of a running DocIntel API for the static demo (GitHub Pages).

Every JSON file is a real API response. Usage, with the stack running and the sample set processed:
    API_KEY=... python3 frontend/scripts/demo_snapshot.py
Writes frontend/demo-data/, which the Pages workflow copies to public/demo/ before the static build.
"""
import json
import os
import pathlib
import shutil
import urllib.parse
import urllib.request

API = os.environ.get("API_URL", "http://localhost:8000")
KEY = os.environ["API_KEY"]
OUT = pathlib.Path(__file__).resolve().parent.parent / "demo-data"

EXAMPLES = ["medical supplies", "cloud hosting", "laptop stand", "office furniture"]
MODES = ["hybrid", "keyword", "semantic"]
SCOPES = ["all", "invoices", "pages"]


def get(path: str) -> bytes:
    r = urllib.request.Request(API + path, headers={"X-API-Key": KEY})
    with urllib.request.urlopen(r, timeout=60) as resp:
        return resp.read()


def save(rel: str, data: bytes) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def search_key(q: str, mode: str, scope: str) -> str:
    return f"{mode}__{scope}__{q.replace(' ', '_')}"


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    save("health.json", get("/health"))
    save("stats.json", get("/api/stats"))
    docs = json.loads(get("/api/documents?limit=500&offset=0"))
    save("documents.json", json.dumps(docs).encode())
    for d in docs:
        i = d["id"]
        save(f"documents/{i}.json", get(f"/api/documents/{i}"))
        save(f"documents/{i}/pages.json", get(f"/api/documents/{i}/pages"))
        ext = pathlib.Path(d["original_name"]).suffix
        try:
            save(f"documents/{i}/file{ext}", get(f"/api/documents/{i}/file"))
        except Exception as e:  # e.g. a file the API refuses to serve
            print("no original for", d["original_name"], e)
        if d["file_type"] in ("pdf", "image") and d["page_count"]:
            for n in range(1, d["page_count"] + 1):
                save(f"documents/{i}/pages/{n}.png", get(f"/api/documents/{i}/pages/{n}/image"))
    save("review-queue.json", get("/api/review-queue?limit=500"))
    save("cross-verification.json", get("/api/cross-verification"))
    save("invoices.csv", get("/api/export/invoices.csv"))
    # real backend results for the example queries (every mode and scope), plus the unfiltered list
    for q in EXAMPLES + [""]:
        for mode in MODES:
            for scope in SCOPES:
                qs = urllib.parse.urlencode({k: v for k, v in {"q": q, "mode": mode, "scope": scope}.items() if v})
                save(f"search/{search_key(q, mode, scope)}.json", get(f"/api/search?{qs}"))
    print("snapshot:", OUT, sum(1 for _ in OUT.rglob("*") if _.is_file()), "files")


if __name__ == "__main__":
    main()
