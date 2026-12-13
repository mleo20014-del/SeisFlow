"""Сведения о системе, вычисляемые в памяти при старте процесса.

`SystemFacts` — контракт уровня 1 (ARCHITECT.md §5): `dataclass(frozen, slots)`.
Экраны и GPU в `/system` не зондируются: список экранов заполняет UI или VIEWER
после создания `QGuiApplication`, сведения о GPU — процесс воркера.
"""

from __future__ import annotations

import os
import platform as _platform_module
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScreenInfo:
    """Снимок одного экрана."""

    name: str
    device_pixel_ratio: float
    logical_dpi: float
    geometry: tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class GpuInfo:
    """Сведения об ускорителе; заполняет процесс, которому разрешено зондирование."""

    available: bool
    backend: str | None


@dataclass(frozen=True, slots=True)
class SystemFacts:
    """Сведения об ОС, сессии, CPU, экранах и GPU."""

    os_name: str
    session_type: str
    cpu_threads: int
    screens: tuple[ScreenInfo, ...] = ()
    gpu: GpuInfo | None = None

    @property
    def profile_key(self) -> str:
        """Ключ профиля HiDPI: `linux-<session>` для Linux, иначе имя ОС."""
        if self.os_name == "linux":
            return f"linux-{self.session_type}"
        return self.os_name


def _normalized_os(system: str) -> str:
    """Нормализованное имя ОС: linux, windows, macos или other."""
    lowered = system.lower()
    if lowered == "darwin":
        return "macos"
    if lowered == "windows":
        return "windows"
    if lowered == "linux":
        return "linux"
    return "other"


def _session_type(os_name: str, env: Mapping[str, str]) -> str:
    """Тип графической сессии: сначала XDG_SESSION_TYPE, затем переменные окружения."""
    if os_name != "linux":
        return "native"
    session = env.get("XDG_SESSION_TYPE", "").lower()
    if session == "wayland":
        return "wayland"
    if session == "x11":
        return "x11"
    if env.get("WAYLAND_DISPLAY"):
        return "wayland"
    if env.get("DISPLAY"):
        return "x11"
    return "unknown"


def collect_system_facts(env: Mapping[str, str] | None = None) -> SystemFacts:
    """Собирает сведения, доступные без Qt и GPU-фреймворков."""
    if env is None:
        env = os.environ
    os_name = _normalized_os(_platform_module.system())
    return SystemFacts(
        os_name=os_name,
        session_type=_session_type(os_name, env),
        cpu_threads=os.cpu_count() or 1,
    )


def has_mixed_dpi(screens: tuple[ScreenInfo, ...]) -> bool:
    """True, если среди экранов есть разные devicePixelRatio."""
    return len({screen.device_pixel_ratio for screen in screens}) > 1
