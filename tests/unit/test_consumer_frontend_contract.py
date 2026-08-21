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


def test_frontend_is_login_only_when_registration_is_closed() -> None:
    auth_page = Path("web/src/pages/AuthPage.tsx").read_text(encoding="utf-8")

    assert 'import { login } from "../api/authApi"' in auth_page
    assert "register" not in auth_page
    assert "注册" not in auth_page


def test_frontend_is_yunling_only_and_keeps_pwa_metadata() -> None:
    character_api = Path("web/src/api/characterApi.ts").read_text(encoding="utf-8")
    chat_page = Path("web/src/pages/ChatPage.tsx").read_text(encoding="utf-8")
    memory_page = Path("web/src/pages/MemoryPage.tsx").read_text(encoding="utf-8")
    auth_page = Path("web/src/pages/AuthPage.tsx").read_text(encoding="utf-8")
    index_html = Path("web/index.html").read_text(encoding="utf-8")

    assert "createCharacter" in character_api
    assert "updateCharacter" in character_api
    assert "deleteCharacter" in character_api
    assert "CharacterEditor" not in chat_page
    assert "CharacterSelector" not in chat_page
    assert "CharacterSelector" not in memory_page
    assert "云翎" in auth_page
    assert 'rel="manifest"' in index_html
    assert Path("web/public/manifest.webmanifest").exists()
