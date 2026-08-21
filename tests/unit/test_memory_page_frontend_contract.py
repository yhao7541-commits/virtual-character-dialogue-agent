from pathlib import Path


APP = Path("web/src/App.tsx")
CHAT_PAGE = Path("web/src/pages/ChatPage.tsx")
MEMORY_PAGE = Path("web/src/pages/MemoryPage.tsx")


def test_memory_management_is_a_separate_authenticated_page() -> None:
    app = APP.read_text(encoding="utf-8")
    memory_page = MEMORY_PAGE.read_text(encoding="utf-8")

    assert 'view === "memory"' in app
    assert ">记忆<" in app.replace("\n", "").replace(" ", "")
    assert "MemoryPage" in app
    assert "listCharacters" in memory_page
    assert "CharacterSelector" not in memory_page
    assert "云翎的记忆" in memory_page
    assert "MemoryPanel" in memory_page


def test_chat_page_no_longer_renders_memory_sidebar() -> None:
    chat_page = CHAT_PAGE.read_text(encoding="utf-8")

    assert 'from "../components/MemoryPanel"' not in chat_page
    assert "<MemoryPanel" not in chat_page
    assert "memoryRefreshToken" not in chat_page
    assert "scheduleMemoryRefresh" not in chat_page
