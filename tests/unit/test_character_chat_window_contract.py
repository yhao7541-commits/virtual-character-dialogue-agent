from pathlib import Path


CHAT_STORE = Path("web/src/stores/chatStore.ts")
TRACE_STORE = Path("web/src/stores/traceStore.ts")
CHAT_PAGE = Path("web/src/pages/ChatPage.tsx")


def test_frontend_chat_windows_are_keyed_by_character() -> None:
    chat_store = CHAT_STORE.read_text(encoding="utf-8")
    trace_store = TRACE_STORE.read_text(encoding="utf-8")
    chat_page = CHAT_PAGE.read_text(encoding="utf-8")

    assert "activeCharacterId" in chat_store
    assert "messagesByCharacter" in chat_store
    assert "ragChunksByCharacter" in chat_store
    assert "setActiveChatCharacter" in chat_store
    assert "traceByCharacter" in trace_store
    assert "setActiveTraceCharacter" in trace_store
    assert "windowStateByCharacter" in chat_page
    assert "getWindowState(selectedCharacterId)" in chat_page


def test_empty_external_store_snapshots_are_cached_for_react() -> None:
    chat_store = CHAT_STORE.read_text(encoding="utf-8")
    trace_store = TRACE_STORE.read_text(encoding="utf-8")

    assert "const EMPTY_MESSAGES: ChatMessage[] = []" in chat_store
    assert "const EMPTY_RAG_CHUNKS: RagChunk[] = []" in chat_store
    assert "const EMPTY_TRACE: SkillTraceItem[] = []" in trace_store
    assert "?? []" not in chat_store
    assert "?? []" not in trace_store
