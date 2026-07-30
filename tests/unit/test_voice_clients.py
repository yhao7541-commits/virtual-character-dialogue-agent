import json
from pathlib import Path

from app.core.config import Settings
from app.voice.asr import DashScopeASRClient, MockASRClient, create_asr_client
from app.voice.tts import DashScopeTTSClient, MockTTSClient, create_tts_client


class FakeHTTPResponse:
    def __init__(self, payload: dict | None = None, content: bytes = b"") -> None:
        self.payload = payload or {}
        self.content = content

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self.payload


class RecordingVoiceHTTPClient:
    def __init__(self, post_response: FakeHTTPResponse, get_response: FakeHTTPResponse | None = None):
        self.post_response = post_response
        self.get_response = get_response or FakeHTTPResponse(content=b"RIFFaudio")
        self.posts: list[dict] = []
        self.gets: list[dict] = []

    def post(self, url: str, *, headers: dict, json: dict, timeout: float) -> FakeHTTPResponse:
        self.posts.append(
            {
                "url": url,
                "headers": headers,
                "json": json,
                "timeout": timeout,
            }
        )
        return self.post_response

    def get(self, url: str, *, timeout: float) -> FakeHTTPResponse:
        self.gets.append({"url": url, "timeout": timeout})
        return self.get_response


def test_disabled_voice_uses_mock_asr_client_without_backend_initialization() -> None:
    client = create_asr_client(Settings(voice_enabled=False))

    assert isinstance(client, MockASRClient)
    assert client.transcribe("samples/hello.wav") == "Mock transcript from hello.wav"


def test_disabled_voice_uses_mock_tts_client_and_writes_local_placeholder(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    client = create_tts_client(Settings(voice_enabled=False))
    audio_path = Path(client.synthesize("hello", voice_id="voice_local"))

    assert isinstance(client, MockTTSClient)
    assert audio_path.exists()
    assert audio_path.parent == tmp_path / "data" / "audio_outputs"
    assert audio_path.name.startswith("voice_local_")
    assert audio_path.suffix == ".wav"
    assert audio_path.read_bytes().startswith(b"RIFF")


def test_dashscope_asr_client_posts_base64_audio(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.voice.asr.mimetypes.guess_type",
        lambda _name: ("audio/x-wav", None),
    )
    audio = tmp_path / "hello.wav"
    audio.write_bytes(b"RIFFsample")
    http_client = RecordingVoiceHTTPClient(
        FakeHTTPResponse({"choices": [{"message": {"content": "你好"}}]})
    )
    client = DashScopeASRClient(
        Settings(voice_enabled=True, dashscope_api_key="secret"),
        http_client=http_client,
    )

    assert client.transcribe(str(audio)) == "你好"

    payload = http_client.posts[0]["json"]
    audio_data = payload["messages"][0]["content"][0]["input_audio"]["data"]
    assert http_client.posts[0]["url"].endswith("/chat/completions")
    assert http_client.posts[0]["headers"]["Authorization"] == "Bearer secret"
    assert payload["model"] == "qwen3-asr-flash"
    assert payload["stream"] is False
    assert payload["asr_options"] == {"enable_itn": False}
    assert audio_data.startswith("data:audio/wav;base64,")


def test_enabled_dashscope_voice_uses_dashscope_asr_client() -> None:
    client = create_asr_client(
        Settings(
            voice_enabled=True,
            asr_provider="dashscope",
            dashscope_api_key="secret",
        )
    )

    assert isinstance(client, DashScopeASRClient)


def test_dashscope_tts_client_downloads_audio_to_output_dir(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    http_client = RecordingVoiceHTTPClient(
        FakeHTTPResponse(
            {
                "output": {
                    "audio": {
                        "url": "https://example.com/result.wav",
                    }
                }
            }
        ),
        FakeHTTPResponse(content=b"RIFFreal-audio"),
    )
    client = DashScopeTTSClient(
        Settings(voice_enabled=True, dashscope_api_key="secret"),
        http_client=http_client,
    )

    audio_path = Path(client.synthesize("你好，欢迎回来"))

    assert audio_path.parent == tmp_path / "data" / "audio_outputs"
    assert audio_path.read_bytes() == b"RIFFreal-audio"
    assert http_client.gets == [{"url": "https://example.com/result.wav", "timeout": 60.0}]
    assert http_client.posts[0]["json"] == {
        "model": "qwen3-tts-flash",
        "input": {
            "text": "你好，欢迎回来",
            "voice": "Cherry",
            "language_type": "Chinese",
        },
    }


def test_dashscope_tts_uses_cloned_voice_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    metadata_dir = tmp_path / "data" / "voices" / "local_user" / "voice_local"
    metadata_dir.mkdir(parents=True)
    (metadata_dir / "metadata.json").write_text(
        json.dumps(
            {
                "id": "voice_local",
                "provider_voice_id": "qwen-tts-vc-local-voice",
                "target_model": "qwen3-tts-vc-2026-01-22",
            }
        ),
        encoding="utf-8",
    )
    http_client = RecordingVoiceHTTPClient(
        FakeHTTPResponse({"output": {"audio": {"url": "https://example.com/clone.wav"}}}),
        FakeHTTPResponse(content=b"RIFFclone"),
    )
    client = DashScopeTTSClient(
        Settings(voice_enabled=True, dashscope_api_key="secret"),
        http_client=http_client,
    )

    client.synthesize("使用克隆音色", voice_id="voice_local")

    assert http_client.posts[0]["json"]["model"] == "qwen3-tts-vc-2026-01-22"
    assert http_client.posts[0]["json"]["input"]["voice"] == "qwen-tts-vc-local-voice"


def test_enabled_dashscope_voice_uses_dashscope_tts_client() -> None:
    client = create_tts_client(
        Settings(
            voice_enabled=True,
            tts_provider="dashscope",
            dashscope_api_key="secret",
        )
    )

    assert isinstance(client, DashScopeTTSClient)
