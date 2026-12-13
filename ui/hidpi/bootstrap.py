"""Загрузчик HiDPI: применяет профиль масштабирования к Qt.

Профиль выбирается по системному контракту /config/sys/system.json:
для Linux ключ учитывает сессию (linux-wayland / linux-x11), для Windows и macOS —
только ОС.
Если профиля для текущей платформы нет, ничего не применяется и пишется предупреждение.
Подстановки default_profile нет намеренно: молчаливый fallback маскировал бы
отсутствие профиля.

Вызывается ДО создания QApplication (SKILL.md 10.9).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "settings" / "ui" / "hidpi.json"
USER_SETTINGS_PATH = PROJECT_ROOT / "users" / "ui" / "hidpi.json"
CONTRACT_PATH = PROJECT_ROOT / "config" / "sys" / "system.json"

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


def profile_key(contract: dict[str, Any]) -> str | None:
    """Ключ профиля по контракту системы. None, если ОС или сессия неизвестны."""
    os_info = contract.get("os", {})
    os_name = os_info.get("name")
    session = os_info.get("session")
    if not os_name:
        logger.warning(
            "В системном контракте нет сведений об ОС. Профиль HiDPI не выбран."
        )
        return None
    if os_name == "linux":
        if session not in ("wayland", "x11"):
            logger.warning(
                "В системном контракте неизвестна графическая сессия (%s). "
                "Профиль HiDPI не выбран.",
                session,
            )
            return None
        return f"linux-{session}"
    return os_name


def _select_profile(settings: dict[str, Any], key: str | None) -> dict[str, Any]:
    """Возвращает профиль по ключу. Пустой профиль, если ключа нет."""
    if key is None:
        return {}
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


def _apply_qt_env(qt_env: dict[str, str]) -> None:
    """Задаёт переменные окружения Qt, не перезаписывая уже заданные пользователем."""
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
    default_path: Path = DEFAULT_SETTINGS_PATH,
    user_path: Path = USER_SETTINGS_PATH,
    contract_path: Path = CONTRACT_PATH,
) -> dict[str, Any]:
    """Применяет профиль HiDPI по системному контракту. Вызывать до QApplication."""
    contract = _read_json(contract_path)
    if not contract:
        logger.warning(
            "Системный контракт %s недоступен. Профиль HiDPI не применяется.",
            contract_path,
        )
        return {}
    key = profile_key(contract)
    settings = load_hidpi_settings(default_path, user_path)
    profile = _select_profile(settings, key)
    if not profile:
        return {}
    _apply_rounding_policy(profile.get("rounding_policy", "pass_through"))
    _apply_qt_env(profile.get("qt_env", {}))
    logger.info("Профиль HiDPI применён: %s", key)
    return profile
