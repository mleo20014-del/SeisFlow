"""Загрузчик HiDPI: применяет профиль масштабирования к Qt.

Читает готовый контракт /config/sys/system.json (записанный перед запуском UI),
выбирает профиль HiDPI и применяет его к Qt.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS_PATH = Path("settings/ui/hidpi.json")
USER_SETTINGS_PATH = Path("user/ui/hidpi.json")
CONTRACT_PATH = Path("config/sys/system.json")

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
    """Сливает профили: пользовательский файл содержит только изменённые ключи."""
    default_profiles = default_data.get("profiles", {})
    user_profiles = user_data.get("profiles", {})
    merged_profiles = {
        key: {**default_profile, **user_profiles.get(key, {})}
        for key, default_profile in default_profiles.items()
    }
    merged_profiles.update({
        key: dict(user_profile)
        for key, user_profile in user_profiles.items()
        if key not in merged_profiles
    })
    default_profile_key = user_data.get(
        "default_profile", default_data.get("default_profile")
    )
    return {"profiles": merged_profiles, "default_profile": default_profile_key}


def load_hidpi_settings(
    default_path: Path = DEFAULT_SETTINGS_PATH, user_path: Path = USER_SETTINGS_PATH
) -> dict[str, Any]:
    """Загружает и сливает system.json по умолчанию и пользовательский."""
    default_data = _read_json(default_path)
    user_data = _read_json(user_path)
    return _merge_profiles(default_data, user_data)


def _load_contract() -> dict[str, Any]:
    """Читает system.json напрямую как файл (без импортов из system)."""
    return _read_json(CONTRACT_PATH)


def _select_profile(settings: dict[str, Any], profile_key: str) -> dict[str, Any]:
    """Выбирает профиль по ключу платформы, с резервом на default_profile."""
    profiles = settings.get("profiles", {})
    profile = profiles.get(profile_key)
    if profile is not None:
        return profile
    fallback_key = settings.get("default_profile")
    logger.warning(
        "Профиль %s не найден в hidpi.json, использую default_profile=%s.",
        profile_key,
        fallback_key,
    )
    return profiles.get(fallback_key, {})


def _apply_rounding_policy(policy_name: str) -> None:
    """Задаёт политику округления масштаба через QGuiApplication."""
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
    new_vars = {k: v for k, v in qt_env.items() if k not in os.environ}
    os.environ.update(new_vars)
    skipped = {k: v for k, v in qt_env.items() if k in os.environ and k not in new_vars}
    [logger.info("Задана переменная окружения Qt: %s=%s", kv[0], kv[1]) for kv in new_vars.items()]
    [logger.info(
            "Переменная %s уже задана в окружении (%s), профиль её не меняет.",
            kv[0], os.environ[kv[0]],
        ) for kv in skipped.items()]


def bootstrap_hidpi(
    default_path: Path = DEFAULT_SETTINGS_PATH, user_path: Path = USER_SETTINGS_PATH
) -> dict[str, Any]:
    """Выполняет весь загрузчик HiDPI. Вызывать после создания QApplication.

    Читает профиль из контракта /config/sys/system.json,
    выбирает профиль HiDPI и применяет его к Qt.
    """
    contract = _load_contract()
    os_info = contract.get("os", {})
    profile_key = os_info.get("name", "linux")

    settings = load_hidpi_settings(default_path, user_path)
    profile = _select_profile(settings, profile_key)

    _apply_rounding_policy(profile.get("rounding_policy", "pass_through"))
    _apply_qt_env(profile.get("qt_env", {}))

    return profile
