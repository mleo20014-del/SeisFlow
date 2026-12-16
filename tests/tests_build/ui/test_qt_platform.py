"""Проверки выбора платформы Qt до создания QApplication.

`check_display` — чистая функция от имени ОС, окружения и каталогов плагинов,
поэтому матрица решений Linux проверяется на любой ОС CI. Наличие сокета
Wayland подменяется через `Path.is_socket`: реальный `AF_UNIX`-сокет на
Windows недоступен, а логика зависит только от ответа этой проверки.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from system.facts import SystemFacts
from ui.qt_platform import _plugin_dirs, check_display, ensure_qt_platform

pytestmark = pytest.mark.unit


def _facts(os_name: str = "linux", session: str = "wayland") -> SystemFacts:
    return SystemFacts(os_name=os_name, session_type=session, cpu_threads=1)


def _plugins(tmp_path: Path, *, wayland: bool = True, xcb: bool = True) -> list[Path]:
    directory = tmp_path / "platforms"
    directory.mkdir()
    if wayland:
        (directory / "libqwayland.so").touch()
    if xcb:
        (directory / "libqxcb.so").touch()
    return [directory]


@pytest.fixture
def wayland_socket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Путь, который `check_display` считает существующим сокетом Wayland."""
    path = tmp_path / "runtime" / "w0"
    real_is_socket = Path.is_socket

    def fake_is_socket(self: Path) -> bool:
        return self == path or real_is_socket(self)

    monkeypatch.setattr(Path, "is_socket", fake_is_socket)
    yield path


def test_user_env_is_respected(tmp_path: Path) -> None:
    result = check_display(
        "linux", {"QT_QPA_PLATFORM": "offscreen"}, _plugins(tmp_path)
    )
    assert result.available is True
    assert result.forced_platform is None


def test_wayland_available(tmp_path: Path, wayland_socket: Path) -> None:
    result = check_display(
        "linux", {"WAYLAND_DISPLAY": str(wayland_socket)}, _plugins(tmp_path)
    )
    assert result.available is True
    assert result.forced_platform is None


def test_wayland_relative_socket_with_runtime_dir(
    tmp_path: Path, wayland_socket: Path
) -> None:
    env = {"WAYLAND_DISPLAY": "w0", "XDG_RUNTIME_DIR": str(wayland_socket.parent)}
    result = check_display("linux", env, _plugins(tmp_path))
    assert result.available is True
    assert result.forced_platform is None


def test_wayland_without_socket_falls_back_to_x11(tmp_path: Path) -> None:
    env = {"WAYLAND_DISPLAY": "w0", "DISPLAY": ":0"}
    result = check_display("linux", env, _plugins(tmp_path))
    assert result.available is True
    assert result.forced_platform == "xcb"


def test_wayland_without_plugin_falls_back_to_x11(
    tmp_path: Path, wayland_socket: Path
) -> None:
    env = {"WAYLAND_DISPLAY": str(wayland_socket), "DISPLAY": ":0"}
    result = check_display("linux", env, _plugins(tmp_path, wayland=False))
    assert result.available is True
    assert result.forced_platform == "xcb"


def test_wayland_indicated_but_nothing_available() -> None:
    result = check_display("linux", {"WAYLAND_DISPLAY": "w0"}, [])
    assert result.available is False
    assert result.forced_platform is None


def test_only_x11_available(tmp_path: Path) -> None:
    env = {"DISPLAY": ":0"}
    result = check_display("linux", env, _plugins(tmp_path))
    assert result.available is True
    assert result.forced_platform is None


def test_no_display_is_unavailable(tmp_path: Path) -> None:
    result = check_display("linux", {}, _plugins(tmp_path))
    assert result.available is False
    assert result.forced_platform is None


def test_non_linux_is_available_without_checks() -> None:
    result = check_display("windows", {"DISPLAY": ":0"}, [])
    assert result.available is True
    assert result.forced_platform is None


def test_plugin_dirs_include_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = tmp_path / "override-platforms"
    override.mkdir()
    monkeypatch.setenv("QT_QPA_PLATFORM_PLUGIN_PATH", str(override))
    assert override in _plugin_dirs(os.environ)


def test_ensure_qt_platform_respects_user_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    result = ensure_qt_platform(_facts())
    assert result.forced_platform is None
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"


def test_ensure_qt_platform_forces_xcb_on_wayland_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Решение применяется к окружению; плагины — детерминированный каталог.

    Реальный каталог PySide6 на Windows/macOS не содержит `libq*.so`, поэтому
    стандартные каталоги подменяются, а не берутся из установки.
    """
    plugins = _plugins(tmp_path)
    monkeypatch.setattr("ui.qt_platform._default_plugin_dirs", lambda: plugins)
    monkeypatch.delenv("QT_QPA_PLATFORM_PLUGIN_PATH", raising=False)
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "w0")
    monkeypatch.setenv("DISPLAY", ":0")
    result = ensure_qt_platform(_facts())
    assert result.forced_platform == "xcb"
    assert os.environ["QT_QPA_PLATFORM"] == "xcb"
