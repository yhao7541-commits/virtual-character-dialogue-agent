"""Embedding client abstraction for memory hybrid retrieval."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from collections import Counter
from typing import Any

import httpx

from app.core.config import Settings

DEFAULT_OPENAI_COMPATIBLE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


class BaseEmbeddingClient(ABC):
    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per input text."""


class LocalTokenEmbeddingClient(BaseEmbeddingClient):
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        tokenized = [_tokens(text) for text in texts]
        vocabulary = sorted({token for tokens in tokenized for token in tokens})
        if not vocabulary:
            return [[] for _text in texts]

        return [_dense_vector(Counter(tokens), vocabulary) for tokens in tokenized]


class OpenAICompatibleEmbeddingClient(BaseEmbeddingClient):
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: Any | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = _embedding_api_key(settings)
        self.base_url = _embedding_base_url(settings).rstrip("/")
        self.model = _required_setting(settings.embedding_model, "embedding_model")
        self.http_client = http_client or httpx.Client()
        self.timeout = timeout

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self.http_client.post(
            f"{self.base_url}/embeddings",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "input": texts,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return _embedding_vectors(response.json(), expected_count=len(texts))


def create_embedding_client(settings: Settings) -> BaseEmbeddingClient:
    provider = settings.embedding_provider.strip().lower()
    if provider in {"", "local", "token", "mock"}:
        return LocalTokenEmbeddingClient()
    if provider in {"dashscope", "openai-compatible"}:
        return OpenAICompatibleEmbeddingClient(settings)
    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _embedding_vectors(payload: Any, *, expected_count: int) -> list[list[float]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ValueError("Embedding response does not contain data")

    ordered = sorted(
        (item for item in data if isinstance(item, dict)),
        key=lambda item: item.get("index", 0),
    )
    vectors = [_embedding_vector(item.get("embedding")) for item in ordered]
    if len(vectors) != expected_count:
        raise ValueError("Embedding response count does not match input count")
    return vectors


def _embedding_vector(value: Any) -> list[float]:
    if not isinstance(value, list):
        raise ValueError("Embedding item must be a list")
    vector = []
    for item in value:
        if not isinstance(item, int | float) or isinstance(item, bool):
            raise ValueError("Embedding values must be numbers")
        vector.append(float(item))
    return vector


def _embedding_api_key(settings: Settings) -> str:
    return _required_setting(
        settings.embedding_api_key.strip()
        or settings.llm_api_key.strip()
        or settings.dashscope_api_key.strip(),
        "embedding_api_key",
    )


def _embedding_base_url(settings: Settings) -> str:
    return (
        settings.embedding_base_url.strip()
        or settings.llm_base_url.strip()
        or DEFAULT_OPENAI_COMPATIBLE_BASE_URL
    )


def _required_setting(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be configured")
    return value.strip()


def _tokens(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    normalized = text.strip().lower()
    tokens = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", normalized):
        tokens.append(token)
    for phrase in re.findall(r"[\u4e00-\u9fff]{2,}", normalized):
        tokens.append(phrase)
        for size in (2, 3):
            if len(phrase) >= size:
                for index in range(0, len(phrase) - size + 1):
                    tokens.append(phrase[index : index + size])
    return tokens


def _dense_vector(counts: Counter[str], vocabulary: list[str]) -> list[float]:
    return [float(counts.get(token, 0)) for token in vocabulary]
