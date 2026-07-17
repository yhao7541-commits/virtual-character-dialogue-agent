"""RAG adapter contract and chunk normalization."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from typing import Any

from app.api.schemas import RetrievedChunk

CONTENT_FIELDS = ("content", "text", "page_content", "snippet")
SOURCE_FIELDS = ("source", "source_file", "file_path", "document")
SCORE_FIELDS = ("score", "relevance_score", "similarity", "rerank_score")
MIN_TOP_K = 1
MAX_TOP_K = 20
DEFAULT_TOP_K = 5
PUBLIC_METADATA_FIELDS = ("chunk_id", "page", "section", "title", "collection", "document_name")


class RAGAdapter(ABC):
    def retrieve(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        """Return normalized RAG chunks for a query."""
        return self._retrieve(query, top_k=validate_top_k(top_k), collection=collection)

    @abstractmethod
    def _retrieve(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        """Run the concrete RAG lookup after public argument validation."""


def validate_top_k(top_k: int) -> int:
    if not isinstance(top_k, int) or isinstance(top_k, bool):
        raise ValueError("top_k must be an integer")
    if top_k < MIN_TOP_K or top_k > MAX_TOP_K:
        raise ValueError(f"top_k must be between {MIN_TOP_K} and {MAX_TOP_K}")
    return top_k


def normalize_chunks(raw_chunks: Iterable[Mapping[str, Any]]) -> list[RetrievedChunk]:
    return [normalize_chunk(raw_chunk) for raw_chunk in raw_chunks]


def normalize_chunk(raw: Mapping[str, Any]) -> RetrievedChunk:
    if not isinstance(raw, Mapping):
        raise ValueError("RAG chunk must be a mapping")

    content = _first_string(raw, CONTENT_FIELDS)
    if not content:
        raise ValueError("RAG chunk content must be a non-empty string")

    return RetrievedChunk(
        content=content,
        source=_source_string(raw) or None,
        score=_first_number(raw, SCORE_FIELDS),
        metadata=_normalize_metadata(raw),
    )


def _first_string(raw: Mapping[str, Any], field_names: tuple[str, ...]) -> str:
    for field_name in field_names:
        value = raw.get(field_name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _source_string(raw: Mapping[str, Any]) -> str:
    for field_name in SOURCE_FIELDS:
        value = raw.get(field_name)
        if isinstance(value, str) and value.strip():
            return _public_source(value, force_basename=field_name == "file_path")
    return ""


def _public_source(value: str, *, force_basename: bool) -> str:
    source = value.strip()
    if force_basename or _looks_like_absolute_path(source):
        return _basename(source)
    return source


def _looks_like_absolute_path(value: str) -> bool:
    normalized = value.replace("\\", "/")
    return (
        bool(re.match(r"^[A-Za-z]:/", normalized))
        or normalized.startswith("/")
        or normalized.startswith("//")
        or normalized.startswith("~")
    )


def _basename(value: str) -> str:
    normalized = value.replace("\\", "/").rstrip("/")
    if not normalized:
        return ""
    return normalized.rsplit("/", 1)[-1]


def _first_number(raw: Mapping[str, Any], field_names: tuple[str, ...]) -> float | None:
    for field_name in field_names:
        value = raw.get(field_name)
        if isinstance(value, int | float):
            return float(value)
    return None


def _normalize_metadata(raw: Mapping[str, Any]) -> dict[str, Any]:
    metadata = raw.get("metadata")
    normalized = {
        field_name: metadata[field_name]
        for field_name in PUBLIC_METADATA_FIELDS
        if isinstance(metadata, Mapping) and field_name in metadata
    }

    for field_name in PUBLIC_METADATA_FIELDS:
        if field_name in raw and field_name not in normalized:
            normalized[field_name] = raw[field_name]

    return normalized
