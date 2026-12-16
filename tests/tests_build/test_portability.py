"""Переносимость между ОС: вывод подпроцессов декодируется явно.

`subprocess.run(..., text=True)` без `encoding` декодирует вывод системной
кодировкой: на Windows это cp1252, и UTF-8 вывод ruff/pytest с кириллицей
падает с `UnicodeDecodeError`. Проверка запрещает такие вызовы в коде и тестах.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCANNED = ("install_app", "lang", "system", "ui", "tests")


def _implicit_text_calls(source: str) -> list[int]:
    """Строки вызовов `subprocess.run` с `text=True` и без `encoding`."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "run"):
            continue
        keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
        text = keywords.get("text")
        if isinstance(text, ast.Constant) and text.value is True:
            if "encoding" not in keywords:
                lines.append(node.lineno)
    return lines


@pytest.mark.unit
def test_checker_catches_implicit_encoding() -> None:
    """Негативный контроль: вызов без `encoding` обнаруживается."""
    assert _implicit_text_calls("subprocess.run(cmd, text=True)") == [1]
    assert (
        _implicit_text_calls('subprocess.run(cmd, text=True, encoding="utf-8")') == []
    )
    assert _implicit_text_calls("subprocess.run(cmd, capture_output=True)") == []


@pytest.mark.unit
def test_subprocess_text_output_has_explicit_encoding() -> None:
    """Код и тесты не полагаются на системную кодировку вывода подпроцесса."""
    violations: list[str] = []
    for name in SCANNED:
        for path in sorted((REPO / name).rglob("*.py")):
            if "NodeGraphQt" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            relative = path.relative_to(REPO).as_posix()
            violations.extend(
                f"{relative}:{line}" for line in _implicit_text_calls(source)
            )
    assert violations == []
