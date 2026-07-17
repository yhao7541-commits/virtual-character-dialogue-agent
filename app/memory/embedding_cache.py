"""Persistent embedding cache for memory topic documents."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.llm.embedding_client import BaseEmbeddingClient
from app.memory.file_store import memory_root

CACHE_SCHEMA_VERSION = 1


def cached_topic_embeddings(
    user_id: str,
    character_id: str,
    docs: list[dict[str, Any]],
    embedding_client: BaseEmbeddingClient,
) -> dict[str, list[float]]:
    if not docs:
        return {}

    cache_path = memory_root(user_id, character_id) / "embedding_index.json"
    model = _model_id(embedding_client)
    cache = _read_cache(cache_path)
    entries = (
        dict(cache.get("entries", {}))
        if cache.get("schema_version") == CACHE_SCHEMA_VERSION and cache.get("model") == model
        else {}
    )

    vectors: dict[str, list[float]] = {}
    misses: list[tuple[str, str, str]] = []
    for doc in docs:
        path = str(doc["path"])
        text = str(doc.get("text", ""))
        content_hash = _content_hash(text)
        cached_vector = _cached_vector(entries.get(path), content_hash)
        if cached_vector is None:
            misses.append((path, text, content_hash))
            continue
        vectors[path] = cached_vector

    if misses:
        missing_vectors = embedding_client.embed_texts([text for _path, text, _hash in misses])
        if len(missing_vectors) != len(misses):
            raise ValueError("Embedding client returned unexpected vector count")
        for (path, _text, content_hash), vector in zip(misses, missing_vectors, strict=True):
            clean_vector = _clean_vector(vector)
            if clean_vector is None:
                raise ValueError("Embedding client returned invalid vector")
            vectors[path] = clean_vector
            entries[path] = {
                "content_hash": content_hash,
                "embedding": clean_vector,
            }
        _write_cache(
            cache_path,
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "model": model,
                "entries": entries,
            },
        )

    return vectors


def _model_id(embedding_client: BaseEmbeddingClient) -> str:
    model = getattr(embedding_client, "model", "")
    return str(model).strip() or embedding_client.__class__.__name__


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_cache(path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_cache(path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _cached_vector(entry: Any, content_hash: str) -> list[float] | None:
    if not isinstance(entry, dict) or entry.get("content_hash") != content_hash:
        return None
    return _clean_vector(entry.get("embedding"))


def _clean_vector(value: Any) -> list[float] | None:
    if not isinstance(value, list):
        return None
    vector = []
    for item in value:
        if not isinstance(item, int | float) or isinstance(item, bool):
            return None
        vector.append(float(item))
    return vector
