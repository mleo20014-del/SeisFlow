"""Выбор платформенного плагина Qt до создания QApplication.

Qt сам выбирает плагин (`wayland`, `xcb`, ...). На Linux приложение проверяет
доступность графической среды и при неработающем Wayland переключается на X11,
а при полном отсутствии дисплея не создаёт `QApplication`.
"""

from __future__ import annotations

import importlib.util
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from system.errors import SeisFlowError
from system.facts import SystemFacts

logger = logging.getLogger(__name__)

WAYLAND_PLUGIN = "libqwayland*.so"
XCB_PLUGIN = "libqxcb*.so"


@dataclass(frozen=True, slots=True)
class DisplayCheck:
    """Результат проверки графической среды."""

    available: bool
    forced_platform: str | None
    reason: str


class DisplayUnavailableError(SeisFlowError):
    """Графическая среда недоступна."""

    error_code = "DISPLAY_UNAVAILABLE"


def _default_plugin_dirs() -> list[Path]:
    """Стандартный каталог плагинов платформ PySide6."""
    spec = importlib.util.find_spec("PySide6")
    if spec is None:
        return []
    locations = spec.submodule_search_locations or []
    return [Path(location) / "Qt" / "plugins" / "platforms" for location in locations]


def _plugin_dirs(env: Mapping[str, str]) -> list[Path]:
    """Каталоги плагинов: переменная окружения и стандартный каталог."""
    dirs: list[Path] = []
    configured = env.get("QT_QPA_PLATFORM_PLUGIN_PATH")
    if configured:
        dirs.extend(Path(part) for part in configured.split(os.pathsep))
    dirs.extend(_default_plugin_dirs())
    return dirs


def _has_plugin(pattern: str, dirs: Sequence[Path]) -> bool:
    """True, если хотя бы в одном каталоге есть файл, подходящий под шаблон."""
    return any(
        match
        for dir_path in dirs
        if dir_path.is_dir()
        for match in dir_path.glob(pattern)
    )


def _socket_exists(env: Mapping[str, str]) -> bool:
    """True, если сокет Wayland из окружения существует."""
    display = env.get("WAYLAND_DISPLAY")
    if not display:
        return False
    if Path(display).is_absolute():
        return Path(display).is_socket()
    runtime = env.get("XDG_RUNTIME_DIR")
    if not runtime:
        return False
    return (Path(runtime) / display).is_socket()


def _wayland_ok(env: Mapping[str, str], plugin_dirs: Sequence[Path]) -> bool:
    """Wayland доступен: сокет есть и плагин присутствует."""
    return _socket_exists(env) and _has_plugin(WAYLAND_PLUGIN, plugin_dirs)


def _x11_ok(env: Mapping[str, str], plugin_dirs: Sequence[Path]) -> bool:
    """X11 доступен: задан DISPLAY и плагин xcb присутствует."""
    return bool(env.get("DISPLAY")) and _has_plugin(XCB_PLUGIN, plugin_dirs)


def check_display(
    os_name: str,
    env: Mapping[str, str],
    plugin_dirs: Sequence[Path] | None = None,
) -> DisplayCheck:
    """Проверяет доступность графической среды без создания QApplication."""
    if env.get("QT_QPA_PLATFORM"):
        return DisplayCheck(True, None, "QT_QPA_PLATFORM задана пользователем")
    if os_name != "linux":
        return DisplayCheck(True, None, "не Linux — Qt выбирает плагин сам")
    if plugin_dirs is None:
        plugin_dirs = _plugin_dirs(env)

    wayland_indicated = env.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(
        env.get("WAYLAND_DISPLAY")
    )

    if wayland_indicated:
        if _wayland_ok(env, plugin_dirs):
            return DisplayCheck(True, None, "Wayland доступен")
        if _x11_ok(env, plugin_dirs):
            return DisplayCheck(True, "xcb", "Wayland недоступен — переход на X11")
        return DisplayCheck(False, None, "нет ни Wayland, ни X11")

    if _x11_ok(env, plugin_dirs):
        return DisplayCheck(True, None, "X11 доступен")
    return DisplayCheck(False, None, "графическая среда не найдена")


def ensure_qt_platform(facts: SystemFacts) -> DisplayCheck:
    """Применяет решение к `os.environ` и пишет причину в лог."""
    env = os.environ
    result = check_display(facts.os_name, env)
    if result.forced_platform:
        os.environ["QT_QPA_PLATFORM"] = result.forced_platform
        logger.warning("Платформа Qt: %s", result.reason)
    else:
        logger.info("Платформа Qt: %s", result.reason)
    return result
