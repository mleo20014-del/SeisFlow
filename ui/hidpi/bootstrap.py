"""Загрузчик HiDPI: применяет профиль масштабирования к Qt.

Профиль выбирается по `SystemFacts`: ключ `linux-<session>` для Linux, имя ОС
для Windows и macOS. Если профиля для текущей платформы нет, ничего не
применяется и пишется предупреждение. Подстановки default_profile нет намеренно:
молчаливый fallback маскировал бы отсутствие профиля.

Вызывается ДО создания QApplication. Чтение и слияние JSON остаются в этом
модуле до перехода на единый загрузчик настроек (Issue 0.1.2.2).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from system.facts import SystemFacts

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "settings" / "ui" / "hidpi.json"
USER_SETTINGS_PATH = PROJECT_ROOT / "users" / "ui" / "hidpi.json"

# Соответствие строкового ключа из hidpi.json и enum Qt.
_ROUNDING_POLICY_NAMES = {
    "pass_through": "PassThrough",
    "round": "Round",
    "ceil": "Ceil",
    "floor": "Floor",
}


def _read_json(path: Path | str) -> dict[str, Any]:
    """Читает JSON-файл. Возвращает пустой словарь, если файла нет или он повреждён."""
    path = Path(path)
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
    merged = {
        key: {**profile, **user_profiles.get(key, {})}
        for key, profile in default_profiles.items()
    }
    for key, profile in user_profiles.items():
        merged.setdefault(key, dict(profile))
    return merged


def load_hidpi_settings(
    default_path: Path | str = DEFAULT_SETTINGS_PATH,
    user_path: Path | str = USER_SETTINGS_PATH,
) -> dict[str, Any]:
    """Загружает и сливает hidpi.json по умолчанию и пользовательский."""
    return {
        "profiles": _merge_profiles(_read_json(default_path), _read_json(user_path))
    }


def _select_profile(settings: dict[str, Any], key: str) -> dict[str, Any]:
    """Возвращает профиль по ключу. Пустой профиль, если ключа нет."""
    profile = settings.get("profiles", {}).get(key)
    if profile is None:
        logger.warning(
            "Профиль %s не найден в hidpi.json. Настройки HiDPI не применяются.", key
        )
        return {}
    return profile


def _apply_rounding_policy(policy_name: str) -> None:
    """Задаёт политику округления масштаба. Вызывать до создания QApplication."""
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


def bootstrap_hidpi(
    facts: SystemFacts,
    default_path: Path = DEFAULT_SETTINGS_PATH,
    user_path: Path = USER_SETTINGS_PATH,
) -> dict[str, Any]:
    """Применяет профиль HiDPI по `SystemFacts`. Вызывать до QApplication."""
    key = facts.profile_key
    settings = load_hidpi_settings(default_path, user_path)
    profile = _select_profile(settings, key)
    if not profile:
        return {}
    _apply_rounding_policy(profile.get("rounding_policy", "pass_through"))
    logger.info("Профиль HiDPI применён: %s", key)
    return profile
