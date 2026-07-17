from pathlib import Path


CHAT_PAGE = Path("web/src/pages/ChatPage.tsx")
CHAT_WINDOW = Path("web/src/components/ChatWindow.tsx")
MESSAGE_BUBBLE = Path("web/src/components/MessageBubble.tsx")
VOICE_API = Path("web/src/api/voiceApi.ts")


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

    assert "synthesizeVoiceReply" in source
    assert 'form.append("text", payload.text)' in source
    assert 'form.append("voice_id", payload.voice_id)' in source
    assert 'fetch("/api/voice-tts"' in source
