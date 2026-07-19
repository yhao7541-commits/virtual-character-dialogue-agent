import asyncio
from dataclasses import FrozenInstanceError
from threading import Event
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

import app.agent.orchestrator as orchestrator_module
from app.agent.orchestrator import AgentOrchestrator, ProductGeneration
from app.core.config import Settings
from app.llm.llm_client import BaseLLMClient


class RecordingLLMClient(BaseLLMClient):
    def __init__(self, reply: Any = "  product reply  ") -> None:
        self.reply = reply
        self.seen_messages: list[list[Any]] = []

    def generate(self, messages):
        self.seen_messages.append(messages)
        return self.reply


class ExplodingGraph:
    async def ainvoke(self, state):
        raise AssertionError("legacy graph must not be called")


class RecordingScheduler:
    def __init__(self) -> None:
        self.calls = []

    def schedule(self, func, *args, **kwargs) -> None:
        self.calls.append((func, args, kwargs))


def _orchestrator(
    llm_client: BaseLLMClient,
    *,
    scheduler: RecordingScheduler | None = None,
    settings: Settings | None = None,
) -> AgentOrchestrator:
    return AgentOrchestrator(
        llm_client=llm_client,
        memory_llm_client=RecordingLLMClient("unused memory reply"),
        memory_embedding_client=object(),
        rag_adapter=object(),
        graph=ExplodingGraph(),
        settings=settings or Settings(rag_provider="existing"),
        background_scheduler=scheduler or RecordingScheduler(),
    )


def test_product_generation_is_frozen_and_validates_its_fields() -> None:
    generation = ProductGeneration(
        text="  hello  ",
        latency_ms=0,
        provider="  openai  ",
        model="  ",
    )

    assert generation.text == "hello"
    assert generation.provider == "openai"
    assert generation.model is None

    with pytest.raises(FrozenInstanceError):
        generation.text = "changed"


@pytest.mark.parametrize("text", ["", " ", None, 1])
def test_product_generation_rejects_invalid_text(text) -> None:
    with pytest.raises(ValueError, match="text"):
        ProductGeneration(text=text, latency_ms=0, provider=None, model=None)


@pytest.mark.parametrize("latency_ms", [-1, 1.5, "1", True])
def test_product_generation_rejects_invalid_latency(latency_ms) -> None:
    with pytest.raises(ValueError, match="latency"):
        ProductGeneration(text="reply", latency_ms=latency_ms, provider=None, model=None)


def test_generate_product_reply_only_calls_injected_llm_with_original_messages(
    monkeypatch,
) -> None:
    def fail(*args, **kwargs):
        raise AssertionError("legacy persistence or summary path must not be called")

    monkeypatch.setattr(orchestrator_module, "upsert_conversation", fail)
    monkeypatch.setattr(orchestrator_module, "insert_message", fail)
    monkeypatch.setattr(orchestrator_module, "update_message_metadata", fail)
    monkeypatch.setattr(orchestrator_module, "update_conversation_summary", fail)
    monkeypatch.setattr(orchestrator_module, "write_from_turn", fail)

    llm_client = RecordingLLMClient()
    scheduler = RecordingScheduler()
    orchestrator = _orchestrator(
        llm_client,
        scheduler=scheduler,
        settings=Settings(
            rag_provider="existing",
            llm_provider="  configured-provider  ",
            llm_model="  configured-model  ",
        ),
    )
    messages = [
        SystemMessage(content="system"),
        HumanMessage(content="hello"),
    ]

    result = asyncio.run(orchestrator.generate_product_reply(messages))

    assert llm_client.seen_messages == [messages]
    assert result.text == "product reply"
    assert isinstance(result.latency_ms, int)
    assert result.latency_ms >= 0
    assert result.provider == "configured-provider"
    assert result.model == "configured-model"
    assert scheduler.calls == []


def test_generate_product_reply_uses_none_for_blank_model() -> None:
    orchestrator = _orchestrator(
        RecordingLLMClient("reply"),
        settings=Settings(
            rag_provider="existing",
            llm_provider=" mock ",
            llm_model=" ",
        ),
    )

    result = asyncio.run(
        orchestrator.generate_product_reply([HumanMessage(content="hello")])
    )

    assert result.provider == "mock"
    assert result.model is None


@pytest.mark.parametrize(
    "messages",
    [
        [],
        (),
        [HumanMessage(content="valid"), "not-a-message"],
    ],
)
def test_generate_product_reply_rejects_invalid_messages(messages) -> None:
    llm_client = RecordingLLMClient()
    orchestrator = _orchestrator(llm_client)

    with pytest.raises(ValueError, match="messages"):
        asyncio.run(orchestrator.generate_product_reply(messages))

    assert llm_client.seen_messages == []


@pytest.mark.parametrize("reply", ["", " ", None, 42])
def test_generate_product_reply_rejects_invalid_provider_reply(reply) -> None:
    orchestrator = _orchestrator(RecordingLLMClient(reply))

    with pytest.raises(ValueError, match="non-empty string"):
        asyncio.run(
            orchestrator.generate_product_reply([HumanMessage(content="hello")])
        )


def test_generate_product_reply_preserves_provider_exception() -> None:
    provider_error = RuntimeError("provider unavailable")

    class FailingLLMClient(BaseLLMClient):
        def generate(self, messages):
            raise provider_error

    orchestrator = _orchestrator(FailingLLMClient())

    with pytest.raises(RuntimeError, match="provider unavailable") as exc_info:
        asyncio.run(
            orchestrator.generate_product_reply([HumanMessage(content="hello")])
        )

    assert exc_info.value is provider_error


def test_generate_product_reply_does_not_block_event_loop() -> None:
    generate_started = Event()
    allow_generate_to_finish = Event()

    class BlockingLLMClient(BaseLLMClient):
        def generate(self, messages):
            generate_started.set()
            if not allow_generate_to_finish.wait(timeout=10):
                raise TimeoutError("test did not release blocking generate")
            return "reply"

    async def exercise() -> None:
        orchestrator = _orchestrator(BlockingLLMClient())
        generation_task = asyncio.create_task(
            orchestrator.generate_product_reply([HumanMessage(content="hello")])
        )
        try:
            worker_started = await asyncio.to_thread(generate_started.wait, 10)
            assert worker_started

            loop_progressed = asyncio.Event()
            asyncio.get_running_loop().call_soon(loop_progressed.set)
            await loop_progressed.wait()
            assert not generation_task.done()

            allow_generate_to_finish.set()
            result = await generation_task
            assert result.text == "reply"
        finally:
            allow_generate_to_finish.set()
            if not generation_task.done():
                generation_task.cancel()
            await asyncio.gather(generation_task, return_exceptions=True)

    asyncio.run(exercise())
