"""Rule-based memory topic retrieval with session cooldown."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from app.llm.embedding_client import BaseEmbeddingClient, cosine_similarity
from app.memory.embedding_cache import cached_topic_embeddings
from app.memory.file_store import memory_root
from app.memory.frontmatter import parse_frontmatter
from app.memory.keyword_utils import extract_recall_keywords
from app.memory.memory_manager import load_index, load_session_state, mark_topics_loaded

COOLDOWN_TURNS = 3
MIN_SCORE = 2.0
MIN_HYBRID_SCORE = 0.05
STRONG_MATCH_THRESHOLD = 6.0
VECTOR_WEIGHT = 0.7
BM25_WEIGHT = 0.3
TYPE_KEYWORDS = {
    "profile": ("名字", "称呼", "身份", "用户"),
    "preference": ("偏好", "风格", "要求", "希望", "喜欢", "爱好", "兴趣"),
    "project": ("项目", "架构", "实现", "agent", "长期记忆"),
    "event": ("事件", "决定", "完成"),
    "relationship": ("关系", "熟悉", "信任"),
    "boundary": ("边界", "不要", "不希望"),
}
GENERIC_PREFERENCE_QUERY_KEYWORDS = ("喜欢", "爱好", "兴趣", "偏好")


def hybrid_score(
    vector_score: float,
    bm25_score: float,
    *,
    vector_weight: float = VECTOR_WEIGHT,
    bm25_weight: float = BM25_WEIGHT,
) -> float:
    return float(vector_score) * vector_weight + float(bm25_score) * bm25_weight


def score_topic(query: str, topic: dict[str, Any]) -> float:
    normalized_query = _normalize(query)
    if not normalized_query:
        return 0.0

    score = 0.0
    query_keywords = extract_recall_keywords(query)
    if _contains(normalized_query, topic.get("name")):
        score += 3.0

    for keyword in topic.get("keywords", []):
        if _contains(normalized_query, keyword):
            score += 2.0

    if _contains(normalized_query, topic.get("description")):
        score += 1.0
    score += _recall_keyword_score(query_keywords, topic.get("content"))

    memory_type = str(topic.get("type", "")).lower()
    score += _memory_type_score(normalized_query, memory_type)

    priority = topic.get("priority", 0)
    if isinstance(priority, int | float):
        score += float(priority) * 0.2
    return score


def retrieve_topics(
    user_id: str,
    character_id: str,
    conversation_id: str,
    query: str,
    top_k: int = 3,
    embedding_client: BaseEmbeddingClient | None = None,
) -> list[dict[str, Any]]:
    index = load_index(user_id, character_id)
    session_state = load_session_state(user_id, character_id, conversation_id)
    loaded_topics = session_state.get("loaded_topics", {})
    current_turn = int(session_state.get("current_turn", 0))

    docs = []
    for topic in index.get("topics", []):
        if not isinstance(topic, dict):
            continue
        content = _topic_body(user_id, character_id, topic)
        legacy_score = score_topic(query, {**topic, "content": content})
        docs.append(
            {
                "path": topic["path"],
                "topic": topic,
                "content": content,
                "text": _document_text(topic, content),
                "legacy_score": legacy_score,
            }
        )

    vector_scores = _vector_scores(
        query,
        docs,
        embedding_client=embedding_client,
        user_id=user_id,
        character_id=character_id,
    )
    bm25_scores = _bm25_scores(query, docs)

    candidates = []
    for doc in docs:
        topic = doc["topic"]
        path = str(doc["path"])
        vector = float(vector_scores.get(path, 0.0))
        bm25 = float(bm25_scores.get(path, 0.0))
        score = hybrid_score(vector, bm25)
        legacy_score = float(doc["legacy_score"])
        if score < MIN_HYBRID_SCORE and legacy_score < MIN_SCORE:
            continue
        if _in_cooldown(topic, loaded_topics, current_turn, legacy_score):
            continue
        candidates.append(
            {
                **topic,
                "score": score,
                "vector_score": vector,
                "bm25_score": bm25,
                "retrieval_method": "hybrid",
                "content": doc["content"],
            }
        )

    candidates.sort(key=lambda topic: topic["score"], reverse=True)
    selected = candidates[:top_k]
    if selected:
        mark_topics_loaded(conversation_id, [topic["path"] for topic in selected])
    return selected


def should_bypass_cooldown(score: float) -> bool:
    return score >= STRONG_MATCH_THRESHOLD


def _in_cooldown(
    topic: dict[str, Any],
    loaded_topics: dict[str, Any],
    current_turn: int,
    score: float,
) -> bool:
    loaded = loaded_topics.get(topic.get("path"))
    if not isinstance(loaded, dict):
        return False
    last_loaded_turn = int(loaded.get("last_loaded_turn", 0))
    return current_turn - last_loaded_turn < COOLDOWN_TURNS and not should_bypass_cooldown(score)


def _topic_body(user_id: str, character_id: str, topic: dict[str, Any]) -> str:
    topic_path = memory_root(user_id, character_id) / str(topic["path"])
    _data, body = parse_frontmatter(topic_path.read_text(encoding="utf-8"))
    return body.strip()


def _document_text(topic: dict[str, Any], content: str) -> str:
    values = [
        topic.get("name"),
        topic.get("description"),
        " ".join(keyword for keyword in topic.get("keywords", []) if isinstance(keyword, str)),
        content,
    ]
    return "\n".join(value for value in values if isinstance(value, str) and value.strip())


def _vector_scores(
    query: str,
    docs: list[dict[str, Any]],
    embedding_client: BaseEmbeddingClient | None = None,
    *,
    user_id: str = "",
    character_id: str = "",
) -> dict[str, float]:
    if embedding_client is not None:
        return _embedding_vector_scores(
            query,
            docs,
            embedding_client,
            user_id=user_id,
            character_id=character_id,
        )

    query_vector = _token_vector(query)
    scores = {}
    for doc in docs:
        path = str(doc["path"])
        scores[path] = _cosine_similarity(query_vector, _token_vector(str(doc.get("text", ""))))
    return scores


def _embedding_vector_scores(
    query: str,
    docs: list[dict[str, Any]],
    embedding_client: BaseEmbeddingClient,
    *,
    user_id: str = "",
    character_id: str = "",
) -> dict[str, float]:
    if not docs:
        return {}
    query_vectors = embedding_client.embed_texts([query])
    if len(query_vectors) != 1:
        raise ValueError("Embedding client returned unexpected vector count")

    query_vector = query_vectors[0]
    doc_vectors = (
        cached_topic_embeddings(user_id, character_id, docs, embedding_client)
        if user_id and character_id
        else _uncached_doc_embeddings(docs, embedding_client)
    )
    scores = {}
    for doc in docs:
        path = str(doc["path"])
        scores[path] = cosine_similarity(query_vector, doc_vectors.get(path, []))
    return scores


def _uncached_doc_embeddings(
    docs: list[dict[str, Any]],
    embedding_client: BaseEmbeddingClient,
) -> dict[str, list[float]]:
    vectors = embedding_client.embed_texts([str(doc.get("text", "")) for doc in docs])
    if len(vectors) != len(docs):
        raise ValueError("Embedding client returned unexpected vector count")
    return {str(doc["path"]): vector for doc, vector in zip(docs, vectors, strict=True)}


def _bm25_scores(query: str, docs: list[dict[str, Any]]) -> dict[str, float]:
    query_tokens = _tokens(query)
    if not query_tokens or not docs:
        return {}

    doc_tokens = {str(doc["path"]): _tokens(str(doc.get("text", ""))) for doc in docs}
    avg_doc_len = sum(len(tokens) for tokens in doc_tokens.values()) / max(len(doc_tokens), 1)
    doc_count = len(doc_tokens)
    document_frequency = Counter(
        token
        for tokens in doc_tokens.values()
        for token in set(tokens)
    )
    raw_scores = {}
    for path, tokens in doc_tokens.items():
        token_counts = Counter(tokens)
        doc_len = len(tokens)
        score = 0.0
        for token in query_tokens:
            frequency = token_counts.get(token, 0)
            if frequency == 0:
                continue
            score += _bm25_term_score(
                frequency=frequency,
                doc_len=doc_len,
                avg_doc_len=avg_doc_len,
                doc_count=doc_count,
                doc_frequency=document_frequency[token],
            )
        raw_scores[path] = score
    return _normalize_scores(raw_scores)


def _bm25_term_score(
    *,
    frequency: int,
    doc_len: int,
    avg_doc_len: float,
    doc_count: int,
    doc_frequency: int,
) -> float:
    k1 = 1.5
    b = 0.75
    idf = math.log(1 + (doc_count - doc_frequency + 0.5) / (doc_frequency + 0.5))
    denominator = frequency + k1 * (1 - b + b * doc_len / max(avg_doc_len, 1.0))
    return idf * (frequency * (k1 + 1)) / denominator


def _normalize_scores(scores: dict[str, float]) -> dict[str, float]:
    max_score = max(scores.values(), default=0.0)
    if max_score <= 0:
        return {key: 0.0 for key in scores}
    return {key: value / max_score for key, value in scores.items()}


def _token_vector(text: str) -> Counter[str]:
    return Counter(_tokens(text))


def _cosine_similarity(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right.get(token, 0) for token, value in left.items())
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _tokens(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []

    normalized = text.strip().lower()
    tokens: list[str] = []
    for keyword in extract_recall_keywords(normalized):
        _append_token(tokens, keyword.lower())
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", normalized):
        _append_token(tokens, token)
    for phrase in re.findall(r"[\u4e00-\u9fff]{2,}", normalized):
        _append_token(tokens, phrase)
        for size in (2, 3):
            if len(phrase) >= size:
                for index in range(0, len(phrase) - size + 1):
                    _append_token(tokens, phrase[index : index + size])
    return tokens


def _append_token(tokens: list[str], token: str) -> None:
    if token and token not in {"什么", "哪个", "哪些", "用户"}:
        tokens.append(token)


def _contains(normalized_query: str, value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    return _normalize(value) in normalized_query


def _normalize(value: str) -> str:
    return value.strip().lower()


def _recall_keyword_score(query_keywords: list[str], content: Any) -> float:
    if not isinstance(content, str) or not content.strip() or not query_keywords:
        return 0.0

    content_keywords = set(extract_recall_keywords(content))
    overlap = [keyword for keyword in query_keywords if keyword in content_keywords]
    if len(overlap) >= 2:
        return float(len(overlap)) * 0.75
    if overlap and overlap[0] not in {"喜欢", "希望", "偏好"}:
        return 1.0
    return 0.0


def _memory_type_score(normalized_query: str, memory_type: str) -> float:
    type_keywords = TYPE_KEYWORDS.get(memory_type, ())
    if not any(_contains(normalized_query, keyword) for keyword in type_keywords):
        return 0.0
    if memory_type == "preference" and any(
        _contains(normalized_query, keyword) for keyword in GENERIC_PREFERENCE_QUERY_KEYWORDS
    ):
        return 2.0
    return 1.0
