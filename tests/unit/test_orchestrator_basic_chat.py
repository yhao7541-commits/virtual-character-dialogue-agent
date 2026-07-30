import asyncio
import json
from typing import Any, get_type_hints

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.graph import build_agent_graph
from app.agent.nodes import call_llm_node, finalize_node, initialize_state_node
from app.agent.orchestrator import AgentOrchestrator
from app.agent.conversation_store import insert_message, upsert_conversation
from app.agent.conversation_summary import conversation_summary_path
from app.api.schemas import ChatResponse
from app.core.config import Settings
from app.llm.llm_client import BaseLLMClient
from app.llm.llm_client import ToolCall, ToolCallResult
from app.memory.file_store import memory_root
from app.memory.memory_manager import rebuild_index


class CountingLLMClient(BaseLLMClient):
    def __init__(self, reply: str = "counted reply") -> None:
        self.calls = 0
        self.seen_messages = []
        self.reply = reply

    def generate(self, messages):
        self.calls += 1
        self.seen_messages.append(messages)
        return self.reply


class QueueLLMClient(BaseLLMClient):
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0
        self.seen_messages = []

    def generate(self, messages):
        self.calls += 1
        self.seen_messages.append(messages)
        if not self.replies:
            return "[]"
        return self.replies.pop(0)


class FailingLLMClient(BaseLLMClient):
    def generate(self, messages):
        raise RuntimeError("mock llm failed")


class MemoryToolCallingLLMClient(BaseLLMClient):
    def __init__(self) -> None:
        self.tool_calls = 0
        self.generate_calls = 0
        self.seen_messages = []

    def generate_with_tools(self, messages, tools):
        self.tool_calls += 1
        self.seen_messages.append(messages)
        assert [tool.name for tool in tools] == ["memory_search"]
        return ToolCallResult(
            content="",
            tool_calls=[
                ToolCall(
                    id="call_memory_1",
                    name="memory_search",
                    arguments={"query": "用户喜欢玩的游戏", "top_k": 3},
                )
            ],
        )

    def generate(self, messages):
        self.generate_calls += 1
        self.seen_messages.append(messages)
        return "你之前说过喜欢玩三国杀。"


class ManualBackgroundScheduler:
    def __init__(self) -> None:
        self.tasks: list[tuple[Any, tuple[Any, ...], dict[str, Any]]] = []

    def schedule(self, func, *args, **kwargs) -> None:
        self.tasks.append((func, args, kwargs))

    def run_all(self) -> None:
        while self.tasks:
            func, args, kwargs = self.tasks.pop(0)
            func(*args, **kwargs)


class RecordingGraph:
    def __init__(self) -> None:
        self.calls = []

    async def ainvoke(self, state: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(state)
        return {
            **state,
            "reply": "reply from injected graph",
            "rag_used": False,
            "rag_chunks": [],
            "memory_updates": {},
            "trace": [],
        }


class MissingReplyGraph:
    async def ainvoke(self, state: dict[str, Any]) -> dict[str, Any]:
        return {
            "rag_used": False,
            "rag_chunks": [],
            "memory_updates": {},
            "trace": [],
        }


def test_initialize_state_node_builds_langchain_messages_and_defaults() -> None:
    state = initialize_state_node(
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_001",
            "message": "你好",
        }
    )

    assert state["messages"] == [HumanMessage(content="你好")]
    assert state["rag_used"] is False
    assert state["rag_chunks"] == []
    assert state["memory_updates"] == {}
    assert state["trace"] == []


def test_initialize_state_node_rebuilds_messages_when_existing_messages_is_empty() -> None:
    state = initialize_state_node({"message": "空列表也要补消息", "messages": []})

    assert state["messages"] == [HumanMessage(content="空列表也要补消息")]


def test_call_llm_node_invokes_llm_once_and_records_trace() -> None:
    llm_client = CountingLLMClient(reply="节点回复")
    state = {
        "message": "你好",
        "messages": [HumanMessage(content="你好")],
        "llm_client": llm_client,
        "trace": [],
    }

    result = call_llm_node(state)

    assert llm_client.calls == 1
    assert llm_client.seen_messages == [[HumanMessage(content="你好")]]
    assert result["reply"] == "节点回复"
    assert result["trace"][0]["skill"] == "llm.generate"
    assert result["trace"][0]["status"] == "ok"


def test_call_llm_node_appends_ai_reply_to_messages() -> None:
    llm_client = CountingLLMClient(reply="助手回复")
    human_message = HumanMessage(content="用户消息")

    result = call_llm_node(
        {
            "message": "用户消息",
            "messages": [human_message],
            "llm_client": llm_client,
            "trace": [],
        }
    )

    assert llm_client.seen_messages == [[human_message]]
    assert result["messages"] == [human_message, AIMessage(content="助手回复")]


def test_call_llm_node_records_error_trace_when_llm_raises() -> None:
    state = {
        "message": "会失败",
        "messages": [HumanMessage(content="会失败")],
        "llm_client": FailingLLMClient(),
        "trace": [],
    }

    with pytest.raises(RuntimeError, match="mock llm failed") as exc_info:
        call_llm_node(state)

    trace = state["trace"]

    assert str(exc_info.value) == "mock llm failed"
    assert trace[0]["skill"] == "llm.generate"
    assert trace[0]["status"] == "error"
    assert trace[0]["error"] == "mock llm failed"


def test_finalize_node_keeps_public_response_fields_available() -> None:
    result = finalize_node({"reply": "最终回复"})

    assert result["reply"] == "最终回复"
    assert result["rag_used"] is False
    assert result["rag_chunks"] == []
    assert result["memory_updates"] == {}
    assert result["trace"] == []


def test_finalize_node_does_not_return_internal_llm_client() -> None:
    result = finalize_node(
        {
            "reply": "最终回复",
            "llm_client": CountingLLMClient(),
            "messages": [HumanMessage(content="内部消息")],
        }
    )

    assert "llm_client" not in result
    assert "messages" not in result


def test_build_agent_graph_runs_minimal_llm_flow() -> None:
    llm_client = CountingLLMClient(reply="图回复")
    graph = build_agent_graph()

    result = asyncio.run(
        graph.ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "跑一下图",
                "llm_client": llm_client,
            }
        )
    )

    assert llm_client.calls == 1
    assert result["reply"] == "图回复"
    assert result["rag_used"] is False
    assert result["rag_chunks"] == []
    assert result["memory_updates"] == {}
    assert result["trace"][0]["skill"] == "llm.generate"


def test_build_agent_graph_returns_public_output_state_only() -> None:
    result = asyncio.run(
        build_agent_graph().ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "不要泄露内部状态",
                "llm_client": CountingLLMClient(reply="公开回复"),
            }
        )
    )

    assert "llm_client" not in result
    assert "messages" not in result
    assert result == {
        "reply": "公开回复",
        "rag_used": False,
        "rag_chunks": [],
        "memory_updates": {},
        "trace": [
            {
                "skill": "llm.generate",
                "status": "ok",
                "latency_ms": result["trace"][0]["latency_ms"],
                "summary": {"message_count": 1},
            }
        ],
    }


def test_agent_orchestrator_chat_returns_chat_response_shape_and_runs_memory_extraction(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    llm_client = CountingLLMClient(reply="编排器回复")
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(rag_provider="existing"),
        background_scheduler=scheduler,
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_001",
            message="你好",
        )
    )

    assert llm_client.calls == 1
    assert ChatResponse.model_validate(result).reply == "编排器回复"
    assert result["rag_used"] is False
    assert result["rag_chunks"] == []
    assert result["memory_updates"] == {}
    assert [item["skill"] for item in result["trace"]] == [
        "memory.search",
        "llm.generate",
        "safety.check",
    ]
    assert len(scheduler.tasks) == 1


def test_agent_orchestrator_includes_character_prompt_before_llm_call() -> None:
    llm_client = CountingLLMClient(reply="我是云翎。")
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(rag_provider="existing"),
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_identity_prompt",
            message="你是谁",
        )
    )

    messages = llm_client.seen_messages[0]
    assert result["reply"] == "我是云翎。"
    assert isinstance(messages[0], SystemMessage)
    assert "【角色设定】" in messages[0].content
    assert "名称：云翎" in messages[0].content
    assert messages[-1] == HumanMessage(content="你是谁")


def test_agent_orchestrator_lets_llm_call_memory_search_tool(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_memory_topic(memory_root("local_user", "character_001") / "topics" / "games.md")
    rebuild_index("local_user", "character_001")
    llm_client = MemoryToolCallingLLMClient()
    memory_llm = CountingLLMClient(reply="[]")
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        memory_llm_client=memory_llm,
        settings=Settings(rag_provider="existing"),
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_memory_tool",
            message="我平时玩什么？",
        )
    )

    assert llm_client.tool_calls == 1
    assert llm_client.generate_calls == 1
    assert result["reply"] == "你之前说过喜欢玩三国杀。"
    assert any(
        isinstance(message, ToolMessage) and "三国杀" in str(message.content)
        for message in llm_client.seen_messages[-1]
    )
    memory_trace = next(
        item for item in reversed(result["trace"]) if item["skill"] == "memory.search"
    )
    assert memory_trace["status"] == "ok"
    assert memory_trace["summary"]["query"] == "用户喜欢玩的游戏"
    assert memory_trace["summary"]["topic_count"] == 1


def test_agent_orchestrator_writes_explicit_long_term_memory(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    llm_client = CountingLLMClient(reply="已记录。")
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(rag_provider="existing"),
        background_scheduler=scheduler,
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_memory_write",
            message="请记住：我希望技术讨论直接、严谨。",
        )
    )

    assert result["memory_updates"] == {}
    assert not memory_root("local_user", "character_001").exists()

    scheduler.run_all()

    topic_paths = sorted((memory_root("local_user", "character_001") / "topics").glob("*.md"))
    assert topic_paths
    topic_path = topic_paths[0]
    assert "用户希望技术讨论直接、严谨" in topic_path.read_text(encoding="utf-8")


def test_agent_orchestrator_records_background_memory_metadata(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    llm_client = CountingLLMClient(reply="已记录。")
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(rag_provider="existing"),
        background_scheduler=scheduler,
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_memory_write_metadata",
            message="请记住：我希望技术讨论直接、严谨。",
        )
    )

    assert result["memory_updates"] == {}
    scheduler.run_all()

    conversation_path = tmp_path / "data" / "conversations" / "conversation_memory_write_metadata.json"
    payload = json.loads(conversation_path.read_text(encoding="utf-8"))
    metadata = payload["messages"][-1]["metadata"]
    saved = metadata["memory_updates"]["saved"]
    topic_path = memory_root("local_user", "character_001") / saved[0]["topic_path"]
    assert saved[0]["status"] == "created"
    assert topic_path.is_file()
    assert "用户希望技术讨论直接、严谨" in topic_path.read_text(encoding="utf-8")
    assert any(item["skill"] == "memory.extract" for item in metadata["trace"])


def test_agent_orchestrator_skips_long_term_memory_when_disabled(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    llm_client = CountingLLMClient(reply="收到。")
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(rag_provider="existing", memory_enabled=False),
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_memory_disabled",
            message="请记住：我喜欢西瓜",
        )
    )

    assert llm_client.calls == 1
    assert result["memory_updates"] == {}
    assert "memory.extract" not in [item["skill"] for item in result["trace"]]
    assert not memory_root("local_user", "character_001").exists()


def test_agent_orchestrator_uses_memory_llm_for_long_term_memory_extraction(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    chat_llm = CountingLLMClient(reply="我记下了。")
    memory_llm = CountingLLMClient(
        reply=(
            '[{"memory_type":"preference","content":"用户喜欢吃西瓜",'
            '"importance":4,"confidence":0.9,"topic_hint":"用户偏好"}]'
        )
    )
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=chat_llm,
        memory_llm_client=memory_llm,
        settings=Settings(rag_provider="existing"),
        background_scheduler=scheduler,
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_memory_llm_write",
            message="以后你可以记住我的偏好。",
        )
    )

    assert result["memory_updates"] == {}
    assert chat_llm.calls == 1
    assert memory_llm.calls == 0

    scheduler.run_all()

    conversation_path = tmp_path / "data" / "conversations" / "conversation_memory_llm_write.json"
    metadata = json.loads(conversation_path.read_text(encoding="utf-8"))["messages"][-1][
        "metadata"
    ]
    saved = metadata["memory_updates"]["saved"]
    topic_path = memory_root("local_user", "character_001") / saved[0]["topic_path"]
    assert memory_llm.calls == 1
    assert saved[0]["status"] == "created"
    assert "用户喜欢吃西瓜" in topic_path.read_text(encoding="utf-8")
    memory_trace = next(item for item in metadata["trace"] if item["skill"] == "memory.extract")
    assert memory_trace["status"] == "ok"
    assert memory_trace["summary"]["model"] == "CountingLLMClient"
    assert memory_trace["summary"]["candidate_count"] == 1
    assert memory_trace["summary"]["saved_count"] == 1


def test_agent_orchestrator_auto_summarizes_messages_beyond_recent_window(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_summary_auto", "local_user", "character_001")
    for turn in range(1, 9):
        insert_message("conversation_summary_auto", "user", f"用户消息 {turn}")
        insert_message("conversation_summary_auto", "assistant", f"助手回复 {turn}")

    chat_llm = CountingLLMClient(reply="当前回复")
    memory_llm = QueueLLMClient(
        [
            "[]",
            json.dumps(
                {
                    "user_profile": [],
                    "stable_preferences": [],
                    "current_goals": ["实现 LLM 滚动摘要"],
                    "open_questions": [],
                    "important_events": ["第一轮被自动摘要"],
                    "conversation_summary": "早期对话已压缩进摘要。",
                },
                ensure_ascii=False,
            ),
        ]
    )
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=chat_llm,
        memory_llm_client=memory_llm,
        settings=Settings(rag_provider="existing"),
        background_scheduler=scheduler,
    )

    asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_summary_auto",
            message="当前问题",
        )
    )

    assert not conversation_summary_path("conversation_summary_auto").exists()

    scheduler.run_all()

    payload = json.loads(
        conversation_summary_path("conversation_summary_auto").read_text(encoding="utf-8")
    )
    assert payload["summarized_message_count"] == 2
    assert payload["summary"]["conversation_summary"] == "早期对话已压缩进摘要。"
    conversation_path = tmp_path / "data" / "conversations" / "conversation_summary_auto.json"
    metadata = json.loads(conversation_path.read_text(encoding="utf-8"))["messages"][-1][
        "metadata"
    ]
    summary_trace = next(item for item in metadata["trace"] if item["skill"] == "context.summary")
    assert summary_trace["status"] == "ok"
    assert summary_trace["summary"]["summarized_message_count"] == 2


def test_agent_orchestrator_rejects_blank_message_before_calling_graph() -> None:
    graph = RecordingGraph()
    orchestrator = AgentOrchestrator(llm_client=CountingLLMClient(), graph=graph)

    with pytest.raises(ValueError, match="message"):
        asyncio.run(
            orchestrator.chat(
                user_id="local_user",
                character_id="character_001",
                conversation_id="conversation_001",
                message=" ",
            )
        )

    assert graph.calls == []


def test_agent_orchestrator_uses_graph_ainvoke() -> None:
    graph = RecordingGraph()
    llm_client = CountingLLMClient()
    orchestrator = AgentOrchestrator(llm_client=llm_client, graph=graph)

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_001",
            message="走注入图",
        )
    )

    assert len(graph.calls) == 1
    assert graph.calls[0]["message"] == "走注入图"
    assert "llm_client" not in graph.calls[0]
    assert llm_client.calls == 0
    assert result["reply"] == "reply from injected graph"


def test_agent_orchestrator_uses_narrow_graph_protocol_annotation() -> None:
    graph_hint = get_type_hints(AgentOrchestrator.__init__)["graph"]

    assert graph_hint is not Any
    assert "AgentGraph" in str(graph_hint)


def test_agent_orchestrator_reports_missing_reply_from_graph() -> None:
    orchestrator = AgentOrchestrator(llm_client=CountingLLMClient(), graph=MissingReplyGraph())

    with pytest.raises(ValueError, match="reply"):
        asyncio.run(
            orchestrator.chat(
                user_id="local_user",
                character_id="character_001",
                conversation_id="conversation_001",
                message="你好",
            )
        )


def _write_memory_topic(path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "---",
                "name: 游戏偏好",
                "description: 用户喜欢玩三国杀",
                "type: preference",
                "keywords:",
                "  - 三国外",
                "  - 三国杀",
                "priority: 4",
                "---",
                "# 游戏偏好",
                "",
                "- 用户喜欢玩三国杀",
            ]
        ),
        encoding="utf-8",
    )
