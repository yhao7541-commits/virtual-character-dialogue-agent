from pathlib import Path


CHAT_PAGE = Path("web/src/pages/ChatPage.tsx")
CHAT_INPUT = Path("web/src/components/ChatInput.tsx")
STYLES = Path("web/src/styles.css")


def test_chat_sidebar_keeps_low_frequency_settings_collapsed() -> None:
    chat_page = CHAT_PAGE.read_text(encoding="utf-8")

    assert '<details className="sidebar-settings">' in chat_page
    assert "云翎的声音" in chat_page
    assert "<CharacterEditor" not in chat_page
    assert 'className="voice-library"' in chat_page


def test_chat_layout_prioritizes_the_conversation_canvas() -> None:
    styles = STYLES.read_text(encoding="utf-8")
    chat_input = CHAT_INPUT.read_text(encoding="utf-8")

    assert ".workspace-shell:not(.developer-layout)" in styles
    assert "grid-template-columns: 264px minmax(0, 1fr)" in styles
    assert ".role-column > .character-panel" in styles
    assert ".chat-page .welcome-card" in styles
    assert "rows={2}" in chat_input
