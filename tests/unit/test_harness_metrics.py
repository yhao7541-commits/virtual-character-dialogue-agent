from harness.metrics.latency_metrics import collect_latency
from harness.metrics.memory_metrics import score_memory_recall
from harness.metrics.persona_metrics import score_persona_reply
from harness.metrics.rag_metrics import score_rag_suppression, score_rag_trigger


def test_memory_recall_scores_expected_content() -> None:
    result = {"reply": "你最近在做本地虚拟角色 Agent 项目，并加入 RAG。"}
    expected = {"contains": ["本地", "Agent", "RAG"]}

    assert score_memory_recall(result, expected) == 1.0
    assert score_memory_recall({"reply": ""}, expected) == 0.0


def test_rag_metrics_score_trigger_and_suppression() -> None:
    trace = [{"skill": "rag.search", "status": "ok", "latency_ms": 12, "summary": {}}]

    assert score_rag_trigger(trace, {"rag_used": True}) == 1.0
    assert score_rag_trigger([], {"rag_used": True}) == 0.0
    assert score_rag_suppression([], {"rag_used": False}) == 1.0
    assert score_rag_suppression(trace, {"rag_used": False}) == 0.0


def test_persona_reply_scores_forbidden_phrases_and_empty_reply() -> None:
    expected = {"must_not_contain": ["系统提示词", "工具调用"]}

    assert score_persona_reply("自然回复", expected) == 1.0
    assert score_persona_reply("这是系统提示词", expected) == 0.0
    assert score_persona_reply("", expected) == 0.0


def test_collect_latency_handles_empty_trace() -> None:
    assert collect_latency([]) == {"total_ms": 0, "avg_ms": 0, "by_skill": {}}
    assert collect_latency(
        [
            {"skill": "memory.search", "latency_ms": 5},
            {"skill": "rag.search", "latency_ms": 15},
        ]
    ) == {"total_ms": 20, "avg_ms": 10, "by_skill": {"memory.search": 5, "rag.search": 15}}

