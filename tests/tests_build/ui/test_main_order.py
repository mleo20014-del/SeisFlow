"""Порядок запуска Qt: проверка среды и HiDPI до QApplication."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from textwrap import dedent

import pytest

REPO = Path(__file__).resolve().parents[3]
MAIN = REPO / "main.py"


def _call_lines(source: str, name: str) -> list[int]:
    """Строки вызовов функции с именем `name`."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == name:
            lines.append(node.lineno)
        elif isinstance(func, ast.Attribute) and func.attr == name:
            lines.append(node.lineno)
    return lines


@pytest.mark.unit
def test_qt_bootstrap_precedes_qapplication() -> None:
    source = MAIN.read_text(encoding="utf-8")
    qapp = _call_lines(source, "QApplication")
    ensure = _call_lines(source, "ensure_qt_platform")
    hidpi = _call_lines(source, "bootstrap_hidpi")
    assert qapp and ensure and hidpi
    assert ensure[0] < qapp[0]
    assert hidpi[0] < qapp[0]


#: Отказ графической среды воспроизводится на любой ОС: дочерний процесс
#: считает себя Linux без дисплея (`platform.system` и `check_display` видят
#: одно и то же окружение), и весь путь `run()` до `DISPLAY_UNAVAILABLE`
#: выполняется по-настоящему, без подмены самой обработки ошибки.
_NO_DISPLAY_SCRIPT = dedent(
    """
    import platform
    import sys

    platform.system = lambda: "Linux"
    from main import run

    sys.exit(run())
    """
)


@pytest.mark.faults
def test_run_without_display_returns_nonzero(tmp_path: Path) -> None:
    """Без графической среды процесс уходит с кодом 1 и типизированной ошибкой."""
    env = os.environ.copy()
    # Дочерний Python пишет stdout/stderr в UTF-8 на любой ОС (Windows: cp1252).
    env["PYTHONUTF8"] = "1"
    for name in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_SESSION_TYPE",
        "XDG_RUNTIME_DIR",
        "QT_QPA_PLATFORM",
    ):
        env.pop(name, None)
    data_root = tmp_path / "data"
    env["SEISFLOW_DATA_ROOT"] = str(data_root)
    result = subprocess.run(
        [sys.executable, "-c", _NO_DISPLAY_SCRIPT],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    # Отказ запуска не должен быть «тихим»: код ошибки виден в stderr.
    assert "DISPLAY_UNAVAILABLE" in result.stderr, result.stdout + result.stderr

    log_path = data_root / "logs" / "ui" / "seisflow-ui.log"
    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    error = next(
        record for record in records if record["error_code"] == "DISPLAY_UNAVAILABLE"
    )
    assert error["level"] == "ERROR"
    assert error["correlation_id"]
    uuid.UUID(error["correlation_id"])


@pytest.mark.ui
def test_prepare_runs_before_qapplication(tmp_path: Path) -> None:
    """Среда Qt и HiDPI готовится до создания QApplication в фактическом порядке.

    Лексическая проверка номеров строк не ловит перестановку вызовов внутри
    `run()`; здесь проверяется реальная последовательность выполнения в
    отдельном процессе (QApplication в процессе единственный).
    """
    script = dedent(
        """
        from PySide6.QtWidgets import QApplication as RealQApplication

        import main as main_module
        from system.facts import collect_system_facts

        order = []

        def fake_prepare(paths):
            order.append("prepare")
            return collect_system_facts(), None

        def fake_create():
            order.append("qapp")
            return RealQApplication([])

        main_module._prepare_environment = fake_prepare
        main_module._create_application = fake_create
        code = main_module.run(smoke=True)
        print(f"ORDER={','.join(order)} CODE={code}")
        """
    )
    env = os.environ.copy()
    # Дочерний Python пишет stdout/stderr в UTF-8 на любой ОС (Windows: cp1252).
    env["PYTHONUTF8"] = "1"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["SEISFLOW_DATA_ROOT"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ORDER=prepare,qapp CODE=0" in result.stdout, result.stdout + result.stderr
