"""Сбор сведений об экранах и предупреждение о смешанном DPI.

Вызывается после создания QApplication, когда экраны уже доступны.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from PySide6.QtGui import QGuiApplication

from system.facts import ScreenInfo, SystemFacts, has_mixed_dpi

logger = logging.getLogger(__name__)


def collect_screens() -> tuple[ScreenInfo, ...]:
    """Возвращает снимки экранов текущей Qt-сессии."""
    screens: list[ScreenInfo] = []
    for screen in QGuiApplication.screens():
        geometry = screen.geometry()
        screens.append(
            ScreenInfo(
                name=screen.name(),
                device_pixel_ratio=screen.devicePixelRatio(),
                logical_dpi=screen.logicalDotsPerInch(),
                geometry=(
                    geometry.x(),
                    geometry.y(),
                    geometry.width(),
                    geometry.height(),
                ),
            )
        )
    return tuple(screens)


def warn_mixed_dpi(facts: SystemFacts, profile: Mapping[str, Any]) -> None:
    """Предупреждает, если профиль просит это и экраны с разным devicePixelRatio."""
    if profile.get("warn_mixed_dpi", False) and has_mixed_dpi(facts.screens):
        logger.warning(
            "Экраны с разным devicePixelRatio: масштабирование может быть "
            "неравномерным."
        )
