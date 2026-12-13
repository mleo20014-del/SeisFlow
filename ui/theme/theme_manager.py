"""ThemeManager: единственный владелец токенов и активной темы (UI-style)."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QPalette

from ui.theme.tokens import ThemeColors, TokensSettings

logger = logging.getLogger(__name__)


class ThemeManager(QObject):
    """Хранит токены и активную тему, испускает themeChanged при переключении."""

    themeChanged = Signal(str)

    def __init__(self, tokens: TokensSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._active = "dark"

    def _theme_colors(self) -> ThemeColors:
        """Цвета активной темы."""
        return self._tokens.themes[self._active]

    @property
    def theme_names(self) -> list[str]:
        """Имена доступных тем."""
        return list(self._tokens.themes)

    @property
    def active(self) -> str:
        """Имя активной темы."""
        return self._active

    def set_theme(self, name: str) -> None:
        """Переключает тему и испускает themeChanged. Неизвестное имя игнорируется."""
        if name not in self._tokens.themes:
            logger.warning("Тема %s не найдена.", name)
            return
        if name == self._active:
            return
        self._active = name
        self.themeChanged.emit(name)

    def color(self, token: str) -> QColor:
        """Цвет токена активной темы."""
        return QColor(getattr(self._theme_colors(), token))

    def value(self, token: str) -> Any:
        """Значение токена из блока common (размеры, шрифты)."""
        return getattr(self._tokens.common, token)

    def palette(self) -> QPalette:
        """QPalette, собранная из цветов активной темы."""
        palette = QPalette()
        roles = {
            QPalette.ColorRole.Window: "panelBackground",
            QPalette.ColorRole.Base: "editorBackground",
            QPalette.ColorRole.AlternateBase: "tabBarBackground",
            QPalette.ColorRole.Text: "textPrimary",
            QPalette.ColorRole.WindowText: "textPrimary",
            QPalette.ColorRole.Button: "tabBarBackground",
            QPalette.ColorRole.ButtonText: "textPrimary",
            QPalette.ColorRole.Highlight: "accent",
            QPalette.ColorRole.HighlightedText: "textActive",
            QPalette.ColorRole.Mid: "border",
            QPalette.ColorRole.PlaceholderText: "textSecondary",
        }
        for role, token in roles.items():
            palette.setColor(role, self.color(token))
        return palette
