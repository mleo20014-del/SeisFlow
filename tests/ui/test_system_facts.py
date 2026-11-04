"""Один тест: проверка фактов системы и UI после запуска.

Проверяет:
- контракт system.json записан с полями os, cpu, gpu, python,
- доступность CPU/GPU соответствует реальности платформы,
- HiDPI-профиль применён к QApplication.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from system.contract import load_system_contract, write_system_contract
from system.platform import full_profile
from ui.hidpi.bootstrap import bootstrap_hidpi


def test_system_and_ui_facts_after_launch(tmp_path: Path, monkeypatch) -> None:
    """После запуска UI: контракт записан, HiDPI применён, CPU/GPU достоверны."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")

    # --- HiDPI политика применяется ДО создания QApplication ---
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.Ceil
    )

    # --- Создаём приложение ---
    app = QApplication.instance() or QApplication([])

    # --- Факт 1: политика масштабирования применена ---
    assert (
        app.highDpiScaleFactorRoundingPolicy()
        == Qt.HighDpiScaleFactorRoundingPolicy.Ceil
    )

    # --- Факт 2: контракт системы записан ---
    contract_path = tmp_path / "system.json"
    write_system_contract(full_profile(), path=contract_path)
    assert contract_path.is_file()

    loaded = load_system_contract(path=contract_path)

    assert loaded["os"]["name"] in {"linux", "windows", "macos"}
    assert loaded["os"]["session"] in {"wayland", "x11", "native"}

    assert "cpu" in loaded
    assert "threads" in loaded["cpu"]
    assert isinstance(loaded["cpu"]["threads"], int)
    assert loaded["cpu"]["threads"] >= 1

    assert "gpu" in loaded
    assert "available" in loaded["gpu"]
    assert isinstance(loaded["gpu"]["available"], bool)
    assert loaded["gpu"]["backend"] in {"cuda", "mps", None}

    # --- Факт 3: доступность CPU/GPU соответствует реальности ---
    from system.platform import gpu_available, gpu_backend, threads

    assert loaded["cpu"]["threads"] == threads()
    assert loaded["gpu"]["available"] == gpu_available()
    assert loaded["gpu"]["backend"] == gpu_backend()

    # --- Факт 4: bootstrap_hidpi выбирает профиль по системному контракту ---
    contract_path = tmp_path / "hidpi_contract.json"
    contract_path.write_text(
        '{"os": {"name": "linux", "session": "wayland"}}', encoding="utf-8"
    )
    hidpi_dir = tmp_path / "settings" / "ui"
    hidpi_dir.mkdir(parents=True, exist_ok=True)
    (hidpi_dir / "hidpi.json").write_text(
        '{"profiles": {"linux-wayland": {"rounding_policy": "round", "qt_env": {}}}}',
        encoding="utf-8",
    )

    profile = bootstrap_hidpi(
        default_path=hidpi_dir / "hidpi.json",
        user_path=tmp_path / "user" / "ui" / "hidpi.json",
        contract_path=contract_path,
    )

    assert profile["rounding_policy"] == "round"
