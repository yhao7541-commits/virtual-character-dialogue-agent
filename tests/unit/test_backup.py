from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.product.backup import create_backup, restore_backup, verify_backup


def _seed_data(root: Path) -> Path:
    root.mkdir()
    database_path = root / "app.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE notes (body TEXT NOT NULL)")
        connection.execute("INSERT INTO notes (body) VALUES ('before-backup')")
    conversation = root / "conversations" / "conversation_001.json"
    conversation.parent.mkdir()
    conversation.write_text('{"message":"private conversation"}', encoding="utf-8")
    memory = root / "memory" / "user_001" / "character_001" / "memory.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("# Memory Index\n", encoding="utf-8")
    return database_path


def test_backup_round_trip_uses_consistent_database_snapshot(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    database_path = _seed_data(data_root)
    archive = create_backup(
        data_directory=data_root,
        database_path=database_path,
        destination=tmp_path / "backups" / "snapshot.zip",
    )

    with sqlite3.connect(database_path) as connection:
        connection.execute("INSERT INTO notes (body) VALUES ('after-backup')")

    manifest = verify_backup(archive)
    assert manifest["schema_version"] == 1
    assert "app.db" in manifest["files"]
    assert "conversations/conversation_001.json" in manifest["files"]
    assert "memory/user_001/character_001/memory.md" in manifest["files"]

    restored = restore_backup(archive, tmp_path / "restored")
    with sqlite3.connect(restored / "app.db") as connection:
        rows = connection.execute("SELECT body FROM notes ORDER BY rowid").fetchall()
    assert rows == [("before-backup",)]
    assert (
        restored / "conversations" / "conversation_001.json"
    ).read_text(encoding="utf-8") == '{"message":"private conversation"}'


def test_backup_verification_rejects_modified_payload(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    database_path = _seed_data(data_root)
    archive = create_backup(
        data_directory=data_root,
        database_path=database_path,
        destination=tmp_path / "snapshot.zip",
    )
    rewritten = tmp_path / "modified.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(
        rewritten,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as target:
        for name in source.namelist():
            content = source.read(name)
            if name == "data/conversations/conversation_001.json":
                content = b'{"message":"tampered"}'
            target.writestr(name, content)

    with pytest.raises(ValueError, match="checksum"):
        verify_backup(rewritten)


def test_restore_refuses_nonempty_target(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    database_path = _seed_data(data_root)
    archive = create_backup(
        data_directory=data_root,
        database_path=database_path,
        destination=tmp_path / "snapshot.zip",
    )
    target = tmp_path / "existing"
    target.mkdir()
    (target / "keep.txt").write_text("do not overwrite", encoding="utf-8")

    with pytest.raises(ValueError, match="empty"):
        restore_backup(archive, target)
    assert (target / "keep.txt").read_text(encoding="utf-8") == "do not overwrite"


def test_backup_refuses_to_overwrite_existing_archive(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    database_path = _seed_data(data_root)
    archive = tmp_path / "snapshot.zip"
    archive.write_text("keep existing backup", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists"):
        create_backup(
            data_directory=data_root,
            database_path=database_path,
            destination=archive,
        )
    assert archive.read_text(encoding="utf-8") == "keep existing backup"


def test_manifest_contains_no_absolute_or_parent_paths(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    database_path = _seed_data(data_root)
    archive = create_backup(
        data_directory=data_root,
        database_path=database_path,
        destination=tmp_path / "snapshot.zip",
    )

    with zipfile.ZipFile(archive) as source:
        manifest = json.loads(source.read("manifest.json"))
    assert all(
        not Path(path).is_absolute() and ".." not in Path(path).parts
        for path in manifest["files"]
    )
