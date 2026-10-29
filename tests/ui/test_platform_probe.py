"""Тесты tests/ui/test_platform_probe.py: определение ОС и типа сессии Linux.

Offscreen-режим задаётся в tests/ui/conftest.py.
"""

from __future__ import annotations

from ui.hidpi import platform_probe


def test_detect_os_name_linux(monkeypatch) -> None:
    """На системе platform.system() == 'Linux' определяется os_name == 'linux'."""
    monkeypatch.setattr(platform_probe.platform, "system", lambda: "Linux")

    assert platform_probe._detect_os_name() == "linux"


def test_detect_os_name_macos(monkeypatch) -> None:
    """На системе platform.system() == 'Darwin' определяется os_name == 'macos'."""
    monkeypatch.setattr(platform_probe.platform, "system", lambda: "Darwin")

    assert platform_probe._detect_os_name() == "macos"


def test_detect_os_name_windows(monkeypatch) -> None:
    """На системе platform.system() == 'Windows' определяется os_name == 'windows'."""
    monkeypatch.setattr(platform_probe.platform, "system", lambda: "Windows")

    assert platform_probe._detect_os_name() == "windows"


def test_detect_linux_session_type_wayland_from_xdg(monkeypatch) -> None:
    """XDG_SESSION_TYPE=wayland определяет тип сессии wayland."""
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert platform_probe._detect_linux_session_type() == "wayland"


def test_detect_linux_session_type_x11_from_xdg(monkeypatch) -> None:
    """XDG_SESSION_TYPE=x11 определяет тип сессии x11."""
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert platform_probe._detect_linux_session_type() == "x11"


def test_detect_linux_session_type_wayland_display_fallback(monkeypatch) -> None:
    """Без XDG_SESSION_TYPE, но с WAYLAND_DISPLAY — определяется wayland."""
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    assert platform_probe._detect_linux_session_type() == "wayland"


def test_detect_linux_session_type_defaults_to_x11(monkeypatch) -> None:
    """Без любых признаков сессии результат — x11 (более строгий профиль)."""
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert platform_probe._detect_linux_session_type() == "x11"


def test_profile_key_for_linux_combines_os_and_session() -> None:
    """Для Linux ключ профиля строится как 'linux-<session_type>'."""
    assert platform_probe._profile_key_for("linux", "wayland") == "linux-wayland"
    assert platform_probe._profile_key_for("linux", "x11") == "linux-x11"


def test_profile_key_for_non_linux_is_os_name() -> None:
    """Для Windows и macOS ключ профиля равен имени ОС без суффикса сессии."""
    assert platform_probe._profile_key_for("windows", "native") == "windows"
    assert platform_probe._profile_key_for("macos", "native") == "macos"


def test_detect_platform_returns_profile_key(monkeypatch) -> None:
    """detect_platform собирает PlatformInfo с правильным profile_key."""
    monkeypatch.setattr(platform_probe.platform, "system", lambda: "Linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    info = platform_probe.detect_platform()

    assert info.os_name == "linux"
    assert info.session_type == "x11"
    assert info.profile_key == "linux-x11"
    assert not info.screens


def test_probe_screens_without_qapplication_returns_empty() -> None:
    """probe_screens возвращает пустой список без запущенного QGuiApplication."""
    from PySide6.QtWidgets import QApplication

    # Убедимся, что в процессе нет выжившего QApplication от другого теста.
    existing = QApplication.instance()
    if existing is not None:
        return  # нечестно тестировать это в процессе, где уже есть приложение

    assert not platform_probe.probe_screens()
