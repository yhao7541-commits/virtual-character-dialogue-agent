import pytest

from app.rag.rag_adapter import RAGAdapter, RetrievedChunk, normalize_chunk, normalize_chunks


class RecordingRAGAdapter(RAGAdapter):
    def __init__(self) -> None:
        self.calls = []

    def _retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        self.calls.append({"query": query, "top_k": top_k, "collection": collection})
        return [RetrievedChunk(content="检索片段")]


def test_normalize_chunk_maps_common_rag_fields_to_retrieved_chunk() -> None:
    chunk = normalize_chunk(
        {
            "text": " Azure OpenAI 配置片段 ",
            "source_file": "docs/azure-guide.pdf",
            "relevance_score": 0.95,
            "metadata": {"page": 5},
            "chunk_id": "chunk_001",
        }
    )

    assert chunk == RetrievedChunk(
        content="Azure OpenAI 配置片段",
        source="docs/azure-guide.pdf",
        score=0.95,
        metadata={"page": 5, "chunk_id": "chunk_001"},
    )


def test_normalize_chunk_filters_metadata_to_public_fields() -> None:
    chunk = normalize_chunk(
        {
            "content": "公开片段",
            "metadata": {
                "title": "公开标题",
                "page": 3,
                "file_path": "D:/Users/Hao/private/source.pdf",
                "debug_id": "debug-secret",
                "database_id": "db-secret",
                "api_key": "sk-secret",
                "embedding": [0.1, 0.2],
            },
            "chunk_id": "chunk_001",
            "doc_id": "internal-doc-id",
        }
    )

    assert chunk.metadata == {"title": "公开标题", "page": 3, "chunk_id": "chunk_001"}


def test_normalize_chunk_accepts_alternate_content_source_and_score_fields() -> None:
    chunk = normalize_chunk(
        {
            "page_content": "备用字段片段",
            "file_path": "docs/alt.md",
            "similarity": 0.81,
        }
    )

    assert chunk.content == "备用字段片段"
    assert chunk.source == "alt.md"
    assert chunk.score == 0.81
    assert chunk.metadata == {}


def test_normalize_chunk_reduces_absolute_file_path_source_to_file_name() -> None:
    chunk = normalize_chunk(
        {
            "content": "公开片段",
            "file_path": "D:\\Users\\Hao\\private\\source.pdf",
        }
    )

    assert chunk.source == "source.pdf"


def test_normalize_chunk_rejects_missing_content() -> None:
    with pytest.raises(ValueError, match="content"):
        normalize_chunk({"source": "docs/empty.md"})


def test_normalize_chunks_returns_empty_list_for_empty_results() -> None:
    assert normalize_chunks([]) == []


def test_base_rag_adapter_requires_retrieve_implementation() -> None:
    with pytest.raises(TypeError):
        RAGAdapter()


@pytest.mark.parametrize("top_k", [0, -1, 10000])
def test_rag_adapter_retrieve_rejects_top_k_outside_public_bounds(top_k: int) -> None:
    adapter = RecordingRAGAdapter()

    with pytest.raises(ValueError, match="top_k"):
        adapter.retrieve("查询", top_k=top_k)

    assert adapter.calls == []


def test_rag_adapter_retrieve_accepts_bounded_top_k() -> None:
    adapter = RecordingRAGAdapter()

    chunks = adapter.retrieve("查询", top_k=20, collection="characters")

    assert chunks == [RetrievedChunk(content="检索片段")]
    assert adapter.calls == [{"query": "查询", "top_k": 20, "collection": "characters"}]
