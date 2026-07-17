import asyncio

from app.agent.orchestrator import AgentOrchestrator, _handle_skill_error
from app.llm.llm_client import BaseLLMClient, ToolCall, ToolCallResult
from app.rag.rag_adapter import RAGAdapter


class StaticLLMClient(BaseLLMClient):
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

    def generate(self, messages):
        return "可用回复"


class FailingRAGAdapter(RAGAdapter):
    def _retrieve(self, query: str, top_k: int = 5, collection: str = "knowledge_hub"):
        raise RuntimeError("rag unavailable")


class ManualBackgroundScheduler:
    def schedule(self, func, *args, **kwargs) -> None:
        pass


def test_rag_skill_failure_isolated_from_chat_response(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    orchestrator = AgentOrchestrator(
        llm_client=StaticLLMClient(),
        rag_adapter=FailingRAGAdapter(),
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

    assert result["reply"] == "可用回复"
    assert result["rag_used"] is False
    assert _trace(result["trace"], "rag.search")["status"] == "error"


def test_handle_skill_error_returns_public_trace() -> None:
    trace = _handle_skill_error("memory.search", RuntimeError("backend secret"))

    assert trace["skill"] == "memory.search"
    assert trace["status"] == "error"
    assert trace["error"] == "RuntimeError: backend secret"


def _trace(trace_items, skill_name):
    return next(item for item in trace_items if item["skill"] == skill_name)
