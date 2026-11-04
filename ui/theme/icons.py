"""SVG-иконки, перекрашиваемые токеном темы (SKILL.md раздел 10.6, 10.8)."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Имена иконок QtAds, которые перекрашиваются текущей темой.
DOCK_ICON_NAMES = (
    "DockAreaCloseIcon",
    "DockAreaUndockIcon",
    "DockAreaMenuIcon",
    "DockAreaMinimizeIcon",
    "TabCloseIcon",
)

# Простые пиктограммы полосы активности (заглушки модулей в v1).
ACTIVITY_SVG = {
    "seis": '<rect x="3" y="3" width="18" height="18" fill="none" stroke="{c}" stroke-width="2"/>',
    "vel": '<path d="M3 17 L9 9 L13 13 L21 5" fill="none" stroke="{c}" stroke-width="2"/>',
    "wb": '<circle cx="12" cy="12" r="8" fill="none" stroke="{c}" stroke-width="2"/>',
}


def svg_icon(body: str, color_hex: str, size: int) -> QIcon:
    """Собирает QIcon из тела SVG (viewBox 24x24), подставляя цвет токена."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
        f"{body.format(c=color_hex)}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QIcon(pixmap)


def dock_icon_colors(theme) -> str:
    """Цвет иконок докинга: textPrimary активной темы в виде #RRGGBB."""
    return theme.color("textPrimary").name()


def apply_dock_icons(manager, theme, size: int = 16) -> None:
    """Регистрирует перекрашенные иконки кнопок доков. Вызывать при старте и при смене темы."""
    import PySide6QtAds as QtAds

    provider = manager.iconProvider()
    body = '<rect x="4" y="4" width="16" height="16" fill="none" stroke="{c}" stroke-width="2"/>'
    icon = svg_icon(body, dock_icon_colors(theme), size)
    for name in DOCK_ICON_NAMES:
        provider.registerCustomIcon(getattr(QtAds, name), icon)
