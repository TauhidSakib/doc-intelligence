"""Provider-agnostic, schema-constrained JSON generation + embeddings.

Every provider is asked for output that *must* match a JSON schema (Ollama `format`,
OpenAI `response_format=json_schema`, Anthropic forced tool call, Gemini `responseSchema`),
so malformed JSON is structurally impossible rather than "parsed and hoped for".
Plain httpx, no vendor SDKs: one small dependency, easy to audit.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import re
import threading
import time

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


def _retry(fn, attempts=3, base=1.5):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except (httpx.TransportError, httpx.HTTPStatusError, LLMError, json.JSONDecodeError) as e:
            last = e
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status is not None and 400 <= status < 500 and status != 429:
                break  # client error: retrying won't help
            time.sleep(base ** i)
    raise LLMError(f"LLM call failed after retries: {last}")


def generate_json(system: str, user: str, schema: dict, name: str = "invoice",
                  images: list[bytes] | None = None, model: str | None = None) -> dict:
    """images: optional PNG bytes (page renders) for vision-capable models."""
    s = get_settings()
    p = s.llm_provider.lower()
    model = model or s.llm_model
    timeout = httpx.Timeout(s.llm_timeout_s, connect=10)
    b64 = [base64.b64encode(i).decode() for i in images or []]

    if p == "ollama":
        def call():
            msg = {"role": "user", "content": user}
            if b64:
                msg["images"] = b64
            r = httpx.post(f"{s.llm_base_url}/api/chat", timeout=timeout, json={
                "model": model, "stream": False, "format": schema, "keep_alive": "30m",
                "options": {"temperature": 0, "num_ctx": 8192, "seed": 42},
                "messages": [{"role": "system", "content": system}, msg]})
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
    elif p == "openai":
        def call():
            content = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{x}"}} for x in b64]
            r = httpx.post(f"{s.llm_base_url if 'openai' in s.llm_base_url else 'https://api.openai.com'}/v1/chat/completions",
                           timeout=timeout, headers={"Authorization": f"Bearer {s.llm_api_key}"}, json={
                "model": model, "temperature": 0,
                "response_format": {"type": "json_schema", "json_schema": {"name": name, "schema": schema}},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]})
            r.raise_for_status()
            return json.loads(r.json()["choices"][0]["message"]["content"])
    elif p == "anthropic":
        def call():
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": x}}
                       for x in b64] + [{"type": "text", "text": user}]
            r = httpx.post("https://api.anthropic.com/v1/messages", timeout=timeout, headers={
                "x-api-key": s.llm_api_key, "anthropic-version": "2023-06-01"}, json={
                "model": model, "max_tokens": 4096, "temperature": 0, "system": system,
                "tools": [{"name": name, "description": "Record the extracted data", "input_schema": schema}],
                "tool_choice": {"type": "tool", "name": name},
                "messages": [{"role": "user", "content": content}]})
            r.raise_for_status()
            for block in r.json()["content"]:
                if block.get("type") == "tool_use":
                    return block["input"]
            raise LLMError("no tool_use block in response")
    elif p == "gemini":
        def call():
            parts = [{"text": user}] + [{"inline_data": {"mime_type": "image/png", "data": x}} for x in b64]
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                timeout=timeout, headers={"x-goog-api-key": s.llm_api_key}, json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                                         "responseJsonSchema": schema}})
            r.raise_for_status()
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    else:
        raise LLMError(f"LLM provider '{p}' disabled or unknown")
    return _retry(call)


def llm_label() -> str:
    s = get_settings()
    return f"{s.llm_provider}:{s.llm_model}" if s.llm_provider != "none" else "rules"


# ------------------------------------------------------------------ embeddings
def _hash_embed(text: str, dim: int) -> list[float]:
    """Offline fallback: feature-hashed bag of words + char trigrams (keeps search working
    without any model; much weaker than a neural embedding, used only if the model is down)."""
    v = [0.0] * dim
    toks = re.findall(r"[a-z0-9]+", text.lower())
    feats = toks + [t[i:i + 3] for t in toks for i in range(max(1, len(t) - 2))]
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        v[h % dim] += 1.0 if (h >> 64) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


_fe_model = None
_fe_lock = threading.Lock()


def _fastembed(texts: list[str]) -> list[list[float]]:
    """In-process ONNX embedding (nomic-embed-text-v1.5, quantised). No network hop and no
    contention with the LLM for GPU memory - on a 16 GB laptop Ollama cannot keep the chat
    model and the embedding model resident at once, so embed calls queued behind extraction."""
    global _fe_model
    from fastembed import TextEmbedding  # imported lazily: optional dependency
    with _fe_lock:
        if _fe_model is None:
            s = get_settings()
            _fe_model = TextEmbedding(s.embed_model, cache_dir=s.embed_cache_dir or None)
        return [v.tolist() for v in _fe_model.embed(texts)]


def embed(texts: list[str], kind: str = "document") -> list[list[float]]:
    """kind: 'document' or 'query' (nomic models use task prefixes)."""
    s = get_settings()
    texts = [t[:6000] if t else " " for t in texts]
    p = s.embed_provider.lower()
    try:
        if p == "fastembed":
            prefix = "search_query: " if kind == "query" else "search_document: "
            vecs = _fastembed([prefix + t for t in texts])
        elif p == "ollama":
            prefix = "search_query: " if kind == "query" else "search_document: "
            r = httpx.post(f"{s.llm_base_url}/api/embed", timeout=30,
                           json={"model": s.embed_model, "input": [prefix + t for t in texts], "keep_alive": "30m"})
            r.raise_for_status()
            vecs = r.json()["embeddings"]
        elif p == "openai":
            r = httpx.post("https://api.openai.com/v1/embeddings", timeout=120,
                           headers={"Authorization": f"Bearer {s.llm_api_key}"},
                           json={"model": s.embed_model, "input": texts, "dimensions": s.embed_dim})
            r.raise_for_status()
            vecs = [d["embedding"] for d in r.json()["data"]]
        else:
            return [_hash_embed(t, s.embed_dim) for t in texts]
        if vecs and len(vecs[0]) != s.embed_dim:
            raise LLMError(f"embedding dim {len(vecs[0])} != configured {s.embed_dim}")
        return vecs
    except Exception as e:
        log.warning("embedding provider failed (%s); using hash fallback", e)
        return [_hash_embed(t, s.embed_dim) for t in texts]
