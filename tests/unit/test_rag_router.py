import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.router import classify_intent, classify_route, should_use_rag


class RecordingLLMClient:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls = []

    def generate(self, messages):
        self.calls.append(messages)
        return self.reply


@pytest.mark.parametrize(
    "message",
    [
        "你来自哪里",
        "背景设定是什么",
        "查一下角色资料",
        "这个世界观发生了什么",
    ],
)
def test_should_use_rag_for_lore_and_source_questions(message: str) -> None:
    assert should_use_rag(message) is True
    assert classify_intent(message) == "rag"


@pytest.mark.parametrize("message", ["今天好累", "继续", "哈哈", "嗯"])
def test_should_not_use_rag_for_low_value_chat_turns(message: str) -> None:
    assert should_use_rag(message) is False
    assert classify_intent(message) == "chat"


def test_should_not_use_rag_for_blank_message() -> None:
    assert should_use_rag("   ") is False
    assert classify_intent("   ") == "chat"


def test_explicit_chat_instruction_overrides_rag_keywords() -> None:
    llm_client = RecordingLLMClient('{"intent": "rag", "confidence": 1.0}')

    decision = classify_route("不用查资料，直接聊", llm_client=llm_client)

    assert decision.intent == "chat"
    assert decision.source == "explicit_chat"
    assert classify_intent("不用查资料，直接聊") == "chat"
    assert should_use_rag("不用查资料，直接聊") is False
    assert llm_client.calls == []


def test_ambiguous_message_uses_llm_router_with_recent_context() -> None:
    llm_client = RecordingLLMClient(
        '{"intent": "rag", "confidence": 0.82, "reason": "追问角色动机", '
        '"rewritten_query": "角色动机与背景设定"}'
    )

    decision = classify_route(
        "他为什么这么做？",
        messages=[
            HumanMessage(content="讲一下云翎的背景"),
            AIMessage(content="云翎来自北境边城。"),
        ],
        llm_client=llm_client,
    )

    assert decision.intent == "rag"
    assert decision.source == "llm"
    assert decision.confidence == 0.82
    assert decision.rewritten_query == "角色动机与背景设定"
    assert "云翎来自北境边城" in llm_client.calls[0][-1].content


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        '{"intent": "rag", "confidence": 0.2, "reason": "too low"}',
        '{"intent": "tool", "confidence": 0.9}',
    ],
)
def test_ambiguous_message_falls_back_to_chat_for_invalid_llm_router_output(
    reply: str,
) -> None:
    decision = classify_route("这个合理吗？", llm_client=RecordingLLMClient(reply))

    assert decision.intent == "chat"
    assert decision.source == "fallback"
