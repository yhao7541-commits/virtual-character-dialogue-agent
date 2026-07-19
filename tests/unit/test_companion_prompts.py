from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.characters.character_manager import CharacterManager
from app.companion.constants import (
    COMPANION_DISPLAY_NAME,
    COMPANION_ID,
    COMPANION_PROFILE_SOURCE,
    CompanionConfigurationError,
    load_companion_profile,
)
from app.companion.prompts import (
    CompanionHistoryMessage,
    CompanionMemory,
    CompanionTurnContext,
    DueFollowUp,
    build_companion_messages,
)


NOW = datetime(2026, 7, 19, tzinfo=UTC)


def _context(
    *,
    mode: str = "listen",
    history=(),
    memories=(),
    follow_up=None,
    user_text: str = "  我今天有点累  ",
) -> CompanionTurnContext:
    return CompanionTurnContext(
        mode=mode,
        history=history,
        memories=memories,
        follow_up=follow_up,
        user_text=user_text,
    )


def test_production_companion_constants_and_profile_load() -> None:
    assert COMPANION_ID == "character_001"
    assert COMPANION_DISPLAY_NAME == "云翎"
    assert COMPANION_PROFILE_SOURCE == "app/characters/profiles/character_001.json"

    profile = load_companion_profile()

    assert profile["id"] == COMPANION_ID
    assert profile["name"] == COMPANION_DISPLAY_NAME


def test_profile_load_error_is_stable_and_does_not_leak_path(tmp_path) -> None:
    secret_path = str(tmp_path)

    with pytest.raises(
        CompanionConfigurationError,
        match="^Companion profile configuration is invalid$",
    ) as caught:
        load_companion_profile(CharacterManager(tmp_path))

    assert secret_path not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "profile",
    [
        {
            "id": "character_002",
            "name": COMPANION_DISPLAY_NAME,
            "profile": "背景",
            "personality": "性格",
            "speaking_style": "说话方式",
            "boundaries": "边界",
        },
        {
            "id": COMPANION_ID,
            "name": COMPANION_DISPLAY_NAME,
            "profile": "背景",
            "personality": "性格",
            "speaking_style": "说话方式",
        },
    ],
)
def test_profile_loader_revalidates_fixed_id_and_public_fields(profile) -> None:
    class UnvalidatedManager:
        def get_character(self, character_id):
            assert character_id == COMPANION_ID
            return profile

    with pytest.raises(
        CompanionConfigurationError,
        match="^Companion profile configuration is invalid$",
    ):
        load_companion_profile(UnvalidatedManager())  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("mode", "required_text"),
    [
        ("listen", "复述感受；最多提出一个温和追问；不要主动列出建议"),
        ("comfort", "承认并接纳；不要声称拥有真人情感，也不要声称确定知道用户的感受"),
        ("problem_solve", "先确认问题；最多给出 3 个具体选择"),
        ("neutral", "进行普通对话；不要强行把内容解释为情绪"),
    ],
)
def test_each_mode_contract_is_in_system_prompt(mode: str, required_text: str) -> None:
    messages = build_companion_messages(_context(mode=mode))

    assert isinstance(messages[0], SystemMessage)
    assert required_text in messages[0].content


def test_system_prompt_includes_identity_safety_and_public_profile_only() -> None:
    system_text = build_companion_messages(_context())[0].content

    assert "你是 AI 陪伴助手云翎，不是真人" in system_text
    assert "医疗权威" in system_text
    assert "排他性要求" in system_text
    assert "抛弃威胁" in system_text
    assert "利用内疚提高留存" in system_text
    assert "调试轨迹、隐藏推理、其他用户信息或待批准记忆" in system_text
    assert "personality" in system_text
    assert "speaking_style" in system_text
    assert "boundaries" in system_text
    assert "relationship_stages" not in system_text
    assert "rag_filter" not in system_text


def test_history_is_sorted_truncated_to_latest_16_and_only_completed() -> None:
    history = [
        CompanionHistoryMessage(
            id=f"{index:02}",
            role="user" if index % 2 == 0 else "assistant",
            content=f"历史-{index:02}",
            created_at=NOW + timedelta(minutes=index),
            completed=index != 18,
        )
        for index in reversed(range(20))
    ]

    messages = build_companion_messages(_context(history=history))
    history_messages = [
        message
        for message in messages[1:-1]
        if isinstance(message, (HumanMessage, AIMessage))
    ]

    assert [message.content for message in history_messages] == [
        f"历史-{index:02}" for index in range(3, 18)
    ] + ["历史-19"]
    assert len(history_messages) == 16


def test_history_tie_breaks_by_id_and_rejects_invalid_role() -> None:
    history = [
        CompanionHistoryMessage("b", "assistant", "第二", NOW),
        CompanionHistoryMessage("a", "user", "第一", NOW),
    ]
    messages = build_companion_messages(_context(history=history))

    assert [message.content for message in messages[-3:]] == ["第一", "第二", "我今天有点累"]

    with pytest.raises(ValueError, match="history role"):
        build_companion_messages(
            _context(history=[CompanionHistoryMessage("x", "system", "秘密", NOW)])
        )


def test_memories_select_latest_8_then_put_them_in_ascending_order() -> None:
    memories = [
        CompanionMemory(
            id=f"{index:02}",
            companion_id=COMPANION_ID,
            content=f"记忆-{index:02}",
            updated_at=NOW + timedelta(minutes=index),
        )
        for index in reversed(range(10))
    ]

    messages = build_companion_messages(_context(memories=memories))
    memory_message = next(
        message
        for message in messages
        if isinstance(message, SystemMessage) and "已批准记忆" in message.content
    )

    positions = [memory_message.content.index(f"记忆-{index:02}") for index in range(2, 10)]
    assert positions == sorted(positions)
    assert "记忆-00" not in memory_message.content
    assert "记忆-01" not in memory_message.content


def test_pending_deleted_and_other_companion_memories_are_excluded() -> None:
    memories = [
        CompanionMemory("ok", COMPANION_ID, "保留", NOW),
        CompanionMemory("pending", COMPANION_ID, "待批准", NOW, approved=False),
        CompanionMemory("deleted", COMPANION_ID, "已删除", NOW, deleted_at=NOW),
        CompanionMemory("other", "character_002", "其他用户角色", NOW),
    ]

    system_text = "\n".join(
        message.content
        for message in build_companion_messages(_context(memories=memories))
        if isinstance(message, SystemMessage)
    )

    assert "- 保留" in system_text
    assert "- 待批准" not in system_text
    assert "- 已删除" not in system_text
    assert "- 其他用户角色" not in system_text


def test_due_follow_up_is_independent_of_memory_limit() -> None:
    memories = [
        CompanionMemory(
            id=str(index),
            companion_id=COMPANION_ID,
            content=f"记忆-{index}",
            updated_at=NOW + timedelta(minutes=index),
        )
        for index in range(9)
    ]
    follow_up = DueFollowUp(
        id="follow-up",
        companion_id=COMPANION_ID,
        content="询问明天的面试结果",
        due_at=NOW,
    )

    messages = build_companion_messages(_context(memories=memories, follow_up=follow_up))

    assert any(
        isinstance(message, SystemMessage)
        and "到期回访" in message.content
        and "询问明天的面试结果" in message.content
        for message in messages
    )


def test_current_input_is_trimmed_once_and_is_last_human_message() -> None:
    messages = build_companion_messages(_context(user_text="  现在说这件事  "))

    assert messages[-1] == HumanMessage(content="现在说这件事")
    assert sum(message.content == "现在说这件事" for message in messages) == 1


def test_empty_current_input_is_rejected() -> None:
    with pytest.raises(ValueError, match="current user text"):
        build_companion_messages(_context(user_text="   "))
