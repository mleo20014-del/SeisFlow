"""Проверки путей данных: data_root, каталоги проекта, ensure_dir."""

from __future__ import annotations

from pathlib import Path

import pytest
from platformdirs import user_data_dir

from system.errors import (
    DataRootError,
    PathNotWritableError,
    ProjectSlugError,
    UserIdError,
)
from system.paths import AppPaths, ensure_dir, resolve_paths

pytestmark = pytest.mark.unit


def test_data_root_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "seisflow-data"
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(target))
    assert resolve_paths().data_root == target.resolve()


def test_data_root_defaults_to_platformdirs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEISFLOW_DATA_ROOT", raising=False)
    assert resolve_paths().data_root == Path(user_data_dir("SeisFlow"))


def test_data_root_empty_env_defaults_to_platformdirs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", "   ")
    assert resolve_paths().data_root == Path(user_data_dir("SeisFlow"))


def test_data_root_env_pointing_to_file_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "not-a-dir"
    file.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(file))
    with pytest.raises(DataRootError):
        resolve_paths()


def test_resolve_paths_does_not_create_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new-data-root"
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(target))
    resolve_paths()
    assert not target.exists()


def test_user_id_normalizes_path_separators(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEISFLOW_DATA_ROOT", raising=False)
    monkeypatch.setattr("system.paths.getpass.getuser", lambda: "DOMAIN\\matvey")
    assert resolve_paths().user_id == "DOMAIN_matvey"


def test_user_id_unavailable_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEISFLOW_DATA_ROOT", raising=False)

    def broken() -> str:
        raise OSError("no user")

    monkeypatch.setattr("system.paths.getpass.getuser", broken)
    with pytest.raises(UserIdError):
        resolve_paths()


def test_project_root_composition() -> None:
    paths = AppPaths(data_root=Path("/data"), user_id="matvey")
    assert paths.project_root("proj") == Path("/data") / "projects" / "proj"


@pytest.mark.parametrize("slug", ["", ".", "..", "a/b", "a\\b", "a\x00b"])
def test_project_root_rejects_bad_slugs(slug: str) -> None:
    paths = AppPaths(data_root=Path("/data"), user_id="matvey")
    with pytest.raises(ProjectSlugError):
        paths.project_root(slug)


def test_ensure_dir_creates_tree(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b"
    assert ensure_dir(target) == target
    assert target.is_dir()


def test_ensure_dir_under_file_raises(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x", encoding="utf-8")
    with pytest.raises(PathNotWritableError):
        ensure_dir(file / "sub")
