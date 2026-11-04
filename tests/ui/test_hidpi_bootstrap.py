"""Тесты загрузчика HiDPI: выбор профиля по системному контракту и порядок запуска."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from ui.hidpi.bootstrap import (
    bootstrap_hidpi,
    load_hidpi_settings,
    profile_key,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _write(path: Path, payload: dict) -> None:
    """Пишет JSON-файл для теста."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_profile_key_for_linux_uses_session() -> None:
    """Для Linux ключ профиля учитывает графическую сессию."""
    assert (
        profile_key({"os": {"name": "linux", "session": "wayland"}}) == "linux-wayland"
    )
    assert profile_key({"os": {"name": "linux", "session": "x11"}}) == "linux-x11"


def test_profile_key_for_other_os_ignores_session() -> None:
    """Для Windows и macOS ключ профиля равен имени ОС."""
    assert profile_key({"os": {"name": "windows", "session": "native"}}) == "windows"
    assert profile_key({"os": {"name": "macos", "session": "native"}}) == "macos"


def test_profile_key_none_for_unknown_session() -> None:
    """Неизвестная сессия Linux даёт None: профиль не выбирается."""
    assert profile_key({"os": {"name": "linux", "session": "unknown"}}) is None
    assert profile_key({"os": {}}) is None


def test_missing_profile_is_not_replaced_by_default(tmp_path: Path) -> None:
    """Нет профиля для сессии — ничего не применяется, fallback не используется."""
    contract = tmp_path / "system.json"
    settings = tmp_path / "hidpi.json"
    user = tmp_path / "user.json"
    _write(contract, {"os": {"name": "linux", "session": "wayland"}})
    _write(settings, {"profiles": {"linux-x11": {"rounding_policy": "floor"}}})

    profile = bootstrap_hidpi(settings, user, contract)

    assert profile == {}


def test_profile_is_taken_from_contract(tmp_path: Path) -> None:
    """Профиль выбирается по ключу из системного контракта."""
    contract = tmp_path / "system.json"
    settings = tmp_path / "hidpi.json"
    user = tmp_path / "user.json"
    _write(contract, {"os": {"name": "linux", "session": "wayland"}})
    _write(
        settings,
        {
            "profiles": {
                "linux-wayland": {"rounding_policy": "pass_through", "qt_env": {}}
            }
        },
    )

    profile = bootstrap_hidpi(settings, user, contract)

    assert profile["rounding_policy"] == "pass_through"


def test_user_profile_overrides_default(tmp_path: Path) -> None:
    """Пользовательский файл меняет ключи выбранного профиля."""
    contract = tmp_path / "system.json"
    settings = tmp_path / "hidpi.json"
    user = tmp_path / "user.json"
    _write(contract, {"os": {"name": "linux", "session": "x11"}})
    _write(
        settings,
        {"profiles": {"linux-x11": {"rounding_policy": "pass_through", "qt_env": {}}}},
    )
    _write(user, {"profiles": {"linux-x11": {"rounding_policy": "floor"}}})

    merged = load_hidpi_settings(settings, user)

    assert merged["profiles"]["linux-x11"]["rounding_policy"] == "floor"


def test_missing_contract_returns_empty_profile(tmp_path: Path) -> None:
    """Нет контракта — профиль не применяется."""
    contract = tmp_path / "absent.json"
    settings = tmp_path / "hidpi.json"
    user = tmp_path / "user.json"
    _write(
        settings, {"profiles": {"linux-wayland": {"rounding_policy": "pass_through"}}}
    )

    assert bootstrap_hidpi(settings, user, contract) == {}


def test_policy_applied_before_qapplication(tmp_path: Path) -> None:
    """Политика округления применяется до создания QApplication (BUG-005)."""
    contract = tmp_path / "system.json"
    settings = tmp_path / "hidpi.json"
    user = tmp_path / "user.json"
    _write(contract, {"os": {"name": "linux", "session": "x11"}})
    _write(
        settings,
        {"profiles": {"linux-x11": {"rounding_policy": "floor", "qt_env": {}}}},
    )
    script = tmp_path / "order.py"
    script.write_text(
        "\n".join(
            [
                "import json",
                "from PySide6.QtWidgets import QApplication",
                "from ui.hidpi.bootstrap import bootstrap_hidpi",
                f"bootstrap_hidpi({str(settings)!r}, {str(user)!r}, {str(contract)!r})",
                "app = QApplication([])",
                "print(json.dumps({'policy': app.highDpiScaleFactorRoundingPolicy().name}))",
            ]
        ),
        encoding="utf-8",
    )
    env = {"PYTHONPATH": str(PROJECT_ROOT), "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])

    assert payload["policy"] == "Floor"
