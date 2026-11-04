"""Регрессия BUG-001: закрытие откреплённого холста не должно ронять процесс.

Сценарий из develop/bugs.md: открепить холст, закрыть его, открепить другой, выйти.
Раньше приложение падало с SIGSEGV при разрушении QApplication.
Тест выполняется в отдельном процессе: падение не должно ронять pytest.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

SCENARIO = """
import json, sys
from PySide6.QtWidgets import QApplication
from ui.shape.main_window import MainWindow
from ui.theme.theme_manager import ThemeManager
from ui.theme.seismic_style import SeismicStyle

app = QApplication([])
theme = ThemeManager()
app.setStyle(SeismicStyle(theme))
app.setPalette(theme.palette())
window = MainWindow(theme)
window.show()
app.processEvents()

host = window._host
actions = window._actions

first = actions.create()
app.processEvents()
floating = host.docks[first.cid]
floating.setFloating()
app.processEvents()

# Закрытие холста: возврат в область, скрытие, пул (без удаления дока).
actions.close(first.cid)
app.processEvents()

second = actions.create()
app.processEvents()
host.docks[second.cid].setFloating()
app.processEvents()

print(json.dumps({"floating": len(window._manager.floatingWidgets())}))
"""


def _run(script: str, name: str) -> subprocess.CompletedProcess:
    """Запускает сценарий в отдельном процессе с offscreen-платформой."""
    path = PROJECT_ROOT / "tests" / "ui" / f"_scenario_{name}.py"
    path.write_text(script, encoding="utf-8")
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": str(PROJECT_ROOT),
    }
    try:
        return subprocess.run(
            [sys.executable, str(path)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=90,
        )
    finally:
        path.unlink(missing_ok=True)


def test_closing_floating_canvas_does_not_crash_on_exit() -> None:
    """Закрытие откреплённого холста и открепление нового не роняют процесс."""
    result = _run(SCENARIO, "floating_close")

    assert result.returncode == 0, (
        f"процесс завершился с кодом {result.returncode}: {result.stderr[-500:]}"
    )
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["floating"] == 1


def test_canvas_pool_stress_two_hundred_cycles() -> None:
    """200 циклов создать, открепить, закрыть, переиспользовать — без падения."""
    script = """
import json
from PySide6.QtWidgets import QApplication
from ui.shape.main_window import MainWindow
from ui.theme.theme_manager import ThemeManager
from ui.theme.seismic_style import SeismicStyle

app = QApplication([])
theme = ThemeManager()
app.setStyle(SeismicStyle(theme))
app.setPalette(theme.palette())
window = MainWindow(theme)
window.show()
app.processEvents()

host = window._host
actions = window._actions
for _ in range(200):
    spec = actions.create()
    app.processEvents()
    host.docks[spec.cid].setFloating()
    app.processEvents()
    actions.close(spec.cid)
    app.processEvents()

print(json.dumps({"created": actions.registry.counter}))
"""
    result = _run(script, "stress")

    assert result.returncode == 0, (
        f"процесс завершился с кодом {result.returncode}: {result.stderr[-500:]}"
    )
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["created"] >= 201
