"""Прототип A: вид QtAds под SeismicStyle (SKILL.md раздел 13.3, пункт A).

Проверяет:
1. DisableStylesheet включён, ни у одного виджета нет QSS.
2. Снимки обеих тем сохранены для визуальной проверки.
3. Иконки перекрашиваются токеном textPrimary при смене темы (пиксельная проверка).

Запуск из корня проекта:  uv run python scripts/ui_prototypes/proto_a_style.py
Снимки: /tmp/opencode/proto_a/
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import PySide6QtAds as QtAds
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QTabWidget,
    QWidget,
)

ROOT = Path(__file__).resolve().parents[2]
TOKENS_PATH = ROOT / "settings" / "ui" / "tokens.json"
OUT_DIR = Path("/tmp/opencode/proto_a")

logger = logging.getLogger("proto_a")

ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
    '<rect x="2" y="2" width="12" height="12" fill="none" stroke="{color}" stroke-width="2"/>'
    "</svg>"
)


class Theme:
    """Минимальная модель тем для прототипа: токены из tokens.json."""

    def __init__(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self._themes = data["themes"]
        self._common = data["common"]
        self.name = "dark"

    def color(self, token: str) -> QColor:
        return QColor(self._themes[self.name][token])

    def value(self, token: str):
        return self._common[token]

    def palette(self) -> QPalette:
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Window, self.color("panelBackground"))
        pal.setColor(QPalette.ColorRole.Base, self.color("editorBackground"))
        pal.setColor(QPalette.ColorRole.Text, self.color("textPrimary"))
        pal.setColor(QPalette.ColorRole.WindowText, self.color("textPrimary"))
        pal.setColor(QPalette.ColorRole.Button, self.color("tabBarBackground"))
        pal.setColor(QPalette.ColorRole.ButtonText, self.color("textPrimary"))
        pal.setColor(QPalette.ColorRole.Highlight, self.color("accent"))
        pal.setColor(QPalette.ColorRole.HighlightedText, self.color("textActive"))
        pal.setColor(QPalette.ColorRole.Mid, self.color("border"))
        return pal


class SeismicStyle(QProxyStyle):
    """Рисует виджеты токенами активной темы. QSS не используется."""

    def __init__(self, theme: Theme) -> None:
        super().__init__(QStyleFactory.create("Fusion"))
        self._theme = theme

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PixelMetric.PM_SplitterWidth:
            return int(self._theme.value("separatorWidth"))
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            painter.save()
            painter.setPen(QPen(self._theme.color("accent"), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)


def recolored_icon(theme: Theme, size: int = 16) -> QIcon:
    """SVG-иконка, перекрашенная токеном textPrimary текущей темы."""
    svg = ICON_SVG.format(color=theme.color("textPrimary").name())
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return QIcon(_pixmap(image))


def _pixmap(image: QImage):
    from PySide6.QtGui import QPixmap

    return QPixmap.fromImage(image)


def icon_color_share(icon: QIcon, expected: QColor, size: int = 16) -> float:
    """Доля непрозрачных пикселей иконки, совпадающих с ожидаемым цветом (±tol)."""
    image = (
        icon.pixmap(size, size).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    )
    total = matched = 0
    for y in range(image.height()):
        for x in range(image.width()):
            px = QColor.fromRgba(image.pixel(x, y))
            if px.alpha() < 128:
                continue
            total += 1
            if (
                abs(px.red() - expected.red()) <= 8
                and abs(px.green() - expected.green()) <= 8
                and abs(px.blue() - expected.blue()) <= 8
            ):
                matched += 1
    return matched / total if total else 0.0


def build_window(
    theme: Theme, style: SeismicStyle
) -> tuple[QMainWindow, QtAds.CDockManager]:
    """Главное окно с CDockManager, фиксированными доками и холстами-заглушками."""
    window = QMainWindow()
    window.setWindowTitle("proto A")
    window.resize(1440, 900)

    QtAds.CDockManager.setConfigFlags(
        QtAds.CDockManager.eConfigFlag.DisableStylesheet
        | QtAds.CDockManager.eConfigFlag.OpaqueSplitterResize
        | QtAds.CDockManager.eConfigFlag.DockAreaHasUndockButton
        | QtAds.CDockManager.eConfigFlag.AllTabsHaveCloseButton
        | QtAds.CDockManager.eConfigFlag.MiddleMouseButtonClosesTab
    )
    manager = QtAds.CDockManager(window)

    data_tabs = QTabWidget()
    for name in ("SEIS", "VEL", "WB", "MUTE", "OTHER"):
        data_tabs.addTab(QLabel(f"{name} — not implemented"), name)
    data_tabs.setTabsClosable(False)
    data_tabs.setMovable(False)
    dock_data = QtAds.CDockWidget("Data")
    dock_data.setObjectName("dock.data")
    dock_data.setWidget(data_tabs)
    manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, dock_data)

    dock_manager = QtAds.CDockWidget("MANAGER")
    dock_manager.setObjectName("dock.manager")
    dock_manager.setWidget(QLabel("MANAGER (stub)"))
    manager.addDockWidget(QtAds.DockWidgetArea.RightDockWidgetArea, dock_manager)

    dock_ai = QtAds.CDockWidget("AI")
    dock_ai.setObjectName("dock.ai")
    dock_ai.setWidget(QLabel("AI (stub)"))
    manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, dock_ai)

    for index in (1, 2):
        canvas = QtAds.CDockWidget(f"flow {index}")
        canvas.setObjectName(f"dock.canvas.{index}")
        canvas.setWidget(QLabel(f"canvas {index} (stub)"))
        manager.addDockWidget(QtAds.DockWidgetArea.CenterDockWidgetArea, canvas)

    window.setStyle(style)
    return window, manager


DOCK_ICONS = (
    "DockAreaCloseIcon",
    "DockAreaUndockIcon",
    "DockAreaMenuIcon",
    "DockAreaMinimizeIcon",
    "TabCloseIcon",
)


def apply_dock_icons(manager: QtAds.CDockManager, theme: Theme) -> None:
    """Перерегистрирует иконки кнопок доков, перекрашенные текущей темой (SKILL 10.6)."""
    provider = manager.iconProvider()
    for name in DOCK_ICONS:
        provider.registerCustomIcon(getattr(QtAds, name), recolored_icon(theme))


def dock_icon_share(manager: QtAds.CDockManager, theme: Theme) -> float:
    """Доля пикселей иконки закрытия дока, совпадающих с textPrimary."""
    icon = manager.iconProvider().customIcon(QtAds.DockAreaCloseIcon)
    return icon_color_share(icon, theme.color("textPrimary"))


def check_no_stylesheets(window: QWidget) -> list[str]:
    """Возвращает имена виджетов, у которых задан styleSheet (должен быть пустой список)."""
    offenders = []
    for widget in [window, *window.findChildren(QWidget)]:
        if widget.styleSheet():
            offenders.append(f"{widget.metaObject().className()}:{widget.objectName()}")
    return offenders


def main() -> int:
    """Запускает прототип A и печатает результаты проверок."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv)
    theme = Theme(TOKENS_PATH)
    style = SeismicStyle(theme)
    app.setStyle(style)
    app.setPalette(theme.palette())
    window, manager = build_window(theme, style)
    apply_dock_icons(manager, theme)
    window.show()
    app.processEvents()

    results: dict[str, object] = {}
    results["qss_offenders"] = check_no_stylesheets(window)

    for name in ("dark", "light"):
        theme.name = name
        app.setPalette(theme.palette())
        apply_dock_icons(manager, theme)
        window.repaint()
        app.processEvents()
        window.grab().save(str(OUT_DIR / f"main-{name}.png"))
        results[f"dock_icon_share_{name}"] = round(dock_icon_share(manager, theme), 3)

    for key, value in results.items():
        logger.info("%s: %s", key, value)

    passed = (
        not results["qss_offenders"]
        and float(results["dock_icon_share_dark"]) > 0.95
        and float(results["dock_icon_share_light"]) > 0.95
    )
    logger.info("PROTO A %s. Снимки: %s", "PASS" if passed else "FAIL", OUT_DIR)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
