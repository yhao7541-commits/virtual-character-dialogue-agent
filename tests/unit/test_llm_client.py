import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import Settings
from app.llm.llm_client import (
    MockLLMClient,
    OpenAICompatibleLLMClient,
    ToolDefinition,
    create_llm_client,
    create_memory_llm_client,
    to_langchain_messages,
)


class FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self.payload


class RecordingHTTPClient:
    def __init__(self, response: FakeHTTPResponse) -> None:
        self.response = response
        self.calls: list[dict] = []

    def post(self, url: str, *, headers: dict, json: dict, timeout: float) -> FakeHTTPResponse:
        self.calls.append(
            {
                "url": url,
                "headers": headers,
                "json": json,
                "timeout": timeout,
            }
        )
        return self.response


def test_to_langchain_messages_maps_public_chat_roles() -> None:
    messages = to_langchain_messages(
        [
            {"role": "system", "content": "你是一个本地角色 Agent。"},
            {"role": "user", "content": "你好"},
            {"role": "assistant", "content": "我在。"},
        ]
    )

    assert messages == [
        SystemMessage(content="你是一个本地角色 Agent。"),
        HumanMessage(content="你好"),
        AIMessage(content="我在。"),
    ]


def test_to_langchain_messages_rejects_unknown_role() -> None:
    with pytest.raises(ValueError, match="tool"):
        to_langchain_messages([{"role": "tool", "content": "internal trace"}])


def test_to_langchain_messages_requires_non_blank_content() -> None:
    with pytest.raises(ValueError, match="content"):
        to_langchain_messages([{"role": "user", "content": " "}])


def test_mock_llm_client_returns_stable_text_from_last_human_message() -> None:
    client = MockLLMClient()
    messages = [
        SystemMessage(content="角色设定"),
        HumanMessage(content="今天先跑通最小闭环"),
    ]

    first_reply = client.generate(messages)
    second_reply = client.generate(messages)

    assert first_reply == second_reply
    assert first_reply == "Mock reply: 今天先跑通最小闭环"


def test_mock_llm_client_falls_back_when_no_human_message_exists() -> None:
    client = MockLLMClient()

    assert client.generate([SystemMessage(content="角色设定")]) == "Mock reply ready."


def test_create_llm_client_returns_mock_client_for_mock_provider() -> None:
    client = create_llm_client(Settings(llm_provider="mock"))

    assert isinstance(client, MockLLMClient)
    assert client.generate([HumanMessage(content="ping")]) == "Mock reply: ping"


def test_openai_compatible_llm_client_posts_chat_completion() -> None:
    http_client = RecordingHTTPClient(
        FakeHTTPResponse({"choices": [{"message": {"content": "真实回复"}}]})
    )
    client = OpenAICompatibleLLMClient(
        Settings(
            llm_api_key="secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="deepseek-v3.2",
            llm_enable_thinking=False,
        ),
        http_client=http_client,
    )

    reply = client.generate(
        [
            SystemMessage(content="你是角色"),
            HumanMessage(content="你好"),
            AIMessage(content="我在"),
        ]
    )

    assert reply == "真实回复"
    assert http_client.calls == [
        {
            "url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            "headers": {
                "Authorization": "Bearer secret",
                "Content-Type": "application/json",
            },
            "json": {
                "model": "deepseek-v3.2",
                "messages": [
                    {"role": "system", "content": "你是角色"},
                    {"role": "user", "content": "你好"},
                    {"role": "assistant", "content": "我在"},
                ],
                "enable_thinking": False,
            },
            "timeout": 60.0,
        }
    ]


def test_openai_compatible_llm_client_parses_tool_calls() -> None:
    http_client = RecordingHTTPClient(
        FakeHTTPResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_memory_1",
                                    "type": "function",
                                    "function": {
                                        "name": "memory_search",
                                        "arguments": '{"query":"用户喜欢玩的游戏","top_k":3}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
        )
    )
    client = OpenAICompatibleLLMClient(
        Settings(
            llm_api_key="secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="deepseek-v3.2",
        ),
        http_client=http_client,
    )

    result = client.generate_with_tools(
        [HumanMessage(content="我平时玩什么？")],
        [
            ToolDefinition(
                name="memory_search",
                description="检索用户长期记忆。",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            )
        ],
    )

    assert result.tool_calls[0].id == "call_memory_1"
    assert result.tool_calls[0].name == "memory_search"
    assert result.tool_calls[0].arguments == {"query": "用户喜欢玩的游戏", "top_k": 3}
    assert http_client.calls[0]["json"]["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "memory_search",
                "description": "检索用户长期记忆。",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        }
    ]
    assert http_client.calls[0]["json"]["tool_choice"] == "auto"


def test_create_llm_client_returns_openai_compatible_client() -> None:
    client = create_llm_client(
        Settings(
            llm_provider="dashscope",
            llm_api_key="secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="deepseek-v3.2",
        )
    )

    assert isinstance(client, OpenAICompatibleLLMClient)


def test_create_memory_llm_client_uses_dedicated_reasoning_model() -> None:
    fallback = MockLLMClient()
    client = create_memory_llm_client(
        Settings(
            llm_provider="dashscope",
            llm_api_key="secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="chat-model",
            llm_enable_thinking=False,
            memory_llm_model="strong-memory-model",
            memory_llm_enable_thinking=True,
        ),
        fallback_client=fallback,
    )

    assert isinstance(client, OpenAICompatibleLLMClient)
    assert client.model == "strong-memory-model"
    assert client.enable_thinking is True


def test_create_memory_llm_client_reuses_fallback_without_dedicated_model() -> None:
    fallback = MockLLMClient()

    assert create_memory_llm_client(Settings(llm_provider="mock"), fallback) is fallback


def test_create_llm_client_fails_fast_for_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unknown"):
        create_llm_client(Settings(llm_provider="unknown"))
