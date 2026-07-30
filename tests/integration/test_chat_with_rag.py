from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage

from app.agent.orchestrator import AgentOrchestrator
from app.api.schemas import ChatResponse, RetrievedChunk
from app.core.config import Settings
from app.llm.llm_client import BaseLLMClient, ToolCall, ToolCallResult
from app.main import create_app
from app.rag.rag_adapter import RAGAdapter


class RecordingLLMClient(BaseLLMClient):
    def __init__(self) -> None:
        self.calls: list[list[BaseMessage]] = []

    def generate_with_tools(self, messages, tools) -> ToolCallResult:
        return ToolCallResult(
            content="",
            tool_calls=[
                ToolCall(
                    id="call_rag_1",
                    name="rag_search",
                    arguments={"query": "查一下角色资料", "top_k": 5},
                )
            ],
        )

    def generate(self, messages: list[BaseMessage]) -> str:
        self.calls.append(list(messages))
        return "基于资料的回复"


class FakeRAGAdapter(RAGAdapter):
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def _retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        self.calls.append({"query": query, "top_k": top_k, "collection": collection})
        return [
            RetrievedChunk(content="角色资料片段", source="profile.md", score=0.88),
        ]


class ManualBackgroundScheduler:
    def __init__(self) -> None:
        self.tasks = []

    def schedule(self, func, *args, **kwargs) -> None:
        self.tasks.append((func, args, kwargs))


def test_chat_endpoint_returns_rag_chunks_and_trace_without_schema_change() -> None:
    llm_client = RecordingLLMClient()
    rag_adapter = FakeRAGAdapter()
    orchestrator = AgentOrchestrator(
        llm_client=llm_client,
        rag_adapter=rag_adapter,
        settings=Settings(rag_collection="character_lore"),
        background_scheduler=ManualBackgroundScheduler(),
    )
    client = TestClient(create_app(orchestrator=orchestrator))

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "message": "查一下角色资料",
        },
    )

    assert response.status_code == 200
    payload = ChatResponse.model_validate(response.json())
    assert payload.reply == "基于资料的回复"
    assert payload.rag_used is True
    assert payload.rag_chunks[0].content == "角色资料片段"
    assert [item.skill for item in payload.trace] == [
        "memory.search",
        "rag.route",
        "rag.search",
        "llm.generate",
        "llm.generate",
        "safety.check",
    ]
    assert rag_adapter.calls == [
        {"query": "查一下角色资料", "top_k": 5, "collection": "character_lore"}
    ]
    assert any("角色资料片段" in str(message.content) for message in llm_client.calls[0])
