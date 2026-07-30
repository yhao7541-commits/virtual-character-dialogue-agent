from pathlib import Path


def test_frontend_uses_authenticated_consumer_api_and_server_conversation_id() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    chat_page = Path("web/src/pages/ChatPage.tsx").read_text(encoding="utf-8")
    chat_api = Path("web/src/api/chatApi.ts").read_text(encoding="utf-8")

    assert "AuthPage" in app
    assert "getCurrentUser" in app
    assert '"/api/v1/chat"' in chat_api
    assert "/api/v1/conversations" in chat_api
    assert "response.conversation_id" in chat_page
    assert 'const USER_ID = "local_user"' not in chat_page


def test_frontend_exposes_private_character_crud_and_pwa_metadata() -> None:
    character_api = Path("web/src/api/characterApi.ts").read_text(encoding="utf-8")
    chat_page = Path("web/src/pages/ChatPage.tsx").read_text(encoding="utf-8")
    index_html = Path("web/index.html").read_text(encoding="utf-8")

    assert "createCharacter" in character_api
    assert "updateCharacter" in character_api
    assert "deleteCharacter" in character_api
    assert "CharacterEditor" in chat_page
    assert 'rel="manifest"' in index_html
    assert Path("web/public/manifest.webmanifest").exists()
