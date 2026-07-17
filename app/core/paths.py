"""Filesystem path helpers for local runtime data."""

from __future__ import annotations

from pathlib import Path


def project_root(start: str | Path | None = None) -> Path:
    current = Path.cwd() if start is None else Path(start)
    current = current.resolve()
    if current.is_file():
        current = current.parent

    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate

    return current


def data_dir(root: str | Path | None = None) -> Path:
    base = project_root(root) if root is None else Path(root).resolve()
    return base / "data"


def ensure_data_dirs(root: str | Path | None = None) -> None:
    base = data_dir(root)
    for path in (
        base,
        base / "voices",
        base / "audio_outputs",
        base / "knowledge",
        base / "memory",
    ):
        path.mkdir(parents=True, exist_ok=True)
