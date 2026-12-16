"""Проверки ThemeManager на строгой модели токенов."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QPalette

from system.paths import AppPaths
from system.settings import load_settings
from ui.theme.theme_manager import ThemeManager
from ui.theme.tokens import TokensSettings


def _tokens(tmp_path) -> TokensSettings:
    """Загружает реальную секцию ui/tokens."""
    return load_settings(
        "ui/tokens",
        TokensSettings,
        paths=AppPaths(data_root=tmp_path / "data", user_id="u"),
    )


@pytest.mark.ui
def test_palette_uses_panel_background(qgui_app, tmp_path) -> None:
    """Палитра использует цвет panelBackground активной темы."""
    tokens = _tokens(tmp_path)
    theme = ThemeManager(tokens)
    color = theme.palette().color(QPalette.ColorRole.Window)
    assert color.name().lower() == tokens.themes["dark"].panelBackground.lower()


@pytest.mark.ui
def test_set_theme_changes_palette(qgui_app, tmp_path) -> None:
    """Переключение темы меняет палитру."""
    tokens = _tokens(tmp_path)
    theme = ThemeManager(tokens)
    before = theme.palette().color(QPalette.ColorRole.Window)
    theme.set_theme("light")
    after = theme.palette().color(QPalette.ColorRole.Window)
    assert before != after


@pytest.mark.ui
def test_unknown_theme_is_ignored(qgui_app, tmp_path) -> None:
    """Неизвестная тема не меняет активную."""
    tokens = _tokens(tmp_path)
    theme = ThemeManager(tokens)
    theme.set_theme("nonexistent")
    assert theme.active == "dark"
