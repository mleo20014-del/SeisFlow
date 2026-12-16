"""SVG-иконки, перекрашиваемые токеном темы.

Хранит пути к SVG-спрайтам, функции загрузки иконок из спрайтов по id,
а также устаревшие заглушки полосы активности (ACTIVITY_SVG) для обратной
совместимости.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Директория с иконками (все файлы остаются здесь).
ICON_DIR = Path(__file__).resolve().parent

# Пути к спрайтам.
SYSTEM_SPRITE = ICON_DIR / "icon_set_system.svg"
PLUGIN_SPRITE = ICON_DIR / "icon_set_plugins.svg"

# Имена иконок QtAds, которые перекрашиваются текущей темой.
ICON_NAMES = (
    "CloseIcon",
    "UndockIcon",
    "MenuIcon",
    "MinimizeIcon",
    "TabCloseIcon",
)

# Системные иконки (меньше, 16x16) — id символов в SYSTEM_SPRITE.
SYSTEM_ICON_IDS = (
    "icon-add",
    "icon-close",
    "icon-collapse-win",
    "icon-detach-win",
    "icon-fullsize-win",
    "icon-filter",
)

# Плагинные иконки (больше, 24x24) — id символов в PLUGIN_SPRITE.
PLUGIN_ICON_IDS = (
    "icon-viewer-plug",
    "icon-account",
    "icon-monitoring",
    "icon-settings",
)


def svg_icon(body: str, color_hex: str, size: int) -> QIcon:
    """Собирает QIcon из тела SVG (viewBox 24x24), подставляя цвет токена."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        f'viewBox="0 0 24 24">'
        f"{body.format(c=color_hex)}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QIcon(pixmap)


def sprite_icon(sprite_path: Path, symbol_id: str, color_hex: str, size: int) -> QIcon:
    """Собирает QIcon из символа SVG-спрайта.

    Args:
        sprite_path: Путь к .svg файлу со спрайтом (<symbol> с id).
        symbol_id: Идентификатор символа (<symbol id="...">).
        color_hex: Цвет в формате #RRGGBB для текущей темы.
        size: Размер иконки в пикселях.
    """
    svg_data = sprite_path.read_text(encoding="utf-8")
    # Вырезаем содержимое символа по id.
    start = svg_data.find(f'id="{symbol_id}"')
    if start == -1:
        raise ValueError(f"Символ {symbol_id!r} не найден в спрайте {sprite_path}")
    # Находим открывающий тэг <symbol ...> и закрывающий </symbol>.
    tag_start = svg_data.rfind("<symbol", 0, start)
    tag_end = svg_data.find("</symbol>", start)
    if tag_start == -1 or tag_end == -1:
        raise ValueError(
            f"Не удалось вырезать символ {symbol_id!r} из спрайта {sprite_path}"
        )
    symbol_block = svg_data[tag_start : tag_end + len("</symbol>")]
    # Добавляем color в fill если нужно — символы уже используют currentColor.
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24">{symbol_block}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QIcon(pixmap)


def system_icon(symbol_id: str, theme, size: int = 16) -> QIcon:
    """Загружает системную иконку из SYSTEM_SPRITE."""
    color_hex = theme.color("textPrimary").name()
    return sprite_icon(SYSTEM_SPRITE, symbol_id, color_hex, size)


def plugin_icon(symbol_id: str, theme, size: int = 24) -> QIcon:
    """Загружает плагинную иконку из PLUGIN_SPRITE."""
    color_hex = theme.color("textPrimary").name()
    return sprite_icon(PLUGIN_SPRITE, symbol_id, color_hex, size)


def dock_icon_colors(theme) -> str:
    """Цвет иконок докинга: textPrimary активной темы в виде #RRGGBB."""
    return theme.color("textPrimary").name()


def apply_dock_icons(manager, theme, size: int = 16) -> None:
    """Регистрирует перекрашенные иконки кнопок доков.

    Вызывать при старте и при смене темы.
    """
    import PySide6QtAds as QtAds

    provider = manager.iconProvider()
    body = (
        '<rect x="4" y="4" width="16" height="16" fill="none" '
        'stroke="{c}" stroke-width="2"/>'
    )
    icon = svg_icon(body, dock_icon_colors(theme), size)
    for name in ICON_NAMES:
        provider.registerCustomIcon(getattr(QtAds, name), icon)
