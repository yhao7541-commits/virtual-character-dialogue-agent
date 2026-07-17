import pytest

from app.agent.prompt_builder import (
    build_chat_prompt,
    build_system_prompt,
    format_character_block,
    format_memory_block,
    format_rag_block,
    format_safety_block,
)


def test_format_character_block_includes_public_persona_fields_only() -> None:
    character = sample_character()
    character["debug_notes"] = "never show this"
    character["rag_filter"] = {"secret": "internal"}
    character["usage_scope"] = "local_learning_only"

    block = format_character_block(character)

    assert "云翎" in block
    assert "北境边城" in block
    assert "冷静" in block
    assert "语气平稳" in block
    assert "never show this" not in block
    assert "rag_filter" not in block
    assert "local_learning_only" not in block


def test_format_safety_block_includes_character_boundaries() -> None:
    block = format_safety_block(sample_character())

    assert "不得声称自己是真人" in block
    assert "不得提供危险建议" in block


def test_format_memory_block_handles_empty_memories_explicitly() -> None:
    assert format_memory_block([]) == "【长期记忆】\n无可用记忆。"


def test_format_memory_block_lists_memory_content_without_internal_ids() -> None:
    memories = [
        {
            "id": "mem_001",
            "memory_type": "project",
            "content": "用户正在做本地 Agent 项目。",
            "importance": 5,
            "confidence": 0.9,
        }
    ]

    block = format_memory_block(memories)

    assert "用户正在做本地 Agent 项目。" in block
    assert "project" in block
    assert "mem_001" not in block


def test_format_rag_block_handles_empty_chunks_explicitly() -> None:
    assert format_rag_block([]) == "【RAG 上下文】\n无可用检索片段。"


def test_format_rag_block_lists_chunks_without_metadata_dump() -> None:
    chunks = [
        {
            "content": "角色设定资料片段。",
            "source": "profile.md",
            "score": 0.87,
            "metadata": {"debug_id": "chunk-secret"},
        }
    ]

    block = format_rag_block(chunks)

    assert "角色设定资料片段。" in block
    assert "profile.md" in block
    assert "0.87" in block
    assert "chunk-secret" not in block


def test_build_system_prompt_combines_character_and_safety_boundaries() -> None:
    prompt = build_system_prompt(sample_character())

    assert "你正在扮演一个本地对话角色" in prompt
    assert "【角色设定】" in prompt
    assert "【安全边界】" in prompt
    assert "语气平稳" in prompt
    assert "不得声称自己是真人" in prompt


def test_build_system_prompt_requires_direct_identity_answer() -> None:
    prompt = build_system_prompt(sample_character())

    assert "当用户询问你是谁、叫什么或你的身份时" in prompt
    assert "我是云翎" in prompt


def test_build_chat_prompt_returns_system_and_user_messages_with_context() -> None:
    messages = build_chat_prompt(
        character=sample_character(),
        memories=[{"memory_type": "preference", "content": "用户喜欢短句。"}],
        rag_chunks=[{"content": "北境边城设定。", "source": "profile.md"}],
        user_message="  你好  ",
    )

    assert messages == [
        {
            "role": "system",
            "content": messages[0]["content"],
        },
        {"role": "user", "content": "你好"},
    ]
    assert "用户喜欢短句。" in messages[0]["content"]
    assert "北境边城设定。" in messages[0]["content"]
    assert "你好" not in messages[0]["content"]


def test_build_chat_prompt_inserts_recent_history_before_current_user_message() -> None:
    messages = build_chat_prompt(
        character=sample_character(),
        memories=[],
        rag_chunks=[],
        conversation_history=[
            {"role": "user", "content": "上一轮用户问题"},
            {"role": "assistant", "content": "上一轮助手回答"},
        ],
        user_message="当前问题",
    )

    assert messages == [
        {"role": "system", "content": messages[0]["content"]},
        {"role": "user", "content": "上一轮用户问题"},
        {"role": "assistant", "content": "上一轮助手回答"},
        {"role": "user", "content": "当前问题"},
    ]


def test_build_chat_prompt_rejects_blank_user_message() -> None:
    with pytest.raises(ValueError, match="user_message"):
        build_chat_prompt(
            character=sample_character(),
            memories=[],
            rag_chunks=[],
            user_message=" ",
        )


def sample_character() -> dict:
    return {
        "id": "character_001",
        "name": "云翎",
        "profile": "云翎是一位来自北境边城的原创旅者。",
        "personality": "冷静、克制、可靠。",
        "speaking_style": "句子不要太长。语气平稳，不要卖萌。",
        "boundaries": "不得声称自己是真人。不得提供危险建议。",
    }
