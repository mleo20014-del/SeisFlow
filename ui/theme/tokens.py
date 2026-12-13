"""Модели настроек темы (`settings/ui/tokens.json`).

Модели отделены от `ThemeManager`, чтобы их можно было валидировать без Qt.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class ThemeColors(BaseModel):
    """Цветовые токены одной темы."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sidebarBackground: HexColor
    editorBackground: HexColor
    panelBackground: HexColor
    tabBarBackground: HexColor
    inputBackground: HexColor
    statusBarBackground: HexColor
    border: HexColor
    accent: HexColor
    accentHover: HexColor
    textPrimary: HexColor
    textSecondary: HexColor
    textActive: HexColor


class CommonTokens(BaseModel):
    """Общие токены размеров, шрифтов и отступов."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fontMain: str
    fontMono: str
    fontSizeSmall: int
    fontSizeNormal: int
    fontSizeLarge: int
    paddingSmall: int
    paddingMedium: int
    radius: int
    tabHeight: int
    tableRowHeight: int
    statusBarHeight: int
    separatorWidth: int
    menuBarHeight: int
    activityBarWidth: int
    activityBarIconSize: int
    rightPanelDefaultWidth: int
    rightPanelMinWidth: int
    bottomPanelDefaultHeight: int
    bottomPanelMinHeight: int
    canvasMinWidth: int
    canvasMinHeight: int
    windowDefaultWidth: int
    windowDefaultHeight: int
    windowMinWidth: int
    windowMinHeight: int
    menuItemPaddingHorizontal: int
    menuItemPaddingTop: int
    menuItemPaddingBottom: int
    rightColumnManagerRatio: float


class TokensSettings(BaseModel):
    """Настройки токенов темы."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal[1]
    themes: dict[str, ThemeColors]
    common: CommonTokens

    @model_validator(mode="after")
    def _require_dark_theme(self) -> TokensSettings:
        """Тема `dark` обязана существовать: её приложение использует по умолчанию."""
        if "dark" not in self.themes:
            raise ValueError("в настройках темы нет темы 'dark'")
        return self
