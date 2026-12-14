"""Порядок запуска Qt: проверка среды и HiDPI до QApplication."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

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


@pytest.mark.skipif(
    sys.platform != "linux", reason="DISPLAY/WAYLAND_DISPLAY — только Linux"
)
@pytest.mark.faults
def test_run_without_display_returns_nonzero(tmp_path: Path) -> None:
    """Без графической среды процесс уходит с кодом 1 и типизированной ошибкой."""
    env = os.environ.copy()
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
        [sys.executable, "-c", "import sys; from main import run; sys.exit(run())"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr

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
