from pathlib import Path

import pytest

from app.memory.file_store import ensure_memory_layout, memory_root


def test_score_topic_prefers_matching_keywords_and_description() -> None:
    memory_retriever = _memory_retriever()
    topic = {
        "name": "用户偏好",
        "description": "用户长期稳定的回答风格",
        "type": "preference",
        "keywords": ["严谨", "简短"],
        "priority": 5,
    }

    matching_score = memory_retriever.score_topic("请用严谨简短的回答风格", topic)
    unrelated_score = memory_retriever.score_topic("今天天气不错", topic)

    assert matching_score > unrelated_score
    assert matching_score >= 4.0


def test_hybrid_score_uses_0_7_vector_and_0_3_bm25_weights() -> None:
    assert _memory_retriever().hybrid_score(0.8, 0.5) == pytest.approx(0.71)


def test_retrieve_topics_orders_by_weighted_hybrid_scores(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "vector.md",
        name="游戏偏好",
        description="用户喜欢玩三国杀",
        memory_type="preference",
        keywords=["三国杀"],
        priority=4,
        body="- 用户喜欢玩三国杀",
    )
    _write_topic(
        topics_dir / "bm25.md",
        name="饮食偏好",
        description="用户喜欢吃西瓜",
        memory_type="preference",
        keywords=["西瓜"],
        priority=4,
        body="- 用户喜欢吃西瓜",
    )
    memory_retriever = _memory_retriever()
    monkeypatch.setattr(
        memory_retriever,
        "_vector_scores",
        lambda _query, docs, **_kwargs: {"topics/vector.md": 0.9, "topics/bm25.md": 0.2},
    )
    monkeypatch.setattr(
        memory_retriever,
        "_bm25_scores",
        lambda _query, docs: {"topics/vector.md": 0.1, "topics/bm25.md": 1.0},
    )

    topics = memory_retriever.retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "我平时玩什么",
        top_k=2,
    )

    assert [topic["path"] for topic in topics] == ["topics/vector.md", "topics/bm25.md"]
    assert topics[0]["retrieval_method"] == "hybrid"
    assert topics[0]["vector_score"] == 0.9
    assert topics[0]["bm25_score"] == 0.1
    assert topics[0]["score"] == pytest.approx(0.66)


def test_retrieve_topics_uses_embedding_client_for_vector_scores(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "games.md",
        name="游戏偏好",
        description="用户喜欢玩三国杀",
        memory_type="preference",
        keywords=["三国杀"],
        priority=4,
        body="- 用户喜欢玩三国杀",
    )
    _write_topic(
        topics_dir / "food.md",
        name="饮食偏好",
        description="用户喜欢吃西瓜",
        memory_type="preference",
        keywords=["西瓜"],
        priority=4,
        body="- 用户喜欢吃西瓜",
    )
    embedding_client = StaticEmbeddingClient(
        {
            "用户喜欢玩的游戏": [1.0, 0.0],
            "游戏偏好\n用户喜欢玩三国杀\n三国杀\n# 游戏偏好\n\n- 用户喜欢玩三国杀": [
                1.0,
                0.0,
            ],
            "饮食偏好\n用户喜欢吃西瓜\n西瓜\n# 饮食偏好\n\n- 用户喜欢吃西瓜": [
                0.0,
                1.0,
            ],
        }
    )

    topics = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "用户喜欢玩的游戏",
        top_k=2,
        embedding_client=embedding_client,
    )

    assert [topic["path"] for topic in topics] == ["topics/games.md", "topics/food.md"]
    assert topics[0]["vector_score"] == pytest.approx(1.0)
    assert topics[1]["vector_score"] == pytest.approx(0.0)


def test_retrieve_topics_caches_topic_embeddings(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "games.md",
        name="游戏偏好",
        description="用户喜欢玩三国杀",
        memory_type="preference",
        keywords=["三国杀"],
        priority=4,
        body="- 用户喜欢玩三国杀",
    )
    doc_text = "游戏偏好\n用户喜欢玩三国杀\n三国杀\n# 游戏偏好\n\n- 用户喜欢玩三国杀"
    embedding_client = StaticEmbeddingClient(
        {
            "用户喜欢玩的游戏": [1.0, 0.0],
            doc_text: [1.0, 0.0],
        }
    )

    first = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_cache_first",
        "用户喜欢玩的游戏",
        top_k=1,
        embedding_client=embedding_client,
    )
    first_call_count = len(embedding_client.calls)
    second = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_cache_second",
        "用户喜欢玩的游戏",
        top_k=1,
        embedding_client=embedding_client,
    )

    assert first[0]["path"] == "topics/games.md"
    assert second[0]["path"] == "topics/games.md"
    assert any(doc_text in call for call in embedding_client.calls[:first_call_count])
    assert embedding_client.calls[first_call_count:] == [["用户喜欢玩的游戏"]]
    assert (memory_root("local_user", "character_001") / "embedding_index.json").is_file()


def test_retrieve_topics_orders_by_relevance_and_applies_cooldown(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_memory_topics()

    first = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "请保持严谨的回答风格",
    )
    second = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "请保持严谨的回答风格",
    )

    assert [topic["path"] for topic in first] == ["topics/preferences.md"]
    assert first[0]["content"].startswith("# 用户偏好")
    assert second == []


def test_strong_match_bypasses_cooldown(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_memory_topics()
    query = "用户偏好 严谨 简短 回答风格 偏好"

    first = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        query,
    )
    second = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        query,
    )

    assert _memory_retriever().should_bypass_cooldown(
        _memory_retriever().score_topic(query, first[0])
    )
    assert [topic["path"] for topic in second] == ["topics/preferences.md"]


def test_retrieve_topics_uses_topic_body_for_existing_chinese_preference(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "preference.md",
        name="用户偏好",
        description="用户偏好",
        memory_type="preference",
        keywords=["用户偏好"],
        priority=4,
        body="- 用户喜欢吃西瓜",
    )

    topics = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "我喜欢吃什么",
    )

    assert [topic["path"] for topic in topics] == ["topics/preference.md"]
    assert "用户喜欢吃西瓜" in topics[0]["content"]


def test_retrieve_topics_loads_preferences_for_generic_interest_questions(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "preference.md",
        name="用户偏好",
        description="用户长期稳定的兴趣偏好",
        memory_type="preference",
        keywords=["用户偏好"],
        priority=4,
        body="- 用户喜欢打游戏",
    )

    topics = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "我的爱好是什么",
    )

    assert [topic["path"] for topic in topics] == ["topics/preference.md"]
    assert "用户喜欢打游戏" in topics[0]["content"]


def _prepare_memory_topics() -> None:
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "preferences.md",
        name="用户偏好",
        description="用户长期稳定的回答风格",
        memory_type="preference",
        keywords=["严谨", "简短"],
        priority=5,
        body="- 用户希望回答直接、严谨。",
    )
    _write_topic(
        topics_dir / "project.md",
        name="本地 Agent 项目",
        description="长期项目目标和架构决策",
        memory_type="project",
        keywords=["Agent", "长期记忆"],
        priority=4,
        body="- 用户正在开发本地 Agent。",
    )


def _write_topic(
    path: Path,
    *,
    name: str,
    description: str,
    memory_type: str,
    keywords: list[str],
    priority: int,
    body: str,
) -> None:
    path.write_text(
        "\n".join(
            [
                "---",
                f"name: {name}",
                f"description: {description}",
                f"type: {memory_type}",
                "keywords:",
                *[f"  - {keyword}" for keyword in keywords],
                f"priority: {priority}",
                "---",
                f"# {name}",
                "",
                body,
            ]
        ),
        encoding="utf-8",
    )


def _memory_retriever():
    try:
        from app.memory import memory_retriever
    except ImportError as exc:
        raise AssertionError("app.memory.memory_retriever is missing") from exc
    return memory_retriever


class StaticEmbeddingClient:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [self.vectors[text] for text in texts]
