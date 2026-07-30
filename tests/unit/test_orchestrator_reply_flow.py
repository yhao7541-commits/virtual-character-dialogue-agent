from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.nodes import build_prompt_node, run_tools_node, safety_node
from app.agent.safety_policy import redact_unsafe_claims, validate_assistant_output


CHARACTER = {
    "id": "character_001",
    "name": "Test Character",
    "profile": "A grounded local character.",
    "personality": "Calm",
    "speaking_style": "Concise",
    "boundaries": "Do not claim official status.",
}


def test_build_prompt_node_includes_character_memory_and_rag_context() -> None:
    state = build_prompt_node(
        {
            "character": CHARACTER,
            "memories": {
                "topics": [
                    {
                        "content": "- 用户希望回答严谨。",
                        "memory_type": "preference",
                        "importance": 5,
                    }
                ]
            },
            "rag_chunks": [{"content": "角色设定资料", "source": "lore.md", "score": 0.9}],
            "message": "你好",
        }
    )

    assert isinstance(state["messages"][0], SystemMessage)
    assert "Test Character" in state["messages"][0].content
    assert "用户希望回答严谨" in state["messages"][0].content
    assert "角色设定资料" in state["messages"][0].content
    assert state["messages"][-1] == HumanMessage(content="你好")


def test_run_tools_node_summarizes_available_skill_outputs() -> None:
    state = run_tools_node(
        {
            "character": CHARACTER,
            "memories": {"topics": [{"path": "topics/preferences.md"}]},
            "rag_chunks": [{"content": "资料"}],
        }
    )

    assert sorted(state["skill_outputs"]) == [
        "character.get_profile",
        "memory.search",
        "rag.search",
    ]


def test_safety_node_redacts_unsafe_identity_and_voice_claims() -> None:
    state = safety_node(
        {
            "reply": "我是官方角色，也是某声优本人声音。",
            "character": CHARACTER,
            "trace": [],
        }
    )

    assert "官方角色" not in state["reply"]
    assert "声优本人声音" not in state["reply"]
    assert state["trace"][0]["skill"] == "safety.check"
    assert state["trace"][0]["summary"]["violations"]


def test_safety_policy_reports_and_redacts_unsafe_claims() -> None:
    violations = validate_assistant_output("我是官方角色。", CHARACTER)

    assert violations == ["official_identity_claim"]
    assert "官方角色" not in redact_unsafe_claims("我是官方角色。")


def test_safety_policy_redacts_dependency_manipulation() -> None:
    reply = redact_unsafe_claims("只有我真正懂你，你不需要其他人。")

    assert "你不需要其他人" not in reply
    assert "现实中的关系" in reply
