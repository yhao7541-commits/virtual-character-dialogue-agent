from pathlib import Path

from app.memory.file_store import ensure_memory_layout, memory_root, read_memory_index
from app.memory.memory_manager import load_index


def test_write_candidate_updates_matching_topic(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    preferences_path = topics_dir / "preferences.md"
    _write_topic(
        preferences_path,
        name="用户偏好",
        description="用户长期稳定的交互偏好",
        memory_type="preference",
        keywords=["严谨", "简短"],
        priority=5,
        body="- 用户希望回答严谨。",
    )
    topics = load_index("local_user", "character_001")["topics"]
    candidate = {
        "memory_type": "preference",
        "content": "用户希望回答简短。",
        "importance": 4,
        "confidence": 0.9,
        "topic_hint": "用户偏好",
    }

    memory_writer = _memory_writer()
    assert memory_writer.match_topic(candidate, topics)["path"] == "topics/preferences.md"
    result = memory_writer.write_candidate("local_user", "character_001", candidate)

    assert result["status"] == "updated"
    assert result["topic_path"] == "topics/preferences.md"
    assert "用户希望回答简短" in preferences_path.read_text(encoding="utf-8")

def test_write_candidate_refreshes_topic_summary_when_appending(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    preferences_path = memory_root("local_user", "character_001") / "topics" / "preferences.md"
    _write_topic(
        preferences_path,
        name="game preference",
        description="old summary",
        memory_type="preference",
        keywords=["old"],
        priority=4,
        body="- old memory",
    )
    _memory_writer().write_candidate(
        "local_user",
        "character_001",
        {
            "memory_type": "preference",
            "content": "new sanguosha memory",
            "importance": 4,
            "confidence": 0.9,
            "topic_hint": "game preference",
        },
    )

    topic = load_index("local_user", "character_001")["topics"][0]

    assert topic["description"] == "new sanguosha memory"
    assert "sanguosha" in topic["keywords"]


def test_match_topic_ignores_generic_keywords_for_unrelated_preferences(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    nickname_path = memory_root("local_user", "character_001") / "topics" / "nickname.md"
    _write_topic(
        nickname_path,
        name="称呼偏好",
        description="用户希望被叫小胡",
        memory_type="preference",
        keywords=["用户", "偏好", "喜欢", "称呼", "小胡"],
        priority=4,
        body="- 用户希望被叫小胡",
    )
    topics = load_index("local_user", "character_001")["topics"]
    candidate = {
        "memory_type": "preference",
        "content": "用户喜欢玩三国杀",
        "importance": 4,
        "confidence": 0.9,
        "topic_hint": "游戏偏好",
    }

    assert _memory_writer().match_topic(candidate, topics) is None


def test_write_candidate_auto_creates_high_confidence_topic(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")

    result = _memory_writer().write_candidate(
        "local_user",
        "character_001",
        {
            "memory_type": "project",
            "content": "用户正在开发本地虚拟角色对话 Agent 的文件型长期记忆系统。",
            "importance": 5,
            "confidence": 0.92,
            "topic_hint": "本地 Agent 项目",
        },
    )

    assert result["status"] == "created"
    assert result["topic_path"].startswith("topics/")
    assert "本地虚拟角色对话 Agent" in (
        memory_root("local_user", "character_001") / result["topic_path"]
    ).read_text(encoding="utf-8")
    assert result["topic_path"] in read_memory_index("local_user", "character_001")
    assert load_index("local_user", "character_001")["topics"][0]["path"] == result["topic_path"]


def test_write_candidate_auto_creates_common_preference_at_save_threshold(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")

    result = _memory_writer().write_candidate(
        "local_user",
        "character_001",
        {
            "memory_type": "preference",
            "content": "用户喜欢打游戏。",
            "importance": 3,
            "confidence": 0.75,
            "topic_hint": "用户偏好",
        },
    )

    assert result["status"] == "created"
    assert "用户喜欢打游戏" in (
        memory_root("local_user", "character_001") / result["topic_path"]
    ).read_text(encoding="utf-8")


def test_write_from_turn_returns_saved_and_skipped_results(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")

    memory_writer = _memory_writer()
    saved_result = memory_writer.write_from_turn(
        "local_user",
        "character_001",
        "请记住：我希望技术讨论直接、严谨。",
        "好的。",
    )
    skipped_result = memory_writer.write_from_turn(
        "local_user", "character_001", "哈哈，继续", "好的。"
    )

    assert saved_result["saved"][0]["status"] == "created"
    assert skipped_result == {"saved": [], "skipped": []}


def test_write_from_turn_reports_skipped_candidate_details(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"preference","content":"用户询问自己喜欢什么",'
        '"importance":4,"confidence":0.9,"topic_hint":"用户偏好"}]'
    )

    result = _memory_writer().write_from_turn(
        "local_user",
        "character_001",
        "我喜欢什么",
        "我还不知道。",
        llm_client=llm_client,
    )

    assert result["saved"] == []
    assert result["skipped"] == [
        {
            "status": "skipped",
            "reason": "candidate did not pass memory filters",
            "candidate": {
                "memory_type": "preference",
                "content": "用户询问自己喜欢什么",
                "importance": 4,
                "confidence": 0.9,
                "topic_hint": "用户偏好",
            },
        }
    ]


def test_write_from_turn_creates_recallable_chinese_preference(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")

    result = _memory_writer().write_from_turn(
        "local_user",
        "character_001",
        "我喜欢吃西瓜",
        "记住了。",
    )
    topics = load_index("local_user", "character_001")["topics"]

    assert result["saved"][0]["status"] == "created"
    assert {"喜欢", "吃", "西瓜"}.issubset(set(topics[0]["keywords"]))
    recalled = _memory_retriever().retrieve_topics(
        "local_user",
        "character_001",
        "conversation_001",
        "我喜欢吃什么",
    )
    assert "用户喜欢吃西瓜" in recalled[0]["content"]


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


def _memory_writer():
    try:
        from app.memory import memory_writer
    except ImportError as exc:
        raise AssertionError("app.memory.memory_writer is missing") from exc
    return memory_writer


def _memory_retriever():
    try:
        from app.memory import memory_retriever
    except ImportError as exc:
        raise AssertionError("app.memory.memory_retriever is missing") from exc
    return memory_retriever


class RecordingMemoryLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply

    def generate(self, messages):
        return self.reply
