"""Проверки SystemFacts: нормализация ОС и сессии, профиль, смешанный DPI."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from system.facts import (
    ScreenInfo,
    SystemFacts,
    collect_system_facts,
    has_mixed_dpi,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def fake_platform(monkeypatch: pytest.MonkeyPatch):
    """Подменяет `platform.system` на заданное имя ОС."""

    def _set(system: str) -> None:
        monkeypatch.setattr(
            "system.facts._platform_module", SimpleNamespace(system=lambda: system)
        )

    return _set


def test_linux_wayland_session(fake_platform) -> None:
    fake_platform("Linux")
    facts = collect_system_facts({"XDG_SESSION_TYPE": "wayland"})
    assert facts.os_name == "linux"
    assert facts.session_type == "wayland"


def test_wayland_by_env_variable(fake_platform) -> None:
    fake_platform("Linux")
    assert collect_system_facts({"WAYLAND_DISPLAY": "wayland-0"}).session_type == (
        "wayland"
    )


def test_linux_x11_session(fake_platform) -> None:
    fake_platform("Linux")
    facts = collect_system_facts({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})
    assert facts.session_type == "x11"


def test_linux_unknown_session(fake_platform) -> None:
    fake_platform("Linux")
    assert collect_system_facts({}).session_type == "unknown"


def test_macos_and_windows_are_native(fake_platform) -> None:
    fake_platform("Darwin")
    assert collect_system_facts({}).os_name == "macos"
    assert collect_system_facts({}).session_type == "native"

    fake_platform("Windows")
    assert collect_system_facts({}).os_name == "windows"
    assert collect_system_facts({}).session_type == "native"


def test_unsupported_os_is_other(fake_platform) -> None:
    fake_platform("FreeBSD")
    facts = collect_system_facts({})
    assert facts.os_name == "other"
    assert facts.session_type == "native"


def test_cpu_threads_positive(fake_platform) -> None:
    fake_platform("Linux")
    assert collect_system_facts({}).cpu_threads >= 1


def test_facts_are_frozen_and_slotted(fake_platform) -> None:
    fake_platform("Linux")
    facts = collect_system_facts({})
    with pytest.raises(FrozenInstanceError):
        facts.os_name = "windows"  # type: ignore[misc]
    assert not hasattr(facts, "__dict__")


def test_default_screens_and_gpu_are_empty(fake_platform) -> None:
    fake_platform("Linux")
    facts = collect_system_facts({})
    assert facts.screens == ()
    assert facts.gpu is None


def test_profile_key() -> None:
    linux = SystemFacts(os_name="linux", session_type="wayland", cpu_threads=1)
    assert linux.profile_key == "linux-wayland"
    macos = SystemFacts(os_name="macos", session_type="native", cpu_threads=1)
    assert macos.profile_key == "macos"


def test_has_mixed_dpi() -> None:
    one = (ScreenInfo("a", 1.0, 96.0, (0, 0, 100, 100)),)
    two = (
        ScreenInfo("a", 1.0, 96.0, (0, 0, 100, 100)),
        ScreenInfo("b", 2.0, 96.0, (100, 0, 100, 100)),
    )
    assert has_mixed_dpi(()) is False
    assert has_mixed_dpi(one) is False
    assert has_mixed_dpi(two) is True
