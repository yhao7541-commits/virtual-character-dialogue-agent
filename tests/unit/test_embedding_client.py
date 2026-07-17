from app.core.config import Settings
from app.llm.embedding_client import (
    LocalTokenEmbeddingClient,
    OpenAICompatibleEmbeddingClient,
    create_embedding_client,
)


class FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self.payload


class RecordingHTTPClient:
    def __init__(self, response: FakeHTTPResponse) -> None:
        self.response = response
        self.calls: list[dict] = []

    def post(self, url: str, *, headers: dict, json: dict, timeout: float) -> FakeHTTPResponse:
        self.calls.append(
            {
                "url": url,
                "headers": headers,
                "json": json,
                "timeout": timeout,
            }
        )
        return self.response


def test_openai_compatible_embedding_client_posts_embeddings_request() -> None:
    http_client = RecordingHTTPClient(
        FakeHTTPResponse(
            {
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0]},
                    {"index": 1, "embedding": [0.0, 1.0]},
                ]
            }
        )
    )
    client = OpenAICompatibleEmbeddingClient(
        Settings(
            llm_api_key="chat-secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="chat-model",
            embedding_provider="openai-compatible",
            embedding_api_key="embedding-secret",
            embedding_base_url="https://embedding.example/v1",
            embedding_model="text-embedding-v3",
        ),
        http_client=http_client,
    )

    embeddings = client.embed_texts(["用户喜欢玩三国杀", "用户喜欢吃西瓜"])

    assert embeddings == [[1.0, 0.0], [0.0, 1.0]]
    assert http_client.calls == [
        {
            "url": "https://embedding.example/v1/embeddings",
            "headers": {
                "Authorization": "Bearer embedding-secret",
                "Content-Type": "application/json",
            },
            "json": {
                "model": "text-embedding-v3",
                "input": ["用户喜欢玩三国杀", "用户喜欢吃西瓜"],
            },
            "timeout": 60.0,
        }
    ]


def test_create_embedding_client_reuses_llm_credentials_when_embedding_values_missing() -> None:
    client = create_embedding_client(
        Settings(
            llm_api_key="chat-secret",
            llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            llm_model="chat-model",
            embedding_provider="openai-compatible",
            embedding_model="text-embedding-v3",
        )
    )

    assert isinstance(client, OpenAICompatibleEmbeddingClient)
    assert client.api_key == "chat-secret"
    assert client.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert client.model == "text-embedding-v3"


def test_create_embedding_client_defaults_to_local_token_fallback() -> None:
    client = create_embedding_client(Settings())

    assert isinstance(client, LocalTokenEmbeddingClient)
    assert len(client.embed_texts(["用户喜欢玩三国杀"])[0]) > 0
