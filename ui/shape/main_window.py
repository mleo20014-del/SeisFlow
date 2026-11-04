"""Главное окно приложения: меню, полоса активности, статус-бар, доки QtAds (ui/shape).

Визуальная часть. Логика жизненного цикла холстов — в ui/actions/canvas_actions.py.
Центральный виджет не задаётся: им управляет CDockManager.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPalette
from PySide6.QtWidgets import QMainWindow, QToolBar, QWidget

from ui.actions.canvas_actions import CanvasActions, CanvasRegistry
from ui.shape.canvas_host import CanvasHost
from ui.shape.dock_layout import apply_sketch_layout
from ui.theme.icons import ACTIVITY_SVG, apply_dock_icons, svg_icon
from ui.theme.theme_manager import ThemeManager

logger = logging.getLogger(__name__)

# Флаги конфигурации QtAds (SKILL.md 9.2). Задаются до создания CDockManager.
CONFIG_FLAGS = (
    "OpaqueSplitterResize",
    "DockAreaHasUndockButton",
    "AllTabsHaveCloseButton",
    "MiddleMouseButtonClosesTab",
    "DisableStylesheet",
)

ACTIVITY_MODULES = (
    ("seis", "Seismic data"),
    ("vel", "Velocity"),
    ("wb", "Workbench"),
)


class MainWindow(QMainWindow):
    """Главное окно приложения. Центральный виджет не задаётся: им управляет CDockManager."""

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setWindowTitle(self.tr("Seismic Processing"))
        self._set_geometry_from_tokens()
        self._build_menus()
        self._build_status_bar()
        self._build_activity_bar()
        self._manager = self._create_manager()
        self._host = CanvasHost(self._manager, theme)
        self._actions = CanvasActions(CanvasRegistry(), self._host)
        self._areas: dict[str, QtAds.CDockAreaWidget] = {}
        self._build_docks()
        self._theme.themeChanged.connect(self._on_theme_changed)
        self._on_theme_changed(self._theme.active)

    def _set_geometry_from_tokens(self) -> None:
        """Размеры окна из токенов (DIP)."""
        self.resize(
            self._theme.value("windowDefaultWidth"),
            self._theme.value("windowDefaultHeight"),
        )
        self.setMinimumSize(
            self._theme.value("windowMinWidth"), self._theme.value("windowMinHeight")
        )

    def _build_menus(self) -> None:
        """Меню File, Edit, View, Help. Edit и Help — заглушки v1."""
        bar = self.menuBar()
        file_menu = bar.addMenu(self.tr("&File"))
        new_flow = QAction(self.tr("New flow"), self)
        new_flow.setShortcut(QKeySequence())  # горячую клавишу не назначаем без запроса
        new_flow.triggered.connect(self.new_canvas)
        file_menu.addAction(new_flow)
        file_menu.addSeparator()
        exit_action = QAction(self.tr("Exit"), self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = bar.addMenu(self.tr("&Edit"))
        edit_menu.addAction(self._stub_action(self.tr("Not implemented")))

        self._view_menu = bar.addMenu(self.tr("&View"))

        help_menu = bar.addMenu(self.tr("&Help"))
        help_menu.addAction(self._stub_action(self.tr("About: not implemented")))

    def _stub_action(self, text: str) -> QAction:
        """Неактивный пункт меню-заглушки."""
        action = QAction(text, self)
        action.setEnabled(False)
        return action

    def _build_status_bar(self) -> None:
        """Статус-бар: сообщения для заглушек и ошибок."""
        self.statusBar().setFixedHeight(self._theme.value("statusBarHeight"))
        self.statusBar().showMessage(self.tr("Ready"))

    def _build_activity_bar(self) -> None:
        """Полоса активности слева: только иконки модулей, в v1 заглушки (как Activity Bar в VS Code)."""
        bar = QToolBar(self.tr("Activity bar"), self)
        bar.setMovable(False)
        bar.setOrientation(Qt.Orientation.Vertical)
        size = self._theme.value("activityBarIconSize")
        bar.setIconSize(QSize(size, size))
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, bar)
        self._activity_bar = bar
        self._activity_actions: dict[str, QAction] = {}
        for key, label in ACTIVITY_MODULES:
            icon = svg_icon(
                ACTIVITY_SVG[key], self._theme.color("textPrimary").name(), size
            )
            action = QAction(icon, self.tr(label), self)
            action.triggered.connect(
                lambda _checked=False, text=label: self._on_stub_module(text)
            )
            bar.addAction(action)
            self._activity_actions[key] = action

    def _on_stub_module(self, label: str) -> None:
        """Нажатие на заглушку модуля: сообщение в статус-баре, без логики."""
        self.statusBar().showMessage(
            self.tr("%1: not implemented yet").replace("%1", label)
        )

    def _create_manager(self) -> QtAds.CDockManager:
        """Создаёт менеджер доков. Флаги конфигурации задаются до его создания."""
        for flag in CONFIG_FLAGS:
            QtAds.CDockManager.setConfigFlag(
                getattr(QtAds.CDockManager.eConfigFlag, flag), True
            )
        manager = QtAds.CDockManager(self)
        apply_dock_icons(manager, self._theme)
        return manager

    def _build_docks(self) -> None:
        """Холст flow 1 в центре, затем MANAGER, AI и Data по эскизу."""
        spec = self._actions.create()
        canvas_dock = self._host.docks[spec.cid]
        self._areas = apply_sketch_layout(self._manager, self._theme, canvas_dock)
        self._paint_spacers()

    def resizeEvent(self, event) -> None:
        """Пересчитывает пропорцию правой колонки при изменении размера окна."""
        super().resizeEvent(event)
        self._apply_column_ratio()

    def _apply_column_ratio(self) -> None:
        """Делит правую колонку в пропорции токена: MANAGER сверху, AI снизу.

        Размеры задаём напрямую в сплиттере контейнера: минимальные размеры
        доков не влияют на уже установленное распределение.
        """
        from PySide6.QtWidgets import QSplitter

        manager_area = self._areas.get("manager")
        ai_area = self._areas.get("ai")
        if manager_area is None or ai_area is None:
            return
        ratio = float(self._theme.value("rightColumnManagerRatio"))
        for splitter in self._manager.findChildren(QSplitter):
            if (
                manager_area not in splitter.children()
                or ai_area not in splitter.children()
            ):
                continue
            total = splitter.height()
            splitter.setSizes([int(total * ratio), int(total * (1.0 - ratio))])
            return

    def _find_dock(self, object_name: str) -> QtAds.CDockWidget | None:
        """Ищет док по objectName."""
        for dock in self.findChildren(QtAds.CDockWidget):
            if dock.objectName() == object_name:
                return dock
        return None

    def new_canvas(self) -> None:
        """Создаёт новый холст (меню File → New flow)."""
        self._actions.create()

    def _on_theme_changed(self, _name: str) -> None:
        """Перекрашивает иконки доков, спейсеры QtAds и холсты, обновляет кисти виджетов."""
        from PySide6.QtWidgets import QApplication

        QApplication.instance().setPalette(self._theme.palette())
        apply_dock_icons(self._manager, self._theme)
        self._paint_spacers()
        self._host.apply_theme()
        self.update()

    def _paint_spacers(self) -> None:
        """Заливает CSpacerWidget QtAds цветом панели через палитру, а не через QSS.

        QtAds сам выставляет спейсерам QSS «background: none»; палитра с autoFill его перекрывает.
        Принятое исключение библиотеки, см. develop/bugs.md (BUG-002).
        """
        color = self._theme.color("panelBackground")
        for spacer in self.find_spacers():
            spacer.setAutoFillBackground(True)
            palette = spacer.palette()
            palette.setColor(QPalette.ColorRole.Window, color)
            spacer.setPalette(palette)

    def find_spacers(self) -> list[QWidget]:
        """Все CSpacerWidget, включая созданные в плавающих окнах QtAds."""
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return []
        spacers = []
        for widget in app.allWidgets():
            if type(widget).__name__ == "CSpacerWidget":
                spacers.append(widget)
        return spacers

    def schedule_spacer_paint(self) -> None:
        """Откладывает заливку спейсеров: QtAds создаёт их после построения области."""
        QTimer.singleShot(0, self._paint_spacers)
