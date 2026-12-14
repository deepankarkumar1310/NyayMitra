"""Retrieval over the verified knowledge base.

The knowledge base is small (30 files, ~40 chunks), so the "vector database" is
a JSON file of embeddings and a cosine-similarity scan - no ChromaDB needed.

Embedding backends (config.EMBED_BACKEND):
    gemini  (default) Gemini embeddings over the API. Multilingual, no model
            download, so the server fits in 512 MB (Render free plan).
    minilm  paraphrase-multilingual-MiniLM-L12-v2 run locally with
            sentence-transformers (pip install -r requirements-local.txt).
            Works offline once the model is downloaded.

The index is built automatically on the first question and rebuilt whenever a
knowledge file or the embedding model changes. `python -m app.ingest` builds it
ahead of time.
"""

import hashlib
import json
import logging
import math
import re
import threading
from functools import lru_cache
from pathlib import Path

from . import config

log = logging.getLogger("nyaymitra.rag")

FRONT_MATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
GEMINI_BATCH = 50  # texts per embedding request


class EmbeddingError(RuntimeError):
    """Raised when embeddings cannot be computed (missing key, API error)."""


# --- Knowledge files ------------------------------------------------------


def parse_knowledge_file(path: Path) -> tuple[dict, str]:
    """Split a knowledge markdown file into (metadata, body)."""
    raw = path.read_text(encoding="utf-8")
    meta: dict = {}
    match = FRONT_MATTER.match(raw)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip().lower()] = value.strip()
        raw = raw[match.end():]
    meta.setdefault("title", path.stem)
    meta.setdefault("source", meta["title"])
    meta.setdefault("url", "")
    return meta, raw.strip()


def chunk_text(text: str, max_chars: int = 900) -> list[str]:
    """Chunk by markdown section/paragraph, packing paragraphs up to max_chars."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if current and len(current) + len(para) + 2 > max_chars:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


def load_chunks() -> list[dict]:
    """All knowledge chunks with their metadata, in a stable order."""
    chunks = []
    for path in sorted(config.KNOWLEDGE_DIR.glob("*.md")):
        meta, body = parse_knowledge_file(path)
        for i, chunk in enumerate(chunk_text(body)):
            chunks.append(
                {
                    "id": f"{path.stem}-{i}",
                    "text": f"{meta['title']}\n\n{chunk}",
                    "doc": path.stem,
                    "title": meta["title"],
                    "source": meta["source"],
                    "url": meta["url"],
                }
            )
    return chunks


# --- Embeddings -----------------------------------------------------------


def _normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def _embed_gemini(texts: list[str], is_query: bool) -> list[list[float]]:
    if not config.GEMINI_API_KEY:
        raise EmbeddingError(
            "GEMINI_API_KEY is not set (needed for search). Get a free key at "
            "https://aistudio.google.com/apikey, or set EMBED_BACKEND=minilm."
        )
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    cfg = types.EmbedContentConfig(
        task_type="RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT",
        output_dimensionality=config.GEMINI_EMBED_DIM,
    )
    vectors: list[list[float]] = []
    for start in range(0, len(texts), GEMINI_BATCH):
        batch = texts[start:start + GEMINI_BATCH]
        try:
            response = client.models.embed_content(
                model=config.GEMINI_EMBED_MODEL, contents=batch, config=cfg
            )
        except Exception as exc:  # the SDK raises several error types
            raise EmbeddingError(f"Gemini embedding request failed: {exc}") from exc
        vectors.extend(list(e.values) for e in response.embeddings)
    if len(vectors) != len(texts):
        raise EmbeddingError("Gemini returned the wrong number of embeddings.")
    return vectors


@lru_cache(maxsize=1)
def _minilm():
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise EmbeddingError(
            "EMBED_BACKEND=minilm needs sentence-transformers: "
            "pip install -r requirements-local.txt"
        ) from exc
    return SentenceTransformer(config.MINILM_MODEL)


def _embed_minilm(texts: list[str], is_query: bool) -> list[list[float]]:
    return [list(map(float, v)) for v in _minilm().encode(texts)]


def embed(texts: list[str], is_query: bool = False) -> list[list[float]]:
    """Unit-length embeddings for texts with the configured backend."""
    if config.EMBED_BACKEND == "minilm":
        vectors = _embed_minilm(texts, is_query)
    else:
        vectors = _embed_gemini(texts, is_query)
    return [_normalise(v) for v in vectors]


def embed_model_name() -> str:
    if config.EMBED_BACKEND == "minilm":
        return f"minilm:{config.MINILM_MODEL}"
    return f"gemini:{config.GEMINI_EMBED_MODEL}:{config.GEMINI_EMBED_DIM}"


# --- Index ----------------------------------------------------------------

_lock = threading.Lock()
_cache: dict = {}


def _fingerprint(chunks: list[dict]) -> str:
    h = hashlib.sha256(embed_model_name().encode())
    for c in chunks:
        h.update(c["id"].encode())
        h.update(c["text"].encode())
        h.update(c["url"].encode())
    return h.hexdigest()


def _index_path() -> Path:
    return config.DATA_DIR / f"index-{config.EMBED_BACKEND}.json"


def build_index(force: bool = False) -> dict:
    """Load the index from disk, or embed every chunk and save it."""
    chunks = load_chunks()
    fingerprint = _fingerprint(chunks)
    path = _index_path()
    if not force and path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("fingerprint") == fingerprint:
                return saved
        except (OSError, ValueError):
            pass  # unreadable index: rebuild it
    vectors = embed([c["text"] for c in chunks]) if chunks else []
    index = {"fingerprint": fingerprint, "model": embed_model_name(), "chunks": chunks, "vectors": vectors}
    config.ensure_dirs()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    log.info("Embedded %d knowledge chunks with %s", len(chunks), index["model"])
    return index


def get_index() -> dict:
    """The current index, built once per process (thread-safe)."""
    key = (embed_model_name(), str(_index_path()))
    with _lock:
        if _cache.get("key") != key:
            _cache["index"] = build_index()
            _cache["key"] = key
        return _cache["index"]


def reset_cache() -> None:
    with _lock:
        _cache.clear()


def retrieve(query: str, k: int = config.TOP_K) -> list[dict]:
    """Return up to k knowledge chunks most similar to the query."""
    query = query.strip()
    if not query:
        return []
    index = get_index()
    if not index["chunks"]:
        return []
    q = embed([query], is_query=True)[0]
    scored = sorted(
        ((sum(a * b for a, b in zip(q, v)), i) for i, v in enumerate(index["vectors"])),
        reverse=True,
    )[:k]
    results = []
    for score, i in scored:
        c = index["chunks"][i]
        results.append(
            {
                "text": c["text"],
                "doc": c["doc"],
                "title": c["title"],
                "source": c["source"],
                "url": c["url"],
                "score": round(score, 3),
            }
        )
    return results
