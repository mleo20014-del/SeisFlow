"""Загрузчик HiDPI: выполняется до создания QApplication/QGuiApplication.

Задача модуля — задать переменные окружения Qt и политику масштабирования
на основе профиля платформы, пока Qt ещё не инициализирован. После этого
Qt сам применяет масштаб каждого экрана (кроме X11, где масштаб общий
для сессии — см. SKILL.md раздел 10.9).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from ui.hidpi.platform_probe import PlatformInfo, detect_platform

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS_PATH = Path("settings/ui/hidpi.json")
USER_SETTINGS_PATH = Path("user/ui/hidpi.json")

# Соответствие строкового ключа из hidpi.json и enum Qt.
_ROUNDING_POLICY_NAMES = {
    "pass_through": "PassThrough",
    "round": "Round",
    "ceil": "Ceil",
    "floor": "Floor",
}


def _read_json(path: Path) -> dict[str, Any]:
    """Читает JSON-файл. Возвращает пустой словарь, если файла нет или он повреждён."""
    if not path.is_file():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError, OSError:
        logger.exception("Не удалось прочитать %s. Файл игнорируется.", path)
        return {}


def _merge_profiles(
    default_data: dict[str, Any], user_data: dict[str, Any]
) -> dict[str, Any]:
    """Сливает профили: пользовательский файл содержит только изменённые ключи.

    Правило совпадает с tokens.json (SKILL.md раздел 10.3): пользовательское
    значение каждого ключа профиля выигрывает, остальные ключи берутся
    из значений по умолчанию.
    """
    merged_profiles: dict[str, Any] = {}
    default_profiles = default_data.get("profiles", {})
    user_profiles = user_data.get("profiles", {})
    for key, default_profile in default_profiles.items():
        merged = dict(default_profile)
        merged.update(user_profiles.get(key, {}))
        merged_profiles[key] = merged
    # Пользователь может добавить профиль, которого нет в default (на будущее).
    for key, user_profile in user_profiles.items():
        if key not in merged_profiles:
            merged_profiles[key] = dict(user_profile)
    default_profile_key = user_data.get(
        "default_profile", default_data.get("default_profile")
    )
    return {"profiles": merged_profiles, "default_profile": default_profile_key}


def load_hidpi_settings(
    default_path: Path = DEFAULT_SETTINGS_PATH, user_path: Path = USER_SETTINGS_PATH
) -> dict[str, Any]:
    """Загружает и сливает hidpi.json по умолчанию и пользовательский."""
    default_data = _read_json(default_path)
    user_data = _read_json(user_path)
    return _merge_profiles(default_data, user_data)


def _select_profile(
    settings: dict[str, Any], platform_info: PlatformInfo
) -> dict[str, Any]:
    """Выбирает профиль по ключу платформы, с резервом на default_profile."""
    profiles = settings.get("profiles", {})
    profile = profiles.get(platform_info.profile_key)
    if profile is not None:
        return profile
    fallback_key = settings.get("default_profile")
    logger.warning(
        "Профиль %s не найден в hidpi.json, использую default_profile=%s.",
        platform_info.profile_key,
        fallback_key,
    )
    return profiles.get(fallback_key, {})


def _apply_rounding_policy(policy_name: str) -> None:
    """Задаёт политику округления масштаба через QGuiApplication (до его создания)."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        logger.warning("PySide6 недоступен — политика округления не задана.")
        return

    enum_name = _ROUNDING_POLICY_NAMES.get(policy_name, "PassThrough")
    policy = getattr(Qt.HighDpiScaleFactorRoundingPolicy, enum_name, None)
    if policy is None:
        logger.warning("Неизвестная политика округления: %s", policy_name)
        return
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(policy)


def _apply_qt_env(qt_env: dict[str, str]) -> None:
    """Задаёт переменные окружения Qt. Не перезаписывает уже заданные пользователем."""
    for key, value in qt_env.items():
        if key in os.environ:
            logger.info(
                "Переменная %s уже задана в окружении (%s), профиль её не меняет.",
                key,
                os.environ[key],
            )
            continue
        os.environ[key] = value
        logger.info("Задана переменная окружения Qt: %s=%s", key, value)


def bootstrap_hidpi(
    default_path: Path = DEFAULT_SETTINGS_PATH, user_path: Path = USER_SETTINGS_PATH
) -> tuple[PlatformInfo, dict[str, Any]]:
    """Выполняет весь загрузчик HiDPI. Вызывать до создания QApplication.

    Возвращает определённую платформу и выбранный профиль, чтобы вызывающий код
    (main_window) мог решить, нужно ли показать предупреждение о смешанном DPI
    после создания QGuiApplication (список экранов доступен только после этого).
    """
    platform_info = detect_platform()
    settings = load_hidpi_settings(default_path, user_path)
    profile = _select_profile(settings, platform_info)

    _apply_rounding_policy(profile.get("rounding_policy", "pass_through"))
    _apply_qt_env(profile.get("qt_env", {}))

    return platform_info, profile
