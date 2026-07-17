def test_project_root_finds_pyproject_from_nested_path(tmp_path) -> None:
    from app.core.paths import project_root

    root = tmp_path / "project"
    nested = root / "app" / "core"
    nested.mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")

    assert project_root(nested) == root


def test_data_dir_defaults_under_project_root(tmp_path) -> None:
    from app.core.paths import data_dir

    root = tmp_path / "project"
    root.mkdir()

    assert data_dir(root) == root / "data"


def test_ensure_data_dirs_creates_required_local_directories(tmp_path) -> None:
    from app.core.paths import ensure_data_dirs

    ensure_data_dirs(tmp_path)

    assert (tmp_path / "data" / "voices").is_dir()
    assert (tmp_path / "data" / "audio_outputs").is_dir()
    assert (tmp_path / "data" / "knowledge").is_dir()
    assert (tmp_path / "data" / "memory").is_dir()
