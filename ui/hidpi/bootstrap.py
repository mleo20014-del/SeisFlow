"""Загрузчик HiDPI: применяет профиль масштабирования к Qt.

Профиль выбирается по `SystemFacts`: ключ `linux-<session>` для Linux, имя ОС
для Windows и macOS. Настройки читаются единым загрузчиком `system.settings`.

Вызывается ДО создания QApplication.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict

from system.facts import SystemFacts

logger = logging.getLogger(__name__)

# Соответствие строкового ключа из hidpi.json и enum Qt.
_ROUNDING_POLICY_NAMES = {
    "pass_through": "PassThrough",
    "round": "Round",
    "ceil": "Ceil",
    "floor": "Floor",
}

RoundingPolicy = Literal["pass_through", "round", "ceil", "floor"]


class HidpiProfile(BaseModel):
    """Профиль HiDPI для одной платформы."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rounding_policy: RoundingPolicy = "pass_through"
    warn_mixed_dpi: bool = False


class HidpiSettings(BaseModel):
    """Настройки HiDPI: профили по ключу платформы."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["1.0"]
    profiles: dict[str, HidpiProfile]


def _apply_rounding_policy(policy_name: RoundingPolicy) -> None:
    """Задаёт политику округления масштаба. Вызывать до создания QApplication."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        logger.warning("PySide6 недоступен — политика округления не задана.")
        return

    enum_name = _ROUNDING_POLICY_NAMES[policy_name]
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        getattr(Qt.HighDpiScaleFactorRoundingPolicy, enum_name)
    )


def bootstrap_hidpi(facts: SystemFacts, settings: HidpiSettings) -> HidpiProfile | None:
    """Применяет профиль HiDPI по `SystemFacts`. Вызывать до QApplication."""
    profile = settings.profiles.get(facts.profile_key)
    if profile is None:
        logger.warning(
            "Профиль %s не найден в настройках HiDPI. Настройки не применяются.",
            facts.profile_key,
        )
        return None
    _apply_rounding_policy(profile.rounding_policy)
    logger.info("Профиль HiDPI применён: %s", facts.profile_key)
    return profile
