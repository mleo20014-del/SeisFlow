"""Проверки переводов seisflow_ru / seisflow_en."""

from __future__ import annotations

import ast
from pathlib import Path
from xml.etree import ElementTree

import pytest

from lang.translator import LANGUAGES
from lang.update_translations import _qm_is_current, find_tool

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
LANG = REPO / "lang"


def _sources(ts_file: Path) -> set[str]:
    """Источники всех сообщений .ts."""
    root = ElementTree.parse(ts_file).getroot()
    return {message.findtext("source") or "" for message in root.iter("message")}


def _unfinished(ts_file: Path) -> list[str]:
    """Источники сообщений с незавершённым или пустым переводом."""
    root = ElementTree.parse(ts_file).getroot()
    result: list[str] = []
    for message in root.iter("message"):
        source = message.findtext("source") or ""
        translation = message.find("translation")
        if (
            translation is None
            or translation.get("type") == "unfinished"
            or not (translation.text or "").strip()
        ):
            result.append(source)
    return result


def _tr_literals(source: str) -> set[str]:
    """Литералы tr()/translate()/QT_TRANSLATE_NOOP() в исходнике."""
    literals: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            name = func.attr
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        if name in ("tr", "translate", "QT_TRANSLATE_NOOP"):
            index = 1 if name in ("translate", "QT_TRANSLATE_NOOP") else 0
            args = node.args
            arg = args[index] if len(args) > index else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                literals.add(arg.value)
    return literals


def _all_source_literals() -> set[str]:
    """Все переводимые литералы из ui/** (без форка) и main.py."""
    literals: set[str] = set()
    for path in sorted((REPO / "ui").rglob("*.py")):
        if "NodeGraphQt" in path.parts:
            continue
        literals |= _tr_literals(path.read_text(encoding="utf-8"))
    literals |= _tr_literals((REPO / "main.py").read_text(encoding="utf-8"))
    return literals


def test_translation_files_exist_with_seisflow_names() -> None:
    for language in LANGUAGES:
        assert (LANG / f"seisflow_{language}.ts").is_file()
        assert (LANG / f"seisflow_{language}.qm").is_file()
        assert not (LANG / f"seismic_{language}.ts").exists()
        assert not (LANG / f"seismic_{language}.qm").exists()


def test_ts_language_attributes() -> None:
    ru = ElementTree.parse(LANG / "seisflow_ru.ts").getroot()
    en = ElementTree.parse(LANG / "seisflow_en.ts").getroot()
    assert ru.get("sourcelanguage") == "ru"
    assert ru.get("language") == "ru"
    assert en.get("sourcelanguage") == "ru"
    assert en.get("language") == "en"


def test_no_unfinished_translations() -> None:
    assert _unfinished(LANG / "seisflow_ru.ts") == []
    assert _unfinished(LANG / "seisflow_en.ts") == []


def test_all_source_literals_are_translated() -> None:
    literals = _all_source_literals()
    ru_sources = _sources(LANG / "seisflow_ru.ts")
    en_sources = _sources(LANG / "seisflow_en.ts")
    assert literals, "не найдено ни одного переводимого литерала"
    assert literals <= ru_sources
    assert literals <= en_sources


def test_qm_files_are_current() -> None:
    lrelease = find_tool("lrelease")
    assert lrelease is not None
    for language in LANGUAGES:
        ts_file = LANG / f"seisflow_{language}.ts"
        qm_file = LANG / f"seisflow_{language}.qm"
        assert _qm_is_current(ts_file, qm_file, lrelease)


def test_lang_has_no_qt_imports() -> None:
    banned = {"PySide6", "pyqtgraph", "vtkmodules", "matplotlib"}
    for path in sorted((REPO / "lang").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in banned, (
                        f"{path}: {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in banned, f"{path}: {node.module}"
