"""Проверки логики --check скрипта обновления переводов."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from lang.update_translations import (
    _qm_is_current,
    _unfinished_messages,
    check_translations,
    find_tool,
)

pytestmark = pytest.mark.unit


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _ts(*messages: str) -> str:
    """Собирает минимальный .ts из сообщений."""
    body = "".join(messages)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<!DOCTYPE TS>\n"
        '<TS version="2.1" language="en" sourcelanguage="ru">\n'
        f"<context><name>MainWindow</name>{body}</context>\n"
        "</TS>\n"
    )


FINISHED = "<message><source>Готово</source><translation>Ready</translation></message>"
UNFINISHED = (
    "<message><source>Готово</source>"
    '<translation type="unfinished"></translation></message>'
)
EMPTY = "<message><source>Готово</source><translation></translation></message>"


def _compile(ts_file: Path, qm_file: Path) -> None:
    """Компилирует .ts → .qm бинарником lrelease."""
    lrelease = find_tool("lrelease")
    assert lrelease is not None
    subprocess.run(
        [lrelease, str(ts_file), "-qm", str(qm_file)], check=True, capture_output=True
    )


def test_unfinished_messages_detects_problems(tmp_path: Path) -> None:
    ts_file = tmp_path / "x.ts"
    _write(ts_file, _ts(UNFINISHED, EMPTY, FINISHED))
    assert _unfinished_messages(ts_file) == ["Готово", "Готово"]


def test_unfinished_messages_empty_when_finished(tmp_path: Path) -> None:
    ts_file = tmp_path / "x.ts"
    _write(ts_file, _ts(FINISHED))
    assert _unfinished_messages(ts_file) == []


def test_qm_is_current(tmp_path: Path) -> None:
    lrelease = find_tool("lrelease")
    assert lrelease is not None
    ts_file = tmp_path / "seisflow_en.ts"
    qm_file = tmp_path / "seisflow_en.qm"
    _write(ts_file, _ts(FINISHED))
    _compile(ts_file, qm_file)
    assert _qm_is_current(ts_file, qm_file, lrelease) is True


def test_qm_stale_when_different(tmp_path: Path) -> None:
    lrelease = find_tool("lrelease")
    assert lrelease is not None
    ts_file = tmp_path / "seisflow_en.ts"
    qm_file = tmp_path / "seisflow_en.qm"
    _write(ts_file, _ts(FINISHED))
    _write(qm_file, "garbage")
    assert _qm_is_current(ts_file, qm_file, lrelease) is False


def test_qm_is_current_raises_on_broken_tool(tmp_path: Path) -> None:
    ts_file = tmp_path / "seisflow_en.ts"
    qm_file = tmp_path / "seisflow_en.qm"
    _write(ts_file, _ts(FINISHED))
    _write(qm_file, "garbage")
    with pytest.raises(RuntimeError):
        _qm_is_current(ts_file, qm_file, "/bin/false")


def test_check_translations_reports_broken_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path / "seisflow_en.ts", _ts(FINISHED))
    _write(tmp_path / "seisflow_en.qm", "garbage")

    def _boom(ts_file: Path, qm_file: Path, lrelease_bin: str) -> bool:
        raise RuntimeError("lrelease не выполнился")

    monkeypatch.setattr("lang.update_translations._qm_is_current", _boom)
    monkeypatch.setattr(
        "lang.update_translations.find_tool", lambda _name: "/fake/lrelease"
    )
    assert check_translations(lang_dir=tmp_path, languages=("en",)) == 1


def test_check_translations_correct_pair(tmp_path: Path) -> None:
    ts_file = tmp_path / "seisflow_en.ts"
    qm_file = tmp_path / "seisflow_en.qm"
    _write(ts_file, _ts(FINISHED))
    _compile(ts_file, qm_file)
    assert check_translations(lang_dir=tmp_path, languages=("en",)) == 0


def test_check_translations_fails_on_unfinished(tmp_path: Path) -> None:
    _write(tmp_path / "seisflow_en.ts", _ts(UNFINISHED))
    assert check_translations(lang_dir=tmp_path, languages=("en",)) == 1
