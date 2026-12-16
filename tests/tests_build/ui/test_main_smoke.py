"""Честный Qt-smoke запуска приложения в offscreen."""

from __future__ import annotations

import getpass
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def _run_smoke(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Запускает `main.py --smoke` в offscreen с заданным окружением."""
    return subprocess.run(
        [sys.executable, "main.py", "--smoke"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


@pytest.mark.ui
def test_smoke_exits_zero_after_window_shown(tmp_path: Path) -> None:
    """Успешный smoke завершается сам и пишет лог запуска."""
    env = os.environ.copy()
    # Дочерний Python пишет stdout/stderr в UTF-8 на любой ОС (Windows: cp1252).
    env["PYTHONUTF8"] = "1"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["SEISFLOW_DATA_ROOT"] = str(tmp_path / "data")

    result = _run_smoke(env)

    assert result.returncode == 0, result.stdout + result.stderr
    log_path = tmp_path / "data" / "logs" / "ui" / "seisflow-ui.log"
    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert records
    assert all(record["level"] != "ERROR" for record in records)
    assert all(record["correlation_id"] for record in records)


@pytest.mark.faults
def test_smoke_fails_on_invalid_settings(tmp_path: Path) -> None:
    """Повреждённые настройки дают ненулевой код и типизированную ошибку."""
    data_root = tmp_path / "data"
    settings_dir = data_root / "users" / getpass.getuser() / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    (settings_dir / "logging.json").write_text("{ битый json", encoding="utf-8")

    env = os.environ.copy()
    # Дочерний Python пишет stdout/stderr в UTF-8 на любой ОС (Windows: cp1252).
    env["PYTHONUTF8"] = "1"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["SEISFLOW_DATA_ROOT"] = str(data_root)

    result = _run_smoke(env)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "SETTINGS_INVALID" in result.stdout + result.stderr
