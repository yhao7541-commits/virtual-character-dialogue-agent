import json

import pytest

from app.api.schemas import RetrievedChunk
from app.core.config import Settings
from app.rag.mcp_adapter import (
    MCPRAGAdapter,
    MCPStdioClient,
    build_mcp_server_config,
    create_rag_adapter,
    normalize_mcp_call_tool_result,
)


class RecordingMCPClient:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def call_tool(self, name, arguments):
        self.calls.append({"name": name, "arguments": arguments})
        return self.result


class FailingMCPClient:
    def call_tool(self, name, arguments):
        raise RuntimeError("stdio process exited")


class FakeStdin:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, text: str) -> None:
        self.lines.append(text)

    def flush(self) -> None:
        pass


class FakeStdout:
    def __init__(self, responses: list[dict]) -> None:
        self.lines = [json.dumps(response) + "\n" for response in responses]

    def readline(self) -> str:
        return self.lines.pop(0) if self.lines else ""


class FakeProcess:
    def __init__(self, responses: list[dict]) -> None:
        self.stdin = FakeStdin()
        self.stdout = FakeStdout(responses)

    def poll(self):
        return None


def test_mcp_rag_adapter_calls_query_knowledge_hub_with_explicit_collection() -> None:
    client = RecordingMCPClient(
        {
            "content": [
                {
                    "type": "text",
                    "text": """
### Results

References:
```json
[
  {
    "content": "Azure OpenAI 配置片段",
    "source": "docs/azure.md",
    "score": 0.91,
    "metadata": {"page": 2, "debug_id": "hidden"}
  }
]
```
""",
                }
            ]
        }
    )
    adapter = MCPRAGAdapter(client)

    chunks = adapter.retrieve("Azure OpenAI 配置", top_k=3)

    assert client.calls == [
        {
            "name": "query_knowledge_hub",
            "arguments": {
                "query": "Azure OpenAI 配置",
                "top_k": 3,
                "collection": "knowledge_hub",
            },
        }
    ]
    assert chunks == [
        RetrievedChunk(
            content="Azure OpenAI 配置片段",
            source="docs/azure.md",
            score=0.91,
            metadata={"page": 2},
        )
    ]


def test_mcp_rag_adapter_passes_custom_collection_without_extra_tools() -> None:
    client = RecordingMCPClient({"content": [{"type": "text", "text": "无引用结果"}]})
    adapter = MCPRAGAdapter(client)

    adapter.retrieve("角色设定", top_k=1, collection="characters")

    assert client.calls == [
        {
            "name": "query_knowledge_hub",
            "arguments": {"query": "角色设定", "top_k": 1, "collection": "characters"},
        }
    ]


def test_normalize_mcp_call_tool_result_extracts_references_json_from_markdown() -> None:
    chunks = normalize_mcp_call_tool_result(
        {
            "content": [
                {
                    "type": "text",
                    "text": """
检索结果如下。

References:
```json
[
  {
    "text": "第一段资料",
    "source_file": "docs/one.md",
    "relevance_score": 0.8,
    "chunk_id": "chunk_001"
  },
  {
    "page_content": "第二段资料",
    "document": "docs/two.md",
    "similarity": 0.7,
    "metadata": {"section": "背景", "local_path": "D:/private/two.md"}
  }
]
```
""",
                }
            ]
        }
    )

    assert chunks == [
        RetrievedChunk(
            content="第一段资料",
            source="docs/one.md",
            score=0.8,
            metadata={"chunk_id": "chunk_001"},
        ),
        RetrievedChunk(
            content="第二段资料",
            source="docs/two.md",
            score=0.7,
            metadata={"section": "背景"},
        ),
    ]


def test_normalize_mcp_call_tool_result_raises_diagnostic_error_for_mcp_error() -> None:
    with pytest.raises(RuntimeError, match="MCP RAG tool returned error.*bad query"):
        normalize_mcp_call_tool_result(
            {"isError": True, "content": [{"type": "text", "text": "bad query"}]}
        )


def test_mcp_rag_adapter_wraps_client_exceptions_with_context() -> None:
    adapter = MCPRAGAdapter(FailingMCPClient())

    with pytest.raises(RuntimeError, match="MCP RAG query failed.*stdio process exited"):
        adapter.retrieve("查询")


def test_build_mcp_server_config_uses_settings_for_stdio_server() -> None:
    settings = Settings(
        rag_provider="mcp",
        rag_mcp_command="python",
        rag_mcp_args="-m src.mcp_server.server",
        rag_mcp_cwd="D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
    )

    assert build_mcp_server_config(settings) == {
        "command": "python",
        "args": ["-m", "src.mcp_server.server"],
        "cwd": "D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
        "env": {"PYTHONIOENCODING": "utf-8"},
    }


def test_build_mcp_server_config_requires_cwd() -> None:
    settings = Settings(rag_provider="mcp", rag_mcp_cwd="")

    with pytest.raises(ValueError, match="rag_mcp_cwd"):
        build_mcp_server_config(settings)


def test_mcp_stdio_client_initializes_and_calls_tool() -> None:
    process = FakeProcess(
        [
            {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18"}},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "result": {"content": [{"type": "text", "text": "命中文档"}]},
            },
        ]
    )
    client = MCPStdioClient(
        {
            "command": "python",
            "args": ["-m", "src.mcp_server.server"],
            "cwd": "D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
            "env": {"PYTHONIOENCODING": "utf-8"},
        },
        process_factory=lambda config: process,
    )

    result = client.call_tool("query_knowledge_hub", {"query": "角色资料", "top_k": 3})

    assert result == {"content": [{"type": "text", "text": "命中文档"}]}
    written = [json.loads(line) for line in process.stdin.lines]
    assert written[0]["method"] == "initialize"
    assert written[1] == {
        "jsonrpc": "2.0",
        "method": "notifications/initialized",
    }
    assert written[2] == {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "query_knowledge_hub",
            "arguments": {"query": "角色资料", "top_k": 3},
        },
    }


def test_create_rag_adapter_returns_mcp_adapter_when_configured() -> None:
    fake_client = RecordingMCPClient({"content": [{"type": "text", "text": "ok"}]})

    adapter = create_rag_adapter(
        Settings(
            rag_provider="mcp",
            rag_mcp_cwd="D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
        ),
        client_factory=lambda config: fake_client,
    )

    assert isinstance(adapter, MCPRAGAdapter)
    assert adapter.client is fake_client


def test_create_rag_adapter_returns_none_for_non_mcp_provider() -> None:
    assert create_rag_adapter(Settings(rag_provider="existing")) is None
