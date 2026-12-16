"""Конфигурация сборки и инструментов находится в своих файлах."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]


def _pyproject() -> dict[str, Any]:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.mark.unit
def test_console_script_points_to_launcher() -> None:
    scripts = _pyproject()["project"]["scripts"]
    assert scripts["seisflow"] == "launcher:main"
    modules = _pyproject()["tool"]["setuptools"]["py-modules"]
    assert "launcher" in modules
    assert "main" in modules


@pytest.mark.unit
def test_readme_shows_only_user_commands() -> None:
    """README не раскрывает пользователю внутренний менеджер окружения."""
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "seisflow --install" in text
    assert re.search(r"(?m)^seisflow(?:\s+#.*)?$", text)
    assert "uv" not in text
    assert "uv run main.py" not in text


@pytest.mark.unit
def test_build_backend_is_setuptools() -> None:
    build_system = _pyproject()["build-system"]
    assert build_system["build-backend"] == "setuptools.build_meta"


@pytest.mark.unit
def test_tool_configs_live_in_own_files() -> None:
    tools = _pyproject().get("tool", {})
    assert set(tools) == {"uv", "setuptools"}
    assert (REPO / "pytest.ini").is_file()
    assert (REPO / "mypy.ini").is_file()
    assert (REPO / "ruff.toml").is_file()


@pytest.mark.unit
def test_zone_ruff_configs_extend_root_config() -> None:
    configs = [
        path
        for path in REPO.rglob("ruff.toml")
        if "NodeGraphQt" not in path.parts and path.parent != REPO
    ]
    assert configs
    root_config = (REPO / "ruff.toml").resolve()
    for path in configs:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
        extend = config.get("extend")
        assert extend, path
        assert (path.parent / extend).resolve() == root_config, path
