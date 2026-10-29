"""Тесты tests/ui/test_hidpi_bootstrap.py: слияние hidpi.json и проба платформы.

Offscreen-режим задаётся в tests/ui/conftest.py.
"""

from __future__ import annotations

import json
from pathlib import Path

from ui.hidpi.bootstrap import _merge_profiles, _select_profile, load_hidpi_settings
from ui.hidpi.platform_probe import PlatformInfo, ScreenInfo, has_mixed_dpi


def _write_json(path: Path, data: dict) -> None:
    """Пишет JSON-файл с данными профилей для теста."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_merge_profiles_user_wins_on_changed_keys() -> None:
    """Пользовательский ключ профиля выигрывает, остальные ключи берутся из default."""
    default_data = {
        "profiles": {
            "linux-x11": {
                "rounding_policy": "pass_through",
                "qt_env": {},
                "warn_mixed_dpi": True,
            }
        },
        "default_profile": "linux-x11",
    }
    user_data = {"profiles": {"linux-x11": {"warn_mixed_dpi": False}}}

    merged = _merge_profiles(default_data, user_data)

    assert merged["profiles"]["linux-x11"]["warn_mixed_dpi"] is False
    assert merged["profiles"]["linux-x11"]["rounding_policy"] == "pass_through"
    assert merged["default_profile"] == "linux-x11"


def test_merge_profiles_without_user_file_keeps_defaults() -> None:
    """Без пользовательского файла результат равен значениям по умолчанию."""
    default_data = {
        "profiles": {"windows": {"rounding_policy": "pass_through"}},
        "default_profile": "windows",
    }

    merged = _merge_profiles(default_data, {})

    assert merged["profiles"]["windows"]["rounding_policy"] == "pass_through"
    assert merged["default_profile"] == "windows"


def test_load_hidpi_settings_merges_files(tmp_path: Path) -> None:
    """load_hidpi_settings читает и сливает default- и user-файлы с диска."""
    default_path = tmp_path / "settings" / "hidpi.json"
    user_path = tmp_path / "user" / "hidpi.json"
    _write_json(
        default_path,
        {
            "profiles": {"linux-x11": {"warn_mixed_dpi": True}},
            "default_profile": "linux-x11",
        },
    )
    _write_json(user_path, {"profiles": {"linux-x11": {"warn_mixed_dpi": False}}})

    settings = load_hidpi_settings(default_path, user_path)

    assert settings["profiles"]["linux-x11"]["warn_mixed_dpi"] is False


def test_load_hidpi_settings_missing_user_file_is_not_an_error(tmp_path: Path) -> None:
    """Отсутствующий пользовательский файл не ломает загрузку, берутся значения по умолчанию."""
    default_path = tmp_path / "settings" / "hidpi.json"
    user_path = tmp_path / "user" / "hidpi.json"  # не создаём этот файл
    _write_json(
        default_path,
        {
            "profiles": {"macos": {"rounding_policy": "pass_through"}},
            "default_profile": "macos",
        },
    )

    settings = load_hidpi_settings(default_path, user_path)

    assert settings["profiles"]["macos"]["rounding_policy"] == "pass_through"


def test_select_profile_falls_back_to_default_when_key_missing() -> None:
    """Если профиль платформы не найден, выбирается default_profile с предупреждением."""
    settings = {
        "profiles": {"windows": {"rounding_policy": "pass_through"}},
        "default_profile": "windows",
    }
    platform_info = PlatformInfo(
        os_name="linux", session_type="x11", profile_key="linux-x11", screens=()
    )

    profile = _select_profile(settings, platform_info)

    assert profile == {"rounding_policy": "pass_through"}


def test_has_mixed_dpi_true_for_different_ratios() -> None:
    """has_mixed_dpi возвращает True, если devicePixelRatio экранов различается."""
    screens = (
        ScreenInfo(
            name="A",
            device_pixel_ratio=1.0,
            logical_dpi=96.0,
            geometry=(0, 0, 1920, 1080),
        ),
        ScreenInfo(
            name="B",
            device_pixel_ratio=2.0,
            logical_dpi=192.0,
            geometry=(1920, 0, 3840, 2160),
        ),
    )

    assert has_mixed_dpi(screens) is True


def test_has_mixed_dpi_false_for_single_screen() -> None:
    """has_mixed_dpi возвращает False для одного экрана или одинаковых коэффициентов."""
    screens = (
        ScreenInfo(
            name="A",
            device_pixel_ratio=1.0,
            logical_dpi=96.0,
            geometry=(0, 0, 1920, 1080),
        ),
    )

    assert has_mixed_dpi(screens) is False
