import asyncio

import pytest

from app.agent.graph import build_agent_graph
from app.agent.state import AgentState
from app.llm.llm_client import BaseLLMClient


class EchoLLMClient(BaseLLMClient):
    def generate(self, messages):
        return f"reply:{messages[-1].content}"


def prepare_context_node(state: AgentState) -> AgentState:
    trace = list(state.get("trace", []))
    trace.append(
        {
            "skill": "prepare.context",
            "status": "ok",
            "latency_ms": 0,
            "summary": {},
        }
    )
    return {**state, "trace": trace}


def rag_search_node(state: AgentState) -> AgentState:
    return {
        **state,
        "rag_used": True,
        "rag_chunks": [{"content": "mock rag chunk", "source": "unit-test"}],
    }


def route_rag_or_direct(state: AgentState) -> str:
    if "资料" in state["message"]:
        return "rag"
    return "direct"


def test_build_agent_graph_accepts_custom_nodes_and_edges() -> None:
    graph = build_agent_graph(
        nodes={"prepare_context": prepare_context_node},
        edges=[
            ("initialize", "prepare_context"),
            ("prepare_context", "call_llm"),
            ("call_llm", "finalize"),
        ],
    )

    result = asyncio.run(
        graph.ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "插入一个准备节点",
                "llm_client": EchoLLMClient(),
            }
        )
    )

    assert result["reply"] == "reply:插入一个准备节点"
    assert [item["skill"] for item in result["trace"]] == ["prepare.context", "llm.generate"]


def test_build_agent_graph_supports_conditional_edges() -> None:
    graph = build_agent_graph(
        nodes={"rag_search": rag_search_node},
        edges=[
            ("rag_search", "call_llm"),
            ("call_llm", "finalize"),
        ],
        conditional_edges={
            "initialize": (route_rag_or_direct, {"rag": "rag_search", "direct": "call_llm"})
        },
    )

    rag_result = asyncio.run(
        graph.ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "查一下资料",
                "llm_client": EchoLLMClient(),
            }
        )
    )
    direct_result = asyncio.run(
        graph.ainvoke(
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "你好",
                "llm_client": EchoLLMClient(),
            }
        )
    )

    assert rag_result["rag_used"] is True
    assert rag_result["rag_chunks"] == [{"content": "mock rag chunk", "source": "unit-test"}]
    assert direct_result["rag_used"] is False
    assert direct_result["rag_chunks"] == []


def test_build_agent_graph_rejects_invalid_node_names() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        build_agent_graph(nodes={"": prepare_context_node})


def test_build_agent_graph_rejects_unknown_edge_targets() -> None:
    with pytest.raises(ValueError, match="missing_node"):
        build_agent_graph(edges=[("initialize", "missing_node")])


def test_build_agent_graph_rejects_unknown_conditional_sources_and_destinations() -> None:
    with pytest.raises(ValueError, match="missing_source"):
        build_agent_graph(
            conditional_edges={
                "missing_source": (route_rag_or_direct, {"direct": "call_llm"})
            }
        )

    with pytest.raises(ValueError, match="missing_destination"):
        build_agent_graph(
            conditional_edges={
                "initialize": (route_rag_or_direct, {"direct": "missing_destination"})
            }
        )
