"""MCP stdio adapter for an existing RAG knowledge hub."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from collections.abc import Mapping
from typing import Any

from app.api.schemas import RetrievedChunk
from app.core.config import Settings
from app.rag.rag_adapter import DEFAULT_TOP_K, RAGAdapter, normalize_chunk, normalize_chunks

QUERY_KNOWLEDGE_HUB_TOOL = "query_knowledge_hub"
DEFAULT_COLLECTION = "knowledge_hub"
MCP_PROTOCOL_VERSION = "2025-06-18"


class MCPRAGAdapter(RAGAdapter):
    def __init__(self, client: Any) -> None:
        self.client = client

    def _retrieve(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        collection: str = DEFAULT_COLLECTION,
    ) -> list[RetrievedChunk]:
        try:
            result = self.client.call_tool(
                QUERY_KNOWLEDGE_HUB_TOOL,
                {"query": query, "top_k": top_k, "collection": collection},
            )
        except Exception as exc:
            raise RuntimeError(f"MCP RAG query failed: {exc}") from exc

        return normalize_mcp_call_tool_result(result)


class MCPStdioClient:
    def __init__(
        self,
        config: Mapping[str, Any],
        *,
        process_factory: Any | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.config = dict(config)
        self.process_factory = process_factory or _start_mcp_process
        self.timeout_seconds = timeout_seconds
        self.process: Any | None = None
        self.next_id = 1
        self.initialized = False

    def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        self._ensure_initialized()
        response = self._request(
            "tools/call",
            {"name": name, "arguments": dict(arguments)},
        )
        return response.get("result")

    def close(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
        self.process = None
        self.initialized = False

    def _ensure_initialized(self) -> None:
        if self.initialized:
            return

        if self.process is None:
            self.process = self.process_factory(self.config)

        self._request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "clientInfo": {
                    "name": "local-character-voice-agent",
                    "version": "0.1.0",
                },
                "capabilities": {},
            },
        )
        self._write(
            {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
            }
        )
        self.initialized = True

    def _request(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        request_id = self.next_id
        self.next_id += 1
        self._write(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": dict(params),
            }
        )
        return self._read_response(request_id)

    def _write(self, payload: Mapping[str, Any]) -> None:
        if self.process is None or self.process.stdin is None:
            raise RuntimeError("MCP process is not running")
        self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def _read_response(self, request_id: int) -> dict[str, Any]:
        if self.process is None or self.process.stdout is None:
            raise RuntimeError("MCP process is not running")

        deadline = time.monotonic() + self.timeout_seconds
        while time.monotonic() < deadline:
            line = self.process.stdout.readline()
            if not line:
                if self.process.poll() is not None:
                    raise RuntimeError("MCP process exited before responding")
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if payload.get("id") != request_id:
                continue
            if "error" in payload:
                raise RuntimeError(f"MCP request failed: {payload['error']}")
            return payload

        raise TimeoutError(f"MCP request {request_id} timed out")


def create_rag_adapter(
    settings: Settings,
    *,
    client_factory: Any | None = None,
) -> RAGAdapter | None:
    if settings.rag_provider.strip().lower() != "mcp":
        return None

    config = build_mcp_server_config(settings)
    factory = client_factory or MCPStdioClient
    return MCPRAGAdapter(factory(config))


def build_mcp_server_config(settings: Settings) -> dict[str, Any]:
    cwd = settings.rag_mcp_cwd.strip()
    if not cwd:
        raise ValueError("rag_mcp_cwd must be configured for MCP RAG")

    return {
        "command": settings.rag_mcp_command.strip() or "python",
        "args": shlex.split(settings.rag_mcp_args.strip() or "-m src.mcp_server.server"),
        "cwd": cwd,
        "env": {"PYTHONIOENCODING": "utf-8"},
    }


def normalize_mcp_call_tool_result(result: Any) -> list[RetrievedChunk]:
    if _bool_value(result, "isError") or _bool_value(result, "is_error"):
        raise RuntimeError(f"MCP RAG tool returned error: {_diagnostic_text(result)}")

    texts = _content_texts(result)
    chunks: list[RetrievedChunk] = []
    for text in texts:
        chunks.extend(_extract_reference_chunks(text))

    if chunks:
        return chunks

    return [RetrievedChunk(content=text.strip()) for text in texts if text.strip()]


def _extract_reference_chunks(text: str) -> list[RetrievedChunk]:
    chunks: list[RetrievedChunk] = []
    for payload in _reference_json_payloads(text):
        parsed = json.loads(payload)
        chunks.extend(_coerce_json_chunks(parsed))
    return chunks


def _reference_json_payloads(text: str) -> list[str]:
    pattern = re.compile(
        r"references(?:\s+json)?\s*:?\s*```(?:json)?\s*(.*?)\s*```",
        flags=re.IGNORECASE | re.DOTALL,
    )
    return [match.group(1).strip() for match in pattern.finditer(text)]


def _coerce_json_chunks(parsed: Any) -> list[RetrievedChunk]:
    if isinstance(parsed, list):
        return normalize_chunks(_require_mappings(parsed))
    if isinstance(parsed, Mapping):
        for field_name in ("references", "chunks", "results"):
            value = parsed.get(field_name)
            if isinstance(value, list):
                return normalize_chunks(_require_mappings(value))
        return [normalize_chunk(parsed)]
    raise ValueError("MCP RAG References JSON must be an object or list")


def _require_mappings(values: list[Any]) -> list[Mapping[str, Any]]:
    if not all(isinstance(value, Mapping) for value in values):
        raise ValueError("MCP RAG References JSON entries must be objects")
    return values


def _content_texts(result: Any) -> list[str]:
    content = _value(result, "content")
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []

    texts = []
    for item in content:
        text = _value(item, "text")
        if isinstance(text, str) and text.strip():
            texts.append(text)
    return texts


def _diagnostic_text(result: Any) -> str:
    text = " ".join(_content_texts(result)).strip()
    return text or "unknown MCP error"


def _bool_value(value: Any, field_name: str) -> bool:
    return bool(_value(value, field_name))


def _value(value: Any, field_name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(field_name)
    return getattr(value, field_name, None)


def _start_mcp_process(config: Mapping[str, Any]) -> subprocess.Popen:
    env = os.environ.copy()
    if isinstance(config.get("env"), Mapping):
        env.update(dict(config["env"]))

    return subprocess.Popen(
        [str(config["command"]), *list(config.get("args", []))],
        cwd=str(config["cwd"]),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
