"""ThemeManager: единственный владелец токенов и активной темы (SKILL.md раздел 10.4)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QPalette

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TOKENS_PATH = ROOT / "settings" / "ui" / "tokens.json"
USER_TOKENS_PATH = ROOT / "user" / "ui" / "tokens.json"


def _read_json(path: Path) -> dict[str, Any]:
    """Читает JSON. Отсутствующий или повреждённый файл даёт пустой словарь."""
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError, OSError:
        logger.exception("Не удалось прочитать %s. Файл игнорируется.", path)
        return {}


def merge_tokens(defaults: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    """Сливает токены: пользовательские ключи выигрывают, остальные берутся по умолчанию."""
    merged = {"themes": {}, "common": dict(defaults.get("common", {}))}
    for name, colors in defaults.get("themes", {}).items():
        merged["themes"][name] = dict(colors)
    for name, colors in user.get("themes", {}).items():
        merged["themes"].setdefault(name, {}).update(colors)
    merged["common"].update(user.get("common", {}))
    return merged


class ThemeManager(QObject):
    """Хранит токены и активную тему, испускает themeChanged при переключении."""

    themeChanged = Signal(str)

    def __init__(
        self,
        defaults_path: Path = DEFAULT_TOKENS_PATH,
        user_path: Path = USER_TOKENS_PATH,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = merge_tokens(_read_json(defaults_path), _read_json(user_path))
        self._active = "dark"
        self._check_theme_keys()

    def _check_theme_keys(self) -> None:
        """Все темы должны иметь одинаковый набор цветовых ключей (SKILL.md 10.3)."""
        key_sets = [set(colors) for colors in self._tokens["themes"].values()]
        if key_sets and any(keys != key_sets[0] for keys in key_sets):
            logger.warning("Наборы цветовых токенов тем не совпадают.")

    @property
    def theme_names(self) -> list[str]:
        """Имена доступных тем."""
        return list(self._tokens["themes"])

    @property
    def active(self) -> str:
        """Имя активной темы."""
        return self._active

    def set_theme(self, name: str) -> None:
        """Переключает тему и испускает themeChanged. Неизвестное имя игнорируется."""
        if name not in self._tokens["themes"]:
            logger.warning("Тема %s не найдена.", name)
            return
        if name == self._active:
            return
        self._active = name
        self.themeChanged.emit(name)

    def color(self, token: str) -> QColor:
        """Цвет токена активной темы."""
        return QColor(self._tokens["themes"][self._active][token])

    def value(self, token: str) -> Any:
        """Значение токена из блока common (размеры, шрифты)."""
        return self._tokens["common"][token]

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
