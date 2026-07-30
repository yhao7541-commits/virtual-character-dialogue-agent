"""Consistent, checksummed backups for the single-instance data directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from app.core.config import get_settings
from app.core.paths import data_dir
from app.product.store import ProductStore

BACKUP_SCHEMA_VERSION = 1
MANIFEST_NAME = "manifest.json"
PAYLOAD_PREFIX = "data/"


def create_backup(
    *,
    data_directory: str | Path,
    database_path: str | Path,
    destination: str | Path,
) -> Path:
    source_root = Path(data_directory).resolve()
    source_database = Path(database_path).resolve()
    output_path = Path(destination).resolve()
    if not source_root.is_dir():
        raise ValueError("Data directory does not exist")
    if not source_database.is_file():
        raise ValueError("SQLite database does not exist")
    try:
        database_relative = source_database.relative_to(source_root)
    except ValueError as exc:
        raise ValueError("SQLite database must be inside the data directory") from exc
    if output_path.suffix.lower() != ".zip":
        raise ValueError("Backup destination must use the .zip extension")
    if output_path.exists():
        raise ValueError("Backup destination already exists")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_archive = output_path.with_name(
        f".{output_path.name}.{uuid4().hex}.tmp"
    )
    with tempfile.TemporaryDirectory(prefix="character-backup-") as temporary:
        staged_root = Path(temporary) / "data"
        staged_root.mkdir()
        _snapshot_database(source_database, staged_root / database_relative)
        _copy_data_files(
            source_root,
            staged_root,
            excluded_database=database_relative,
        )
        files = {
            path.relative_to(staged_root).as_posix(): _sha256_file(path)
            for path in sorted(staged_root.rglob("*"))
            if path.is_file()
        }
        manifest = {
            "schema_version": BACKUP_SCHEMA_VERSION,
            "created_at": datetime.now(UTC).isoformat(),
            "database_path": database_relative.as_posix(),
            "files": files,
        }
        try:
            with zipfile.ZipFile(
                temporary_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=6,
            ) as archive:
                archive.writestr(
                    MANIFEST_NAME,
                    json.dumps(manifest, ensure_ascii=False, indent=2),
                )
                for relative_path in files:
                    archive.write(
                        staged_root / Path(relative_path),
                        f"{PAYLOAD_PREFIX}{relative_path}",
                    )
            verify_backup(temporary_archive)
            temporary_archive.replace(output_path)
        finally:
            temporary_archive.unlink(missing_ok=True)
    return output_path


def verify_backup(archive_path: str | Path) -> dict[str, Any]:
    path = Path(archive_path)
    if not path.is_file():
        raise ValueError("Backup archive does not exist")
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Backup archive contains duplicate paths")
            if MANIFEST_NAME not in names:
                raise ValueError("Backup manifest is missing")
            manifest = json.loads(archive.read(MANIFEST_NAME))
            files = _manifest_files(manifest)
            expected_names = {MANIFEST_NAME, *(f"{PAYLOAD_PREFIX}{name}" for name in files)}
            if set(names) != expected_names:
                raise ValueError("Backup archive contents do not match the manifest")
            for relative_path, expected_checksum in files.items():
                with archive.open(f"{PAYLOAD_PREFIX}{relative_path}") as source:
                    checksum = _sha256_stream(source)
                if checksum != expected_checksum:
                    raise ValueError(f"Backup checksum mismatch: {relative_path}")
    except (json.JSONDecodeError, zipfile.BadZipFile) as exc:
        raise ValueError("Backup archive is invalid") from exc
    return manifest


def restore_backup(archive_path: str | Path, target_directory: str | Path) -> Path:
    archive = Path(archive_path)
    target = Path(target_directory).resolve()
    manifest = verify_backup(archive)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError("Restore target must be an empty directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=f".{target.name}-restore-", dir=target.parent)
    )
    try:
        with zipfile.ZipFile(archive) as source_archive:
            for relative_path in _manifest_files(manifest):
                destination = staging / Path(relative_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with source_archive.open(
                    f"{PAYLOAD_PREFIX}{relative_path}"
                ) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output)
        if target.exists():
            target.rmdir()
        staging.replace(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return target


def _snapshot_database(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source)) as source_connection, closing(
        sqlite3.connect(destination)
    ) as destination_connection:
        source_connection.backup(destination_connection)


def _copy_data_files(
    source_root: Path,
    staged_root: Path,
    *,
    excluded_database: Path,
) -> None:
    database_sidecars = {
        Path(f"{excluded_database}-wal"),
        Path(f"{excluded_database}-shm"),
        Path(f"{excluded_database}-journal"),
    }
    for source in sorted(source_root.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(source_root)
        if relative == excluded_database or relative in database_sidecars:
            continue
        if relative.parts and relative.parts[0] == "backups":
            continue
        if source.is_symlink():
            raise ValueError(f"Backup does not support symbolic links: {relative}")
        destination = staged_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _manifest_files(manifest: Any) -> dict[str, str]:
    if not isinstance(manifest, dict):
        raise ValueError("Backup manifest must be an object")
    if manifest.get("schema_version") != BACKUP_SCHEMA_VERSION:
        raise ValueError("Unsupported backup schema version")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Backup manifest contains no files")
    validated: dict[str, str] = {}
    for relative_path, checksum in files.items():
        safe_path = _safe_relative_path(relative_path)
        if not isinstance(checksum, str) or len(checksum) != 64:
            raise ValueError(f"Invalid backup checksum: {safe_path}")
        validated[safe_path] = checksum
    database_path = _safe_relative_path(manifest.get("database_path"))
    if database_path not in validated:
        raise ValueError("Backup database is missing from the manifest")
    return validated


def _safe_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Backup path must be a non-empty string")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "." in path.parts or "\\" in value:
        raise ValueError(f"Unsafe backup path: {value}")
    return path.as_posix()


def _sha256_file(path: Path) -> str:
    with path.open("rb") as source:
        return _sha256_stream(source)


def _sha256_stream(source) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create, verify, or restore app backups")
    commands = parser.add_subparsers(dest="command", required=True)
    create_parser = commands.add_parser("create")
    create_parser.add_argument("--output", type=Path)
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("archive", type=Path)
    restore_parser = commands.add_parser("restore")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("--target", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "verify":
        manifest = verify_backup(args.archive)
        print(
            f"verified schema={manifest['schema_version']} files={len(manifest['files'])}"
        )
        return 0
    if args.command == "restore":
        restored = restore_backup(args.archive, args.target)
        print(restored)
        return 0

    settings = get_settings()
    root = data_dir()
    database = ProductStore.from_database_url(settings.database_url).database_path
    output = args.output or (
        root
        / "backups"
        / f"character-echo-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.zip"
    )
    print(
        create_backup(
            data_directory=root,
            database_path=database,
            destination=output,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
