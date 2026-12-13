"""Страж единого загрузчика настроек: нет дубликатов JSON-ридеров."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]

pytestmark = pytest.mark.unit

BANNED_READ_CALLS = {"json.load", "json.loads", "tomllib.load"}


def _expr_name(node: ast.AST) -> str:
    """Точечное имя выражения, например `json.load` для `json.load(...)`."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_expr_name(node.value)}.{node.attr}"
    return ""


def _json_read_calls(source: str) -> list[str]:
    """Имена вызовов чтения JSON/TOML в исходнике."""
    calls: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = _expr_name(node.func)
        if name in BANNED_READ_CALLS:
            calls.append(name)
    return calls


def _violations(zone: Path, excluded: set[str]) -> list[str]:
    """Нарушения: файлы вне исключений и форка, читающие JSON/TOML."""
    result: list[str] = []
    for path in sorted(zone.rglob("*.py")):
        if "NodeGraphQt" in path.parts:
            continue
        relative = path.relative_to(REPO).as_posix()
        if relative in excluded:
            continue
        for call in _json_read_calls(path.read_text(encoding="utf-8")):
            result.append(f"{relative}: {call}")
    return result


def test_checker_catches_violation() -> None:
    """Негативный контроль: чекер находит чтение JSON и TOML."""
    assert _json_read_calls("json.loads(text)") == ["json.loads"]
    assert _json_read_calls("json.load(path)") == ["json.load"]
    assert _json_read_calls("tomllib.load(handle)") == ["tomllib.load"]
    assert _json_read_calls("pathlib.Path.read_text()") == []


def test_no_duplicate_settings_readers() -> None:
    """Вне `system/settings.py` и форка нет читателей JSON/TOML."""
    assert _violations(REPO / "system", {"system/settings.py"}) == []
    assert _violations(REPO / "ui", set()) == []


def test_priority_reader_removed() -> None:
    """Дубликат ридера system/priority.py удалён."""
    assert not (REPO / "system" / "priority.py").exists()
