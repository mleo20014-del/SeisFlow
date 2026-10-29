"""Тесты кроссплатформенности слоя вычислений и графической оболочки.

Проверяют, что приложение не падает ни на одной целевой ОС, что CPU-fallback
всегда доступен и что результаты GPU-бэкендов совпадают с эталоном NumPy.

Запуск:
    pytest -m "not gpu and not metal and not network"   # только CI
    pytest -m gpu                                       # локально с NVIDIA
    pytest -m metal                                     # локально на macOS
"""

from __future__ import annotations

import logging
import os
import platform
from pathlib import Path

# Offscreen устанавливается до импорта Qt: иначе Qt попытается открыть окно.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from work.os_backend import ENV_COMPUTE, detect_platform_choice, get_compute_engine
from work.os_backend.fallback_cpu import CpuEngine, smoke_test

#: Допуск при сравнении GPU-результата с эталоном NumPy.
TOLERANCE = 1e-5

#: Корень проекта для поиска QML-файла.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _sample(size: int = 512) -> np.ndarray:
    """Создать детерминированный тестовый массив.

    Args:
        size: Длина массива.

    Returns:
        Массив float64 со значениями от 0 до 1.
    """
    return np.linspace(0.0, 1.0, size, dtype=np.float64)


# ───────────────────────────── CPU-fallback ────────────────────────────────


def test_cpu_fallback_always_available() -> None:
    """CPU-fallback доступен на любой платформе без дополнительных условий."""
    engine = CpuEngine()

    available, reason = engine.is_available()

    assert available is True
    assert reason, "Причина доступности должна быть непустой"


def test_forced_cpu_via_env(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Переменная SEISMIC_COMPUTE=cpu принудительно включает CPU-fallback."""
    monkeypatch.setenv(ENV_COMPUTE, "cpu")

    with caplog.at_level(logging.INFO, logger="work.os_backend"):
        engine = get_compute_engine()

    assert engine.name == "cpu"
    assert any("принудительно" in record.message for record in caplog.records)


def test_invalid_env_value_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """Некорректное значение SEISMIC_COMPUTE не приводит к падению."""
    monkeypatch.setenv(ENV_COMPUTE, "несуществующий")

    engine = get_compute_engine()

    assert engine.name in {"cpu", "cuda", "metal"}


def test_detect_platform_choice_returns_known_value() -> None:
    """Определение платформы возвращает одно из допустимых значений."""
    assert detect_platform_choice() in {"cpu", "cuda", "metal"}


def test_process_matches_numpy() -> None:
    """Результат бэкенда фабрики совпадает с эталоном NumPy в допуске."""
    engine = get_compute_engine()
    sample = _sample()

    actual = np.asarray(engine.process(sample), dtype=np.float64)

    assert actual.shape == sample.shape
    assert np.allclose(actual, sample * 2.0, rtol=TOLERANCE, atol=1e-8)


def test_smoke_test_rejects_wrong_result() -> None:
    """Смоук-тест отвергает бэкенд, возвращающий неверный результат."""

    class BrokenEngine:
        """Бэкенд, намеренно возвращающий неверные данные."""

        name = "broken"

        def process(self, data: np.ndarray) -> np.ndarray:
            """Вернуть нули вместо ожидаемого результата.

            Args:
                data: Входной массив.

            Returns:
                Массив нулей той же формы.
            """
            return np.zeros_like(data, dtype=np.float64)

        def is_available(self) -> tuple[bool, str]:
            """Сообщить о готовности.

            Returns:
                Кортеж `(True, 'искусственная поломка')`.
            """
            return True, "искусственная поломка"

    assert smoke_test(BrokenEngine()) is False


def test_broken_gpu_backend_does_not_crash() -> None:
    """Недоступный GPU-бэкенд не приводит к исключению — включается CPU."""
    engine = get_compute_engine(choice="cuda" if platform.system() != "Darwin" else "metal")

    available, reason = engine.is_available()

    assert isinstance(available, bool)
    assert reason, "Причина отказа должна быть непустой"
    assert np.allclose(
        np.asarray(engine.process(_sample(64)), dtype=np.float64),
        _sample(64) * 2.0,
        rtol=TOLERANCE,
        atol=1e-8,
    )


# ────────────────────────────── Графическая оболочка ──────────────────────


def test_pyside6_offscreen() -> None:
    """PySide6 загружает главный QML-файл в offscreen-режиме без падения."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    main_qml = PROJECT_ROOT / "ui" / "qml" / "main.qml"
    assert main_qml.is_file(), f"Главный QML-файл не найден: {main_qml}"

    app = QGuiApplication.instance() or QGuiApplication([])
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(main_qml.parent))
    engine.load(main_qml)

    assert engine.rootObjects(), f"Не удалось загрузить {main_qml} в offscreen-режиме"

    del engine, app


# ────────────────── GPU- и Metal-проверки (только локально) ─────────────────


@pytest.mark.gpu
@pytest.mark.skipif(platform.system() == "Darwin", reason="CUDA недоступна на macOS")
def test_cuda_backend_real() -> None:
    """Настоящий CUDA-бэкенд доступен и считает результат верно."""
    engine = get_compute_engine(choice="cuda")

    available, reason = engine.is_available()
    assert available, f"CUDA-бэкенд недоступен: {reason}"
    assert engine.name == "cuda"
    assert np.allclose(
        np.asarray(engine.process(_sample()), dtype=np.float64),
        _sample() * 2.0,
        rtol=TOLERANCE,
        atol=1e-8,
    )


@pytest.mark.metal
@pytest.mark.skipif(platform.system() != "Darwin", reason="Metal доступен только на macOS")
def test_metal_backend_real() -> None:
    """Настоящий Metal-бэкенд доступен и считает результат верно."""
    engine = get_compute_engine(choice="metal")

    available, reason = engine.is_available()
    assert available, f"Metal-бэкенд недоступен: {reason}"
    assert engine.name == "metal"
    assert np.allclose(
        np.asarray(engine.process(_sample()), dtype=np.float64),
        _sample() * 2.0,
        rtol=TOLERANCE,
        atol=1e-8,
    )
