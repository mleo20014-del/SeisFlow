"""Определение платформы, сессии и экранов для выбора профиля HiDPI.

Модуль не создаёт QApplication и не импортирует Qt на уровне определения ОС/сессии:
эта часть работает до запуска Qt. Информация об экранах (devicePixelRatio, геометрия)
запрашивается отдельной функцией, которая принимает уже созданный QGuiApplication,
потому что список экранов доступен только после его создания.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
from dataclasses import dataclass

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
    """Результат определения платформы: ОС, тип сессии, профиль по умолчанию."""

    os_name: str
    session_type: str
    profile_key: str
    screens: tuple[ScreenInfo, ...]


def _detect_os_name() -> str:
    """Возвращает нормализованное имя ОС: windows, macos или linux."""
    system = platform.system().lower()
    if system == "darwin":
        return "macos"
    if system == "windows":
        return "windows"
    return "linux"


def _detect_linux_session_type() -> str:
    """Определяет тип сессии на Linux: wayland или x11.

    Порядок проверки: переменная XDG_SESSION_TYPE (самый надёжный источник),
    затем наличие WAYLAND_DISPLAY как резерв. Если ничего не найдено,
    считаем сессию x11 — это более строгий профиль (общий масштаб на сессию).
    """
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type == "wayland":
        return "wayland"
    if session_type == "x11":
        return "x11"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11"


def _profile_key_for(os_name: str, session_type: str) -> str:
    """Возвращает ключ профиля из hidpi.json для сочетания ОС и типа сессии."""
    if os_name == "linux":
        return f"linux-{session_type}"
    return os_name


def detect_platform(screens: tuple[ScreenInfo, ...] = ()) -> PlatformInfo:
    """Определяет ОС, тип сессии и ключ профиля HiDPI.

    Аргумент screens передаётся отдельно (раздел probe_screens), так как список
    экранов доступен только после создания QGuiApplication, а эта функция
    может вызываться и до него.
    """
    os_name = _detect_os_name()
    session_type = "native" if os_name != "linux" else _detect_linux_session_type()
    profile_key = _profile_key_for(os_name, session_type)
    info = PlatformInfo(
        os_name=os_name,
        session_type=session_type,
        profile_key=profile_key,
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
    """Опрашивает список экранов через уже созданный QGuiApplication.

    Требует, чтобы QGuiApplication (или QApplication) уже существовал.
    Возвращает пустой список, если Qt не импортирован или приложение не создано.
    """
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        logger.warning("PySide6 недоступен — опрос экранов пропущен.")
        return ()

    app = QGuiApplication.instance()
    if app is None:
        logger.warning("QGuiApplication не создан — опрос экранов пропущен.")
        return ()

    screens = []
    for screen in app.screens():
        geometry = screen.geometry()
        screens.append(
            ScreenInfo(
                name=screen.name(),
                device_pixel_ratio=screen.devicePixelRatio(),
                logical_dpi=screen.logicalDotsPerInch(),
                geometry=(
                    geometry.x(),
                    geometry.y(),
                    geometry.width(),
                    geometry.height(),
                ),
            )
        )
    return tuple(screens)


def has_mixed_dpi(screens: tuple[ScreenInfo, ...]) -> bool:
    """Возвращает True, если среди экранов есть разные devicePixelRatio."""
    ratios = {screen.device_pixel_ratio for screen in screens}
    return len(ratios) > 1


def _main() -> None:
    """Выводит в лог определённую платформу. Для ручной диагностики запуска."""
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    info = detect_platform()
    logger.info("Результат: %s", info)


if __name__ == "__main__":
    _main()
