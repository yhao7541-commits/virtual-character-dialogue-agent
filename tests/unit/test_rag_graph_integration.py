import asyncio

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent import nodes as agent_nodes
from app.agent import orchestrator as orchestrator_module
from app.agent.graph import build_agent_graph
from app.agent.nodes import create_call_llm_node
from app.agent.orchestrator import AgentOrchestrator
from app.api.schemas import RetrievedChunk
from app.core.config import Settings
from app.llm.llm_client import BaseLLMClient, ToolCall, ToolCallResult
from app.rag.rag_adapter import RAGAdapter


class RecordingLLMClient(BaseLLMClient):
    def __init__(self, reply: str = "rag aware reply") -> None:
        self.reply = reply
        self.calls: list[list[BaseMessage]] = []

    def generate(self, messages: list[BaseMessage]) -> str:
        self.calls.append(list(messages))
        return self.reply


class RagToolCallingLLMClient(BaseLLMClient):
    def __init__(self, reply: str = "根据资料回复") -> None:
        self.reply = reply
        self.tool_names: list[list[str]] = []
        self.calls: list[list[BaseMessage]] = []

    def generate_with_tools(self, messages: list[BaseMessage], tools):
        self.tool_names.append([tool.name for tool in tools])
        return ToolCallResult(
            content="",
            tool_calls=[
                ToolCall(
                    id="call_rag_1",
                    name="rag_search",
                    arguments={"query": "云翎角色资料", "top_k": 5},
                )
            ],
        )

    def generate(self, messages: list[BaseMessage]) -> str:
        self.calls.append(list(messages))
        return self.reply


class ManualBackgroundScheduler:
    def __init__(self) -> None:
        self.tasks = []

    def schedule(self, func, *args, **kwargs) -> None:
        self.tasks.append((func, args, kwargs))


class FakeRAGAdapter(RAGAdapter):
    def __init__(
        self,
        chunks: list[RetrievedChunk] | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.chunks = chunks or []
        self.exc = exc
        self.calls: list[dict[str, object]] = []

    def _retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        self.calls.append({"query": query, "top_k": top_k, "collection": collection})
        if self.exc is not None:
            raise self.exc
        return self.chunks


def test_route_rag_node_sets_decision_for_conditional_edge() -> None:
    llm_client = RecordingLLMClient()
    create_route_rag_node = _required_node("create_route_rag_node")
    route_after_rag_decision = _required_node("route_after_rag_decision")
    state = create_route_rag_node(llm_client)(
        {
            "message": "查一下角色资料",
            "messages": [HumanMessage(content="查一下角色资料")],
            "trace": [],
        }
    )

    assert route_after_rag_decision(state) == "rag_search"
    assert state["rag_query"] == "查一下角色资料"
    assert state["trace"][0]["skill"] == "rag.route"
    assert state["trace"][0]["summary"]["intent"] == "rag"
    assert llm_client.calls == []


def test_default_graph_routes_rag_messages_through_search_and_context() -> None:
    llm_client = RecordingLLMClient(reply="根据资料回复")
    create_route_rag_node = _required_node("create_route_rag_node")
    create_rag_search_node = _required_node("create_rag_search_node")
    append_rag_context_node = _required_node("append_rag_context_node")
    rag_adapter = FakeRAGAdapter(
        [
            RetrievedChunk(
                content="云翎来自北境边城。",
                source="lore.md",
                score=0.91,
            )
        ]
    )
    graph = build_agent_graph(
        nodes={
            "route_rag": create_route_rag_node(llm_client),
            "rag_search": create_rag_search_node(rag_adapter, "lore"),
            "append_rag_context": append_rag_context_node,
            "call_llm": create_call_llm_node(llm_client),
        }
    )

    result = asyncio.run(
        graph.ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "查一下角色资料",
            }
        )
    )

    assert rag_adapter.calls == [
        {"query": "查一下角色资料", "top_k": 5, "collection": "lore"}
    ]
    assert result["reply"] == "根据资料回复"
    assert result["rag_used"] is True
    assert result["rag_chunks"][0]["content"] == "云翎来自北境边城。"
    assert isinstance(llm_client.calls[-1][0], SystemMessage)
    assert "【RAG 上下文】" in llm_client.calls[-1][0].content
    assert "云翎来自北境边城" in llm_client.calls[-1][0].content
    assert [item["skill"] for item in result["trace"]] == [
        "rag.route",
        "rag.search",
        "llm.generate",
    ]


def test_orchestrator_skips_rag_safely_without_adapter() -> None:
    llm_client = RecordingLLMClient(reply="不用检索也能回复")
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        rag_adapter=None,
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_001",
            message="查一下角色资料",
        )
    )

    assert result["reply"] == "不用检索也能回复"
    assert result["rag_used"] is False
    assert result["rag_chunks"] == []
    assert isinstance(llm_client.calls[0][0], SystemMessage)
    assert "【角色设定】" in llm_client.calls[0][0].content
    assert llm_client.calls[0][-1] == HumanMessage(content="查一下角色资料")
    assert _trace_status(result["trace"], "rag.search") == "skipped"


def test_orchestrator_lets_llm_call_rag_search_tool() -> None:
    llm_client = RagToolCallingLLMClient(reply="根据资料回复")
    rag_adapter = FakeRAGAdapter(
        [
            RetrievedChunk(
                content="云翎来自北境边城。",
                source="lore.md",
                score=0.91,
            )
        ]
    )
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        rag_adapter=rag_adapter,
        settings=Settings(rag_provider="existing"),
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_rag_tool",
            message="查一下角色资料",
        )
    )

    assert llm_client.tool_names == [["memory_search", "rag_search"]]
    assert rag_adapter.calls == [
        {"query": "查一下角色资料", "top_k": 5, "collection": "knowledge_hub"},
        {"query": "云翎角色资料", "top_k": 5, "collection": "knowledge_hub"}
    ]
    assert result["reply"] == "根据资料回复"
    assert result["rag_used"] is True
    assert result["rag_chunks"][0]["content"] == "云翎来自北境边城。"
    assert any(
        isinstance(message, ToolMessage) and "云翎来自北境边城" in str(message.content)
        for message in llm_client.calls[-1]
    )
    assert "rag.route" in [item["skill"] for item in result["trace"]]
    assert _trace_status(result["trace"], "rag.search") == "ok"


def test_orchestrator_auto_wires_mcp_rag_adapter(monkeypatch) -> None:
    llm_client = RecordingLLMClient(reply="接入完成")
    rag_adapter = FakeRAGAdapter()
    calls = []

    def fake_create_rag_adapter(settings: Settings) -> RAGAdapter | None:
        calls.append(settings)
        return rag_adapter

    monkeypatch.setattr(
        orchestrator_module,
        "create_rag_adapter",
        fake_create_rag_adapter,
    )

    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        settings=Settings(
            rag_provider="mcp",
            rag_mcp_cwd="D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
        ),
    )

    assert orchestrator.rag_adapter is rag_adapter
    assert calls[0].rag_provider == "mcp"


def test_orchestrator_continues_when_rag_adapter_fails() -> None:
    llm_client = RagToolCallingLLMClient(reply="检索失败时继续回复")
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        rag_adapter=FakeRAGAdapter(exc=RuntimeError("rag backend down")),
        background_scheduler=ManualBackgroundScheduler(),
    )

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_001",
            message="查一下角色资料",
        )
    )

    assert result["reply"] == "检索失败时继续回复"
    assert result["rag_used"] is False
    assert result["rag_chunks"] == []
    assert _trace_status(result["trace"], "rag.search") == "error"
    assert "rag backend down" in _trace_error(result["trace"], "rag.search")


def _trace_status(trace: list[dict], skill: str) -> str:
    return next(item["status"] for item in trace if item["skill"] == skill)


def _trace_error(trace: list[dict], skill: str) -> str:
    return next(item["error"] for item in trace if item["skill"] == skill)


def _required_node(name: str):
    node = getattr(agent_nodes, name, None)
    assert node is not None, f"app.agent.nodes.{name} is missing"
    return node
