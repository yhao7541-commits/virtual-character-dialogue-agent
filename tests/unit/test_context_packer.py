from app.context.context_packer import (
    ContextBudget,
    pack_chat_context,
    pack_chat_context_with_report,
)
from app.agent.nodes import build_prompt_node


def test_pack_chat_context_keeps_current_message_and_recent_history_first() -> None:
    messages = pack_chat_context(
        character=_sample_character(),
        memories=[],
        rag_chunks=[],
        conversation_history=[
            {"role": "user", "content": "很早的问题"},
            {"role": "assistant", "content": "很早的回答"},
            {"role": "user", "content": "最近的问题"},
            {"role": "assistant", "content": "最近的回答"},
        ],
        user_message="当前问题",
        budget=ContextBudget(history_tokens=20, memory_tokens=200, rag_tokens=200),
    )

    contents = [message["content"] for message in messages]
    assert messages[-1] == {"role": "user", "content": "当前问题"}
    assert "最近的问题" in contents
    assert "最近的回答" in contents
    assert "很早的问题" not in contents
    assert "很早的回答" not in contents


def test_pack_chat_context_budgets_memory_by_importance_and_rag_by_score() -> None:
    messages = pack_chat_context(
        character=_sample_character(),
        memories=[
            {
                "memory_type": "preference",
                "content": "低优先级记忆" * 20,
                "importance": 1,
            },
            {
                "memory_type": "preference",
                "content": "用户喜欢高优先级事实",
                "importance": 5,
            },
        ],
        rag_chunks=[
            {"content": "低分资料" * 20, "source": "low.md", "score": 0.1},
            {"content": "高分资料事实", "source": "high.md", "score": 0.9},
        ],
        conversation_history=[],
        user_message="当前问题",
        budget=ContextBudget(history_tokens=200, memory_tokens=80, rag_tokens=80),
    )

    system_content = messages[0]["content"]
    assert "用户喜欢高优先级事实" in system_content
    assert "低优先级记忆" not in system_content
    assert "高分资料事实" in system_content
    assert "低分资料" not in system_content


def test_build_prompt_node_uses_context_budget_from_state() -> None:
    result = build_prompt_node(
        {
            "character": _sample_character(),
            "memories": {
                "topics": [
                    {
                        "type": "preference",
                        "content": "低优先级记忆" * 20,
                        "priority": 1,
                    },
                    {
                        "type": "preference",
                        "content": "用户喜欢高优先级事实",
                        "priority": 5,
                    },
                ]
            },
            "rag_chunks": [
                {"content": "低分资料" * 20, "source": "low.md", "score": 0.1},
                {"content": "高分资料事实", "source": "high.md", "score": 0.9},
            ],
            "conversation_history": [
                {"role": "user", "content": "很早的问题"},
                {"role": "assistant", "content": "很早的回答"},
                {"role": "user", "content": "最近的问题"},
                {"role": "assistant", "content": "最近的回答"},
            ],
            "message": "当前问题",
            "context_budget": ContextBudget(history_tokens=24, memory_tokens=80, rag_tokens=80),
        }
    )

    contents = [message.content for message in result["messages"]]
    assert "最近的问题" in contents
    assert "很早的问题" not in contents
    assert "用户喜欢高优先级事实" in contents[0]
    assert "低优先级记忆" not in contents[0]
    assert "高分资料事实" in contents[0]
    assert "低分资料" not in contents[0]


def test_pack_chat_context_includes_summary_and_reports_token_budget() -> None:
    packed = pack_chat_context_with_report(
        character=_sample_character(),
        memories=[],
        rag_chunks=[],
        conversation_history=[],
        conversation_summary={
            "conversation_summary": "用户正在实现上下文压缩。",
            "current_goals": ["完成滚动摘要"],
        },
        user_message="当前问题",
        budget=ContextBudget(
            summary_tokens=80,
            history_tokens=80,
            memory_tokens=80,
            rag_tokens=80,
        ),
    )

    system_content = packed.messages[0]["content"]
    assert "【对话摘要】" in system_content
    assert "用户正在实现上下文压缩" in system_content
    assert packed.report["budget_tokens"]["summary"] == 80
    assert packed.report["used_tokens"]["summary"] > 0
    assert packed.report["included"]["summary"] is True


def test_pack_chat_context_truncates_oversized_summary_instead_of_dropping_it() -> None:
    marker = "UNIQUE_SUMMARY_TOKEN"
    packed = pack_chat_context_with_report(
        character=_sample_character(),
        memories=[],
        rag_chunks=[],
        conversation_history=[],
        conversation_summary={
            "conversation_summary": f"{marker} " * 200,
            "current_goals": ["this should be dropped after the long first line"],
        },
        user_message="当前问题",
        budget=ContextBudget(
            summary_tokens=40,
            history_tokens=80,
            memory_tokens=80,
            rag_tokens=80,
        ),
    )

    system_content = packed.messages[0]["content"]
    assert marker in system_content
    assert packed.report["included"]["summary"] is True
    assert 0 < packed.report["used_tokens"]["summary"] <= 40


def _sample_character() -> dict:
    return {
        "id": "character_001",
        "name": "云翎",
        "profile": "云翎是一位来自北境边城的原创旅者。",
        "personality": "冷静、克制、可靠。",
        "speaking_style": "句子不要太长。语气平稳，不要卖萌。",
        "boundaries": "不得声称自己是真人。不得提供危险建议。",
    }
