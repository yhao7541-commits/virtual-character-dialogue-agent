from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.memory.file_store import ensure_memory_layout, memory_root
from app.memory.frontmatter import format_frontmatter
from app.product.store import ProductStore


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
    )
    return TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )


def _register(client: TestClient, email: str = "user@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse-123"},
    )
    assert response.status_code == 201
    return response.json()


def test_register_login_logout_and_me(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    registered = _register(client, " User@Example.com ")
    assert registered["email"] == "user@example.com"
    assert client.get("/api/v1/auth/me").json() == registered

    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "correct-horse-123"},
    )
    assert duplicate.status_code == 409

    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401

    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "wrong-password"},
    )
    assert wrong.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "USER@example.com", "password": "correct-horse-123"},
    )
    assert login.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


def test_registration_is_disabled_by_default_outside_tests(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="local",
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )

    response = client.post(
        "/api/v1/auth/register",
        json={"email": "new@example.com", "password": "correct-horse-123"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Registration is disabled"}


def test_production_rejects_missing_or_untrusted_origin(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="production",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        trusted_origins="https://chat.example.com",
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        ),
        base_url="https://chat.example.com",
    )

    payload = {"email": "user@example.com", "password": "correct-horse-123"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 403
    assert (
        client.post(
            "/api/v1/auth/register",
            json=payload,
            headers={"Origin": "https://attacker.example"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/register",
            json=payload,
            headers={"Origin": "https://chat.example.com"},
        ).status_code
        == 201
    )


def test_expired_sessions_are_deleted_during_session_creation(tmp_path: Path) -> None:
    store = ProductStore(tmp_path / "app.db")
    user = store.create_user("user@example.com", "correct-horse-123")
    store.create_session(user["id"], ttl_hours=1)

    removed = store.delete_expired_sessions(
        now=datetime.now(UTC) + timedelta(hours=2)
    )

    assert removed == 1
    assert store.delete_expired_sessions() == 0


def test_default_app_completes_persisted_post_reply_job(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        background_job_poll_interval_ms=10,
    )

    with TestClient(create_app(settings=settings)) as client:
        _register(client)
        response = client.post(
            "/api/v1/chat",
            json={
                "character_id": "character_001",
                "message": "请记住：我喜欢简洁直接的回答。",
            },
        )
        assert response.status_code == 200

        deadline = monotonic() + 3
        counts = {}
        while monotonic() < deadline:
            counts = client.get("/ready").json()["background_jobs"]["counts"]
            if counts.get("succeeded") == 1:
                break
            sleep(0.02)

    assert counts["succeeded"] == 1
    assert counts["failed"] == 0


def test_chat_returns_server_conversation_id_and_restores_history(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client = _client(tmp_path, monkeypatch)
    user = _register(client)

    response = client.post(
        "/api/v1/chat",
        json={"character_id": "character_001", "message": "你好"},
    )

    assert response.status_code == 200
    payload = response.json()
    conversation_id = payload["conversation_id"]
    assert conversation_id.startswith("conversation_")

    stored_path = tmp_path / "data" / "conversations" / f"{conversation_id}.json"
    assert stored_path.exists()

    conversations = client.get(
        "/api/v1/conversations",
        params={"character_id": "character_001"},
    )
    assert conversations.status_code == 200
    assert conversations.json()[0]["id"] == conversation_id

    history = client.get(f"/api/v1/conversations/{conversation_id}")
    assert history.status_code == 200
    assert history.json()["user_id"] == user["id"]
    assert [(item["role"], item["content"]) for item in history.json()["messages"]] == [
        ("user", "你好"),
        ("assistant", "Mock reply: 你好"),
    ]

    continued = client.post(
        "/api/v1/chat",
        json={
            "character_id": "character_001",
            "conversation_id": conversation_id,
            "message": "继续",
        },
    )
    assert continued.status_code == 200
    assert continued.json()["conversation_id"] == conversation_id


def test_conversation_and_memory_are_not_accessible_to_another_user(
    tmp_path: Path,
    monkeypatch,
) -> None:
    owner = _client(tmp_path, monkeypatch)
    _register(owner, "owner@example.com")
    chat = owner.post(
        "/api/v1/chat",
        json={"character_id": "character_001", "message": "这是我的对话"},
    )
    conversation_id = chat.json()["conversation_id"]

    stranger = _client(tmp_path, monkeypatch)
    _register(stranger, "stranger@example.com")

    assert stranger.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
    assert (
        stranger.post(
            "/api/v1/chat",
            json={
                "character_id": "character_001",
                "conversation_id": conversation_id,
                "message": "尝试接管",
            },
        ).status_code
        == 404
    )
    assert (
        stranger.get(
            "/api/v1/memory",
            params={"character_id": "custom_missing"},
        ).status_code
        == 404
    )


def test_private_character_crud_and_ownership(tmp_path: Path, monkeypatch) -> None:
    owner = _client(tmp_path, monkeypatch)
    owner_user = _register(owner, "owner@example.com")

    created = owner.post(
        "/api/v1/characters",
        json={
            "name": "星遥",
            "profile": "一位帮助用户整理日常目标的私人角色。",
            "personality": "冷静、真诚、有边界感。",
            "speaking_style": "简洁、温和、给出可执行的下一步。",
            "boundaries": "不冒充真人，不提供危险建议。",
            "welcome_description": "我们从今天最重要的一件事开始。",
        },
    )
    assert created.status_code == 201
    character = created.json()
    assert character["id"].startswith("custom_")
    assert character["is_builtin"] is False
    assert character["is_editable"] is True

    listed = owner.get("/api/v1/characters").json()
    assert any(item["id"] == "character_001" and item["is_builtin"] for item in listed)
    assert any(item["id"] == character["id"] for item in listed)

    updated = owner.patch(
        f"/api/v1/characters/{character['id']}",
        json={"name": "星遥·计划版"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "星遥·计划版"

    chat = owner.post(
        "/api/v1/chat",
        json={"character_id": character["id"], "message": "记住这段私人对话"},
    )
    assert chat.status_code == 200
    conversation_id = chat.json()["conversation_id"]
    ensure_memory_layout(owner_user["id"], character["id"])
    private_memory_root = memory_root(owner_user["id"], character["id"])
    assert private_memory_root.exists()

    built_in_update = owner.patch(
        "/api/v1/characters/character_001",
        json={"name": "不能修改"},
    )
    assert built_in_update.status_code == 403

    stranger = _client(tmp_path, monkeypatch)
    _register(stranger, "stranger@example.com")
    assert stranger.get(f"/api/v1/characters/{character['id']}").status_code == 404
    assert stranger.delete(f"/api/v1/characters/{character['id']}").status_code == 404

    deleted = owner.delete(f"/api/v1/characters/{character['id']}")
    assert deleted.status_code == 204
    assert owner.get(f"/api/v1/characters/{character['id']}").status_code == 404
    assert owner.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
    assert not private_memory_root.exists()


def test_single_character_mode_only_allows_yunling(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path / "data"))
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        single_character_id="character_001",
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
    )
    store = ProductStore(tmp_path / "app.db")
    client = TestClient(
        create_app(
            settings=settings,
            product_store=store,
        )
    )
    user = _register(client)
    hidden_private_character = store.create_private_character(
        user["id"],
        {
            "name": "旧私人角色",
            "profile": "切换到单角色模式前保留的角色。",
            "personality": "冷静。",
            "speaking_style": "简洁。",
            "boundaries": "不提供危险建议。",
        },
    )

    listed = client.get("/api/v1/characters")
    assert listed.status_code == 200
    assert [character["id"] for character in listed.json()] == ["character_001"]
    assert listed.json()[0]["name"] == "云翎"

    assert client.get("/api/v1/characters/genshin_furina").status_code == 404
    assert (
        client.get(f"/api/v1/characters/{hidden_private_character['id']}").status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/characters",
            json={
                "name": "另一个角色",
                "profile": "不应被创建。",
                "personality": "冷静。",
                "speaking_style": "简洁。",
                "boundaries": "不提供危险建议。",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/chat",
            json={"character_id": "genshin_furina", "message": "你好"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/chat",
            json={"character_id": "character_001", "message": "你好"},
        ).status_code
        == 200
    )


def test_memory_topic_can_be_viewed_edited_and_deleted_by_owner_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    owner = _client(tmp_path, monkeypatch)
    user = _register(owner, "owner@example.com")
    ensure_memory_layout(user["id"], "character_001")
    topic_path = memory_root(user["id"], "character_001") / "topics" / "preference.md"
    topic_path.write_text(
        format_frontmatter(
            {
                "name": "交流偏好",
                "description": "用户偏好直接回答",
                "type": "preference",
                "keywords": ["直接"],
                "priority": 4,
            },
            "# 交流偏好\n\n- 用户偏好直接回答。",
        ),
        encoding="utf-8",
    )

    params = {"character_id": "character_001"}
    detail = owner.get(
        "/api/v1/memory/topics/topics/preference.md",
        params=params,
    )
    assert detail.status_code == 200
    assert "用户偏好直接回答" in detail.json()["content"]

    updated = owner.patch(
        "/api/v1/memory/topics/topics/preference.md",
        params=params,
        json={
            "description": "用户偏好直接且简短的回答",
            "content": "# 交流偏好\n\n- 用户偏好直接且简短的回答。",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "用户偏好直接且简短的回答"

    stranger = _client(tmp_path, monkeypatch)
    _register(stranger, "stranger@example.com")
    stranger_detail = stranger.get(
        "/api/v1/memory/topics/topics/preference.md",
        params=params,
    )
    assert stranger_detail.status_code == 404

    deleted = owner.delete(
        "/api/v1/memory/topics/topics/preference.md",
        params=params,
    )
    assert deleted.status_code == 200
    assert not topic_path.exists()


def test_authentication_failures_are_rate_limited(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        auth_attempt_limit=2,
        auth_attempt_window_seconds=60,
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )
    _register(client, "limited@example.com")
    client.post("/api/v1/auth/logout")

    for _ in range(2):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "limited@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email": "limited@example.com", "password": "wrong-password"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_password_change_revokes_other_sessions(tmp_path: Path, monkeypatch) -> None:
    owner = _client(tmp_path, monkeypatch)
    _register(owner, "secure@example.com")
    second_session = _client(tmp_path, monkeypatch)
    assert (
        second_session.post(
            "/api/v1/auth/login",
            json={
                "email": "secure@example.com",
                "password": "correct-horse-123",
            },
        ).status_code
        == 200
    )

    wrong = owner.post(
        "/api/v1/account/password",
        json={
            "current_password": "wrong-password",
            "new_password": "new-correct-horse-456",
        },
    )
    assert wrong.status_code == 401

    changed = owner.post(
        "/api/v1/account/password",
        json={
            "current_password": "correct-horse-123",
            "new_password": "new-correct-horse-456",
        },
    )
    assert changed.status_code == 204
    assert owner.get("/api/v1/auth/me").status_code == 200
    assert second_session.get("/api/v1/auth/me").status_code == 401

    owner.post("/api/v1/auth/logout")
    old_login = owner.post(
        "/api/v1/auth/login",
        json={"email": "secure@example.com", "password": "correct-horse-123"},
    )
    assert old_login.status_code == 401
    new_login = owner.post(
        "/api/v1/auth/login",
        json={
            "email": "secure@example.com",
            "password": "new-correct-horse-456",
        },
    )
    assert new_login.status_code == 200


def test_account_export_contains_only_current_user_data(
    tmp_path: Path,
    monkeypatch,
) -> None:
    owner = _client(tmp_path, monkeypatch)
    user = _register(owner, "export@example.com")
    chat = owner.post(
        "/api/v1/chat",
        json={"character_id": "character_001", "message": "export this message"},
    )
    assert chat.status_code == 200
    ensure_memory_layout(user["id"], "character_001")

    stranger = _client(tmp_path, monkeypatch)
    _register(stranger, "stranger-export@example.com")
    stranger_chat = stranger.post(
        "/api/v1/chat",
        json={"character_id": "character_001", "message": "private stranger data"},
    )
    assert stranger_chat.status_code == 200

    exported = owner.get("/api/v1/account/export")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    payload = exported.json()
    assert payload["user"]["email"] == "export@example.com"
    assert payload["exported_at"]
    assert payload["conversations"][0]["conversation_id"] == chat.json()["conversation_id"]
    assert "private stranger data" not in exported.text
    assert payload["memory"]["character_001"]["memory_index"].startswith("# Memory Index")


def test_account_deletion_removes_login_conversations_memory_and_characters(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client = _client(tmp_path, monkeypatch)
    user = _register(client, "delete@example.com")
    created = client.post(
        "/api/v1/characters",
        json={
            "name": "Private guide",
            "profile": "A private character.",
            "personality": "Calm and direct.",
            "speaking_style": "Concise.",
            "boundaries": "No unsafe advice.",
        },
    )
    assert created.status_code == 201
    chat = client.post(
        "/api/v1/chat",
        json={"character_id": created.json()["id"], "message": "delete me"},
    )
    assert chat.status_code == 200
    ensure_memory_layout(user["id"], created.json()["id"])
    conversation_path = (
        tmp_path
        / "data"
        / "conversations"
        / f"{chat.json()['conversation_id']}.json"
    )
    user_memory_root = tmp_path / "data" / "memory" / user["id"]

    wrong = client.request(
        "DELETE",
        "/api/v1/account",
        json={"password": "wrong-password"},
    )
    assert wrong.status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 200

    deleted = client.request(
        "DELETE",
        "/api/v1/account",
        json={"password": "correct-horse-123"},
    )
    assert deleted.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert not conversation_path.exists()
    assert not user_memory_root.exists()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "delete@example.com", "password": "correct-horse-123"},
    )
    assert login.status_code == 401
