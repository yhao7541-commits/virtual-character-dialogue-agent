"""LLM client abstraction built around LangChain message types."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import httpx

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.core.config import Settings

DEFAULT_DASHSCOPE_OPENAI_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolCallResult:
    content: str
    tool_calls: list[ToolCall]
    assistant_message: AIMessage | None = None


class BaseLLMClient(ABC):
    @abstractmethod
    def generate(self, messages: list[BaseMessage]) -> str:
        """Return assistant text for a LangChain chat message list."""

    def generate_with_tools(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
    ) -> ToolCallResult:
        del tools
        return ToolCallResult(content=self.generate(messages), tool_calls=[])


class MockLLMClient(BaseLLMClient):
    def generate(self, messages: list[BaseMessage]) -> str:
        for message in reversed(messages):
            if isinstance(message, HumanMessage):
                return f"Mock reply: {message.content}"
        return "Mock reply ready."


class OpenAICompatibleLLMClient(BaseLLMClient):
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: Any | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = _required_api_key(settings)
        self.base_url = (
            settings.llm_base_url.strip().rstrip("/") or DEFAULT_DASHSCOPE_OPENAI_BASE_URL
        )
        self.model = _required_setting(settings.llm_model, "llm_model")
        self.enable_thinking = settings.llm_enable_thinking
        self.http_client = http_client or httpx.Client()
        self.timeout = timeout

    def generate(self, messages: list[BaseMessage]) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_openai_message(message) for message in messages],
        }
        if self.enable_thinking is not None:
            payload["enable_thinking"] = self.enable_thinking

        response = self.http_client.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return _chat_completion_text(response.json())

    def generate_with_tools(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
    ) -> ToolCallResult:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_openai_message(message) for message in messages],
            "tools": [tool.to_openai_tool() for tool in tools],
            "tool_choice": "auto",
        }
        if self.enable_thinking is not None:
            payload["enable_thinking"] = self.enable_thinking

        response = self.http_client.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        message = _chat_completion_message(response.json())
        content = _message_content(message)
        raw_tool_calls = message.get("tool_calls")
        tool_calls = _parse_tool_calls(raw_tool_calls)
        assistant_message = AIMessage(
            content=content,
            additional_kwargs={"tool_calls": raw_tool_calls}
            if isinstance(raw_tool_calls, list)
            else {},
        )
        return ToolCallResult(
            content=content,
            tool_calls=tool_calls,
            assistant_message=assistant_message,
        )


def create_llm_client(settings: Settings) -> BaseLLMClient:
    provider = settings.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMClient()
    if provider in {"dashscope", "openai-compatible"}:
        return OpenAICompatibleLLMClient(settings)

    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")


def create_memory_llm_client(
    settings: Settings,
    fallback_client: BaseLLMClient,
) -> BaseLLMClient:
    memory_model = settings.memory_llm_model.strip()
    memory_thinking = settings.memory_llm_enable_thinking
    if not memory_model and memory_thinking is None:
        return fallback_client

    return create_llm_client(
        replace(
            settings,
            llm_model=memory_model or settings.llm_model,
            llm_enable_thinking=memory_thinking,
        )
    )


def to_langchain_messages(messages: Sequence[dict]) -> list[BaseMessage]:
    langchain_messages: list[BaseMessage] = []

    for item in messages:
        role = _required_string(item, "role").lower()
        content = _required_string(item, "content")

        if role == "system":
            langchain_messages.append(SystemMessage(content=content))
        elif role in {"user", "human"}:
            langchain_messages.append(HumanMessage(content=content))
        elif role in {"assistant", "ai"}:
            langchain_messages.append(AIMessage(content=content))
        else:
            raise ValueError(f"Unsupported message role: {role}")

    return langchain_messages


def _required_string(item: dict, field_name: str) -> str:
    value = item.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Message {field_name} must be a non-empty string")
    return value.strip()


def _required_api_key(settings: Settings) -> str:
    api_key = settings.llm_api_key.strip() or settings.dashscope_api_key.strip()
    return _required_setting(api_key, "llm_api_key")


def _required_setting(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be configured")
    return value.strip()


def _to_openai_message(message: BaseMessage) -> dict[str, str]:
    if isinstance(message, SystemMessage):
        role = "system"
    elif isinstance(message, HumanMessage):
        role = "user"
    elif isinstance(message, AIMessage):
        role = "assistant"
    elif isinstance(message, ToolMessage):
        if not isinstance(message.content, str):
            raise ValueError("OpenAI-compatible client requires string message content")
        return {
            "role": "tool",
            "content": message.content,
            "tool_call_id": message.tool_call_id,
        }
    else:
        raise ValueError(f"Unsupported LangChain message type: {message.__class__.__name__}")

    if not isinstance(message.content, str):
        raise ValueError("OpenAI-compatible client requires string message content")
    payload: dict[str, Any] = {"role": role, "content": message.content}
    if isinstance(message, AIMessage):
        tool_calls = message.additional_kwargs.get("tool_calls")
        if isinstance(tool_calls, list):
            payload["tool_calls"] = tool_calls
    return payload


def _chat_completion_text(payload: MappingLike) -> str:
    message = _chat_completion_message(payload)
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM response does not contain assistant content")
    return content.strip()


def _chat_completion_message(payload: MappingLike) -> dict[str, Any]:
    choices = _dict_value(payload, "choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("LLM response does not contain choices")

    first_choice = choices[0]
    message = _dict_value(first_choice, "message")
    if not isinstance(message, dict):
        raise ValueError("LLM response does not contain assistant message")
    return message


def _message_content(message: dict[str, Any]) -> str:
    content = message.get("content")
    return content.strip() if isinstance(content, str) else ""


def _parse_tool_calls(raw_tool_calls: Any) -> list[ToolCall]:
    if not isinstance(raw_tool_calls, list):
        return []

    tool_calls = []
    for item in raw_tool_calls:
        if not isinstance(item, dict) or item.get("type") != "function":
            continue
        function = item.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        call_id = item.get("id")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(call_id, str) or not call_id.strip():
            continue
        tool_calls.append(
            ToolCall(
                id=call_id,
                name=name.strip(),
                arguments=_parse_tool_arguments(function.get("arguments")),
            )
        )
    return tool_calls


def _parse_tool_arguments(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip():
        return {}
    payload = json.loads(value)
    return payload if isinstance(payload, dict) else {}


MappingLike = dict[str, Any]


def _dict_value(payload: Any, field_name: str) -> Any:
    if isinstance(payload, dict):
        return payload.get(field_name)
    return None
