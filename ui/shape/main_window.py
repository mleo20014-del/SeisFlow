"""Главное окно приложения: меню, полоса активности, статус-бар, доки QtAds (ui/shape).

Визуальная часть. Логика жизненного цикла холстов — в ui/actions/canvas_actions.py.
Центральный виджет не задаётся: им управляет CDockManager.

Меню Panels восстанавливает и скрывает закрытые панели чекбоксами, кнопка «+» в
заголовке док-области создаёт новую панель MANAGER, AI или SQLite.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QSplitter,
    QToolBar,
    QWidget,
)

from ui.actions.canvas_actions import CanvasActions, CanvasRegistry
from ui.shape.canvas_host import CanvasHost
from ui.shape.dock_layout import apply_sketch_layout
from ui.shape.panels import PANEL_TYPES, PanelManager
from ui.shape.plus_button import PlusButtonInstaller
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
        self._panels = PanelManager(self._manager, self)
        self._areas: dict[str, QtAds.CDockAreaWidget] = {}
        self._build_docks()
        self._host.canvasCloseRequested.connect(self._on_canvas_close_requested)
        self._panels.panelCreated.connect(lambda _name: self.schedule_spacer_paint())
        self._plus = PlusButtonInstaller(self._manager, self)
        self._plus.plusClicked.connect(self._on_plus_clicked)
        self._plus.install_now()
        self._plus_area: QtAds.CDockAreaWidget | None = None
        self._manager.dockAreasAdded.connect(lambda: self.schedule_spacer_paint())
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
        """Меню File, Edit, View, Panels, Help. Edit и Help — заглушки v1."""
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu(self.tr("&File"))
        new_flow = QAction(self.tr("New flow"), self)
        new_flow.setShortcut(QKeySequence())  # горячую клавишу не назначаем без запроса
        new_flow.triggered.connect(self.new_canvas)
        file_menu.addAction(new_flow)
        file_menu.addSeparator()
        exit_action = QAction(self.tr("Exit"), self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menu_bar.addMenu(self.tr("&Edit"))
        edit_menu.addAction(self._stub_action(self.tr("Not implemented")))

        self._view_menu = menu_bar.addMenu(self.tr("&View"))

        self._panels_menu = menu_bar.addMenu(self.tr("&Panels"))
        self._panels_menu.aboutToShow.connect(self._fill_panels_menu)

        help_menu = menu_bar.addMenu(self.tr("&Help"))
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
        """Полоса активности слева: иконки модулей, в v1 заглушки (как Activity Bar в VS Code)."""
        toolbar = QToolBar(self.tr("Activity bar"), self)
        toolbar.setMovable(False)
        toolbar.setOrientation(Qt.Orientation.Vertical)
        size = self._theme.value("activityBarIconSize")
        toolbar.setIconSize(QSize(size, size))
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, toolbar)
        self._activity_bar = toolbar
        self._activity_actions: dict[str, QAction] = {}
        for key, label in ACTIVITY_MODULES:
            icon = svg_icon(
                ACTIVITY_SVG[key], self._theme.color("textPrimary").name(), size
            )
            action = QAction(icon, self.tr(label), self)
            action.triggered.connect(
                lambda _checked=False, text=label: self._on_stub_module(text)
            )
            toolbar.addAction(action)
            self._activity_actions[key] = action

    def _on_stub_module(self, label: str) -> None:
        """Нажатие на заглушку модуля: сообщения в статус-баре, без логики."""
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
        self._areas = apply_sketch_layout(self._manager, canvas_dock, self._panels)
        self.schedule_spacer_paint()
        self._apply_column_ratio()

    def _fill_panels_menu(self) -> None:
        """Наполняет меню Panels: чекбоксы панелей и пункт создания новой."""
        self._panels_menu.clear()
        for title, dock in self._panels.toggle_actions():
            action = dock.toggleViewAction()
            action.setText(title)
            self._panels_menu.addAction(action)
        self._panels_menu.addSeparator()
        add_menu = self._panels_menu.addMenu(self.tr("New panel"))
        for kind in PANEL_TYPES:
            action = add_menu.addAction(self.tr(kind))
            action.triggered.connect(
                lambda _checked=False, k=kind: self._create_panel(k)
            )

    def _create_panel(
        self, kind: str, area: QtAds.CDockAreaWidget | None = None
    ) -> None:
        """Создаёт панель выбранного типа рядом с областью, где нажата «+»."""
        dock = self._panels.create(kind)
        if dock is None:
            return
        if area is not None:
            self._manager.addDockWidgetTabToArea(dock, area)
        else:
            self._manager.addDockWidget(QtAds.DockWidgetArea.RightDockWidgetArea, dock)
        self.schedule_spacer_paint()

    def _build_plus_menu(self) -> QMenu:
        """Меню кнопки «+»: новый flow в области холстов, панели — в любой области."""
        menu = QMenu(self)
        area = self._plus_area
        if area is not None and area is self._host.home_area:
            flow_action = menu.addAction(self.tr("New flow"))
            flow_action.triggered.connect(self.new_canvas)
            menu.addSeparator()
        for kind in PANEL_TYPES:
            action = menu.addAction(self.tr(kind))
            action.triggered.connect(
                lambda _checked=False, k=kind: self._create_panel(k, self._plus_area)
            )
        return menu

    def _on_plus_clicked(self, area: QtAds.CDockAreaWidget, position) -> None:
        """Кнопка «+»: меню выбора типа новой панели."""
        self._plus_area = area
        menu = self._build_plus_menu()
        if position is None:
            menu.exec(self.cursor().pos())
        else:
            menu.exec(position)

    def _on_canvas_close_requested(self, cid: int) -> None:
        """Крестик холста: закрытие через политику canvas_actions."""
        self._actions.close(cid)
        self.schedule_spacer_paint()

    def resizeEvent(self, event) -> None:
        """Следит за геометрией окна."""
        super().resizeEvent(event)

    def _apply_column_ratio(self) -> None:
        """Делит правую колонку в пропорции токена: MANAGER сверху, AI снизу.

        Применяется один раз при сборке раскладки: дальше размеры правой колонки
        меняет пользователь перетаскиванием разделителя (поведение VS Code).
        """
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
        self.schedule_spacer_paint()

    def _on_theme_changed(self, _name: str) -> None:
        """Перекрашивает иконки доков, спейсеры QtAds и холсты, обновляет кисти виджетов."""
        QApplication.instance().setPalette(self._theme.palette())
        apply_dock_icons(self._manager, self._theme)
        self.schedule_spacer_paint()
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
