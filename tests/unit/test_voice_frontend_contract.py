from pathlib import Path


CHAT_PAGE = Path("web/src/pages/ChatPage.tsx")
CHAT_WINDOW = Path("web/src/components/ChatWindow.tsx")
MESSAGE_BUBBLE = Path("web/src/components/MessageBubble.tsx")
VOICE_API = Path("web/src/api/voiceApi.ts")
VOICE_TYPES = Path("web/src/types.ts")


def test_voice_upload_is_session_scoped_and_auto_selects_clone() -> None:
    source = CHAT_PAGE.read_text(encoding="utf-8")

    assert "loadVoices" not in source
    assert "selectedVoiceId: voice.id" in source
    assert "上传音色样本" in source


def test_assistant_messages_have_per_reply_voice_playback() -> None:
    chat_page = CHAT_PAGE.read_text(encoding="utf-8")
    chat_window = CHAT_WINDOW.read_text(encoding="utf-8")
    message_bubble = MESSAGE_BUBBLE.read_text(encoding="utf-8")

    assert "handlePlayAssistantMessage" in chat_page
    assert "selectedVoiceId: requestWindowState.selectedVoiceId" in chat_page
    assert "onPlayAssistantMessage={handlePlayAssistantMessage}" in chat_page
    assert "onPlayAssistantMessage" in chat_window
    assert 'message.role === "assistant"' in message_bubble
    assert "播放语音" in message_bubble
    assert "暂停播放" in message_bubble
    assert "继续播放" in message_bubble
    assert "取消生成" in message_bubble


def test_assistant_voice_playback_has_progress_bar() -> None:
    chat_page = CHAT_PAGE.read_text(encoding="utf-8")
    chat_window = CHAT_WINDOW.read_text(encoding="utf-8")
    message_bubble = MESSAGE_BUBBLE.read_text(encoding="utf-8")

    assert "voicePlayback" in chat_page
    assert "currentTime: audio.currentTime" in chat_page
    assert "duration: audio.duration" in chat_page
    assert "voicePlayback={voicePlayback}" in chat_page
    assert "playbackProgress" in chat_window
    assert "<progress" in message_bubble
    assert "语音播放进度" in message_bubble


def test_voice_tts_api_sends_current_voice_id() -> None:
    source = VOICE_API.read_text(encoding="utf-8")

    assert "startVoiceSynthesis" in source
    assert "getVoiceSynthesis" in source
    assert "cancelVoiceSynthesis" in source
    assert '"/api/v1/voice/tts-jobs"' in source
    assert 'method: "DELETE"' in source


def test_voice_input_and_profiles_use_authenticated_consumer_routes() -> None:
    source = VOICE_API.read_text(encoding="utf-8")
    types = VOICE_TYPES.read_text(encoding="utf-8")

    assert '"/api/v1/voice/chat"' in source
    assert '"/api/v1/voice/profiles"' in source
    assert "/api/voice-chat" not in source
    assert "/api/voices" not in source
    assert 'form.append("user_id"' not in source
    assert "user_id: string;" not in types.split("export type VoiceChatRequest", 1)[1].split(
        "};", 1
    )[0]
    assert "user_id: string;" not in types.split(
        "export type VoiceSampleUploadRequest", 1
    )[1].split("};", 1)[0]


def test_chat_page_can_cancel_generation_and_toggle_existing_audio() -> None:
    source = CHAT_PAGE.read_text(encoding="utf-8")

    assert "cancelVoiceSynthesis" in source
    assert "handleCancelVoiceGeneration" in source
    assert "audio.pause()" in source
    assert "audio.play()" in source
    assert "playing:" in source
