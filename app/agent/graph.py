"""LangGraph construction for the minimal chat flow."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from typing import TypeAlias

from langgraph.graph import END, StateGraph

from app.agent.nodes import (
    append_rag_context_node,
    call_llm_node,
    create_rag_search_node,
    create_route_rag_node,
    finalize_node,
    initialize_state_node,
    route_after_rag_decision,
)
from app.agent.state import AgentOutputState, AgentState

AgentNode = Callable[[AgentState], AgentState]
GraphEdge: TypeAlias = tuple[str, str]
ConditionalRouter: TypeAlias = Callable[[AgentState], Hashable | Sequence[Hashable]]
ConditionalEdge: TypeAlias = tuple[
    ConditionalRouter,
    Mapping[Hashable, str] | list[str] | None,
]

DEFAULT_NODES: dict[str, AgentNode] = {
    "initialize": initialize_state_node,
    "route_rag": create_route_rag_node(),
    "rag_search": create_rag_search_node(None, "knowledge_hub"),
    "append_rag_context": append_rag_context_node,
    "call_llm": call_llm_node,
    "finalize": finalize_node,
}
DEFAULT_EDGES: tuple[GraphEdge, ...] = (
    ("initialize", "route_rag"),
    ("rag_search", "append_rag_context"),
    ("append_rag_context", "call_llm"),
    ("call_llm", "finalize"),
)
DEFAULT_CONDITIONAL_EDGES: dict[str, ConditionalEdge] = {
    "route_rag": (
        route_after_rag_decision,
        {"rag_search": "rag_search", "call_llm": "call_llm"},
    )
}
DEFAULT_FINISH_POINTS: tuple[str, ...] = ("finalize",)


def build_agent_graph(
    nodes: Mapping[str, AgentNode] | None = None,
    *,
    edges: Sequence[GraphEdge] | None = None,
    conditional_edges: Mapping[str, ConditionalEdge] | None = None,
    entry_point: str = "initialize",
    finish_points: Sequence[str] = DEFAULT_FINISH_POINTS,
):
    selected_nodes = _merge_nodes(nodes)
    selected_edges = list(DEFAULT_EDGES if edges is None else edges)
    use_default_conditional_edges = edges is None and conditional_edges is None
    selected_conditional_edges = dict(
        DEFAULT_CONDITIONAL_EDGES if use_default_conditional_edges else conditional_edges or {}
    )
    selected_finish_points = tuple(finish_points)

    _validate_graph_definition(
        nodes=selected_nodes,
        edges=selected_edges,
        conditional_edges=selected_conditional_edges,
        entry_point=entry_point,
        finish_points=selected_finish_points,
    )

    graph = StateGraph(AgentState, output_schema=AgentOutputState)
    for node_name, node in selected_nodes.items():
        graph.add_node(node_name, node)

    graph.set_entry_point(entry_point)

    for start_node, end_node in selected_edges:
        graph.add_edge(start_node, end_node)

    for source_node, conditional_edge in selected_conditional_edges.items():
        router, path_map = conditional_edge
        graph.add_conditional_edges(source_node, router, path_map)

    for finish_point in selected_finish_points:
        graph.add_edge(finish_point, END)

    return graph.compile()


def _merge_nodes(nodes: Mapping[str, AgentNode] | None) -> dict[str, AgentNode]:
    selected_nodes = dict(DEFAULT_NODES)
    if nodes:
        selected_nodes.update(nodes)
    return selected_nodes


def _validate_graph_definition(
    *,
    nodes: Mapping[str, AgentNode],
    edges: Sequence[GraphEdge],
    conditional_edges: Mapping[str, ConditionalEdge],
    entry_point: str,
    finish_points: Sequence[str],
) -> None:
    for node_name, node in nodes.items():
        _validate_node_name(node_name)
        if not callable(node):
            raise ValueError(f"Graph node '{node_name}' must be callable")

    known_nodes = set(nodes)
    _validate_known_node(entry_point, known_nodes, "entry point")

    for finish_point in finish_points:
        _validate_known_node(finish_point, known_nodes, "finish point")

    for start_node, end_node in edges:
        _validate_known_node(start_node, known_nodes, "edge source")
        _validate_known_node(end_node, known_nodes, "edge destination")

    for source_node, conditional_edge in conditional_edges.items():
        _validate_known_node(source_node, known_nodes, "conditional edge source")
        router, path_map = conditional_edge
        if not callable(router):
            raise ValueError(f"Conditional edge router for '{source_node}' must be callable")

        for destination in _conditional_destinations(path_map):
            _validate_known_node(destination, known_nodes, "conditional edge destination")


def _validate_node_name(node_name: str) -> None:
    if not isinstance(node_name, str) or not node_name.strip():
        raise ValueError("Graph node names must be non-empty strings")
    if node_name == END:
        raise ValueError("Graph node names cannot use the LangGraph END sentinel")


def _validate_known_node(node_name: str, known_nodes: set[str], description: str) -> None:
    _validate_node_name(node_name)
    if node_name not in known_nodes:
        raise ValueError(f"Unknown {description}: {node_name}")


def _conditional_destinations(path_map: Mapping[Hashable, str] | list[str] | None) -> list[str]:
    if path_map is None:
        return []
    if isinstance(path_map, Mapping):
        return list(path_map.values())
    if isinstance(path_map, list):
        return path_map
    raise ValueError("Conditional edge path_map must be a mapping, list, or None")
