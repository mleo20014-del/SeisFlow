"""Единый источник сведений о системе для контракта /config/sys/system.json.

Собирает: ОС, тип сессии, экраны (через QGuiApplication), количество потоков CPU
и доступность GPU.
"""

from __future__ import annotations

import logging
import os
import platform as _platform_module
from dataclasses import dataclass
from typing import Any, cast

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenInfo:
    """Снимок одного экрана: имя, devicePixelRatio, логический DPI, геометрия."""

    name: str
    device_pixel_ratio: float
    logical_dpi: float
    geometry: tuple[int, int, int, int]


@dataclass(frozen=True)
class PlatformInfo:
    """Результат определения платформы: ОС, сессия, ключ профиля, экраны."""

    os_name: str | None
    session_type: str | None
    profile_key: str | None
    screens: tuple[ScreenInfo, ...]


def os_name() -> str | None:
    """Нормализованное имя ОС: linux, windows или macos."""
    system = _platform_module.system().lower()
    if system == "darwin":
        return "macos"
    if system == "windows":
        return "windows"
    if system == "linux":
        return "linux"
    logger.error("Ваша ОС не поддерживается")
    return None


def session_type() -> str | None:
    """Тип сессии: wayland/x11 для Linux, native для Windows/macOS."""
    my_platform = os_name()
    if my_platform is None:
        return None

    if my_platform != "linux":
        return "native"
    st = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if st == "wayland":
        return "wayland"
    if st == "x11":
        return "x11"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    logger.error("Не распознан графический движок")
    return None


def profile_key(os_name_val: str | None, session_type_val: str | None) -> str | None:
    """Ключ профиля для сочетания ОС и типа сессии."""
    return f"linux-{session_type_val}" if os_name_val == "linux" else os_name_val


def screens() -> tuple[ScreenInfo, ...]:
    """Список экранов через уже созданный QApplication.

    Возвращает пустой кортеж, если Qt не импортирован или приложение не создано.
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        logger.warning("QApplication не создан — опрос экранов пропущен.")
        return ()
    app = cast(QApplication, app)

    return tuple(
        ScreenInfo(
            name=screen.name(),
            device_pixel_ratio=screen.devicePixelRatio(),
            logical_dpi=screen.logicalDotsPerInch(),
            geometry=(
                screen.geometry().x(),
                screen.geometry().y(),
                screen.geometry().width(),
                screen.geometry().height(),
            ),
        )
        for screen in app.screens()
    )


def threads() -> int:
    """Количество потоков CPU (os.cpu_count(), минимум 1)."""
    count = os.cpu_count()
    return count if count is not None else 1


def gpu_available() -> bool:
    """Признак доступности GPU (CUDA или MPS)."""
    try:
        import torch  # pylint: disable=import-outside-toplevel

        return bool(torch.cuda.is_available() or torch.backends.mps.is_available())
    except ImportError:
        return False


def gpu_backend() -> str | None:
    """Имя бэкенда GPU: cuda, mps или None."""
    try:
        import torch  # pylint: disable=import-outside-toplevel

        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return None


def full_profile() -> dict[str, Any]:
    """Собирает полный профиль системы для записи в system.json.

    Возвращает словарь в формате opencode:
    только текущая ОС, без перечисления всех платформ.
    """
    os_name_val = os_name()
    session_type_val = session_type()
    screens_tuple = screens()

    return {
        "version": "1.0",
        "os": {
            "name": os_name_val,
            "session": session_type_val,
        },
        "screens": [
            {
                "name": screen.name,
                "device_pixel_ratio": screen.device_pixel_ratio,
                "logical_dpi": screen.logical_dpi,
                "geometry": list(screen.geometry),
            }
            for screen in screens_tuple
        ],
        "cpu": {
            "threads": threads(),
        },
        "gpu": {
            "available": gpu_available(),
            "backend": gpu_backend(),
        },
    }


def detect_platform(screens: tuple[ScreenInfo, ...] = ()) -> PlatformInfo:
    """Определяет ОС, тип сессии и ключ профиля HiDPI.

    Аргумент screens передаётся отдельно, так как список экранов доступен
    только после создания QGuiApplication.
    """
    os_name_val = os_name()
    session_type_val = session_type()
    info = PlatformInfo(
        os_name=os_name_val,
        session_type=session_type_val,
        profile_key=profile_key(os_name_val, session_type_val),
        screens=screens,
    )
    logger.info(
        "Платформа определена: ОС=%s, сессия=%s, профиль=%s, экранов=%d",
        info.os_name,
        info.session_type,
        info.profile_key,
        len(info.screens),
    )
    return info


def probe_screens() -> tuple[ScreenInfo, ...]:
    """Опрашивает список экранов через уже созданный QApplication."""
    return screens()


def has_mixed_dpi(screens: tuple[ScreenInfo, ...]) -> bool:
    """Возвращает True, если среди экранов есть разные devicePixelRatio."""
    return len({screen.device_pixel_ratio for screen in screens}) > 1
