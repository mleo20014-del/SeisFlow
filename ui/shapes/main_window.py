"""Главное окно приложения: меню, статус-бар, доки QtAds, полоса активности.

Визуальная часть. Логика вынесена в ui/actions (view-модели и контроллеры).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import cast

import PySide6QtAds as QtAds
from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QSizePolicy, QToolBar

# Форк NodeGraphQt импортируется под своим верхнеуровневым именем «NodeGraphQt»:
# внутренние импорты форка абсолютные, поэтому каталог ui должен быть на sys.path
# до первого импорта форка. Раньше это делал ui/__init__.py, удалённый в Issue 0.1.1.2.
_UI_DIR = str(Path(__file__).resolve().parents[1])
if _UI_DIR not in sys.path:
    sys.path.insert(0, _UI_DIR)

from ui.icons.icons import svg_icon  # noqa: E402
from ui.NodeGraphQt import NodeGraph  # noqa: E402
from ui.NodeGraphQt.base.graph import apply_theme_to_graph  # noqa: E402
from ui.shapes.panels import PANEL_TYPES, PanelManager  # noqa: E402
from ui.shapes.plus_button import PlusButtonInstaller  # noqa: E402
from ui.theme.seisflow_style import SeisFlowStyle  # noqa: E402
from ui.theme.theme_manager import ThemeManager  # noqa: E402

logger = logging.getLogger(__name__)

# Флаги QtAds задаются ДО создания CDockManager
FLAGS = (
    "FocusHighlighting",
    "DefaultNonOpaqueConfig",
    "DoubleClickUndocksWidget",
    "ActiveTabHasCloseButton",
    "DockAreaHasCloseButton",
    "DisableStylesheet",
)

MODULES = (
    ("monitoring", cast(str, QT_TRANSLATE_NOOP("MainWindow", "Мониторинг"))),
    ("viewer", cast(str, QT_TRANSLATE_NOOP("MainWindow", "Просмотрщик"))),
    ("settings", cast(str, QT_TRANSLATE_NOOP("MainWindow", "Настройки"))),
    ("user", cast(str, QT_TRANSLATE_NOOP("MainWindow", "Пользователь"))),
)


class MainWindow(QMainWindow):
    """Главное окно приложения."""

    def __init__(self, theme: ThemeManager) -> None:
        super().__init__()

        # Флаги конфигурации задаются до создания менеджера доков.
        self._apply_dock_flags()

        self.dock_manager = QtAds.CDockManager(self)

        self._theme = theme
        self.setWindowTitle(self.tr("SeisFlow"))
        self._set_default_geometry()

        # Тема и стиль приложения.
        app = QApplication.instance()
        if app is not None:
            app = cast(QApplication, app)
            app.setStyle(SeisFlowStyle(theme))
            app.setPalette(theme.palette())

        self._build_menus()
        self._build_status_bar()
        self._build_activity_bar()
        self._build_docks()

        self._plus = PlusButtonInstaller(self)
        self._plus.install_now(self.dock_manager)
        self._plus.plusClicked.connect(self._on_plus_clicked)

        self._theme.themeChanged.connect(self._on_theme_changed)
        self._on_theme_changed(self._theme.active)

        logger.info("Главное окно инициализировано")

    # ------------------------------------------------------------------ setup

    def _apply_dock_flags(self) -> None:
        """Задаёт флаги конфигурации QtAds до создания CDockManager."""
        for flag in FLAGS:
            QtAds.CDockManager.setConfigFlag(
                getattr(QtAds.CDockManager.eConfigFlag, flag), True
            )

    def _set_default_geometry(self) -> None:
        """Размеры окна из токенов (DIP)."""
        self.resize(
            self._theme.value("windowDefaultWidth"),
            self._theme.value("windowDefaultHeight"),
        )
        self.setMinimumSize(
            self._theme.value("windowMinWidth"),
            self._theme.value("windowMinHeight"),
        )

    def _build_menus(self) -> None:
        """Меню File, View, Panels, Help."""
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu(self.tr("&Файл"))
        for title, handler in (
            (self.tr("Новый граф"), self.new_flow),
            (self.tr("Новая таблица"), self._on_stub),
            (self.tr("Новый чат"), self._on_stub),
            (self.tr("Новые данные"), self._on_stub),
        ):
            action = QAction(title, self)
            action.triggered.connect(handler)
            file_menu.addAction(action)
        file_menu.addSeparator()
        exit_action = QAction(self.tr("Выйти"), self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        kill_action = QAction(self.tr("Остановить все процессы"), self)
        kill_action.triggered.connect(self._on_stub)
        file_menu.addAction(kill_action)

        self._view_menu = menu_bar.addMenu(self.tr("&Вид"))

        self._panels_menu = menu_bar.addMenu(self.tr("&Панели"))
        self._panels_menu.aboutToShow.connect(self._fill_panels_menu)

        help_menu = menu_bar.addMenu(self.tr("&Справка"))
        help_menu.addAction(self._stub_action(self.tr("О программе: не реализовано")))

    def _stub_action(self, text: str) -> QAction:
        """Неактивный пункт меню-заглушки."""
        action = QAction(text, self)
        action.setEnabled(False)
        return action

    def _build_status_bar(self) -> None:
        """Статус-бар: сообщения для заглушек и ошибок."""
        self.statusBar().setFixedHeight(self._theme.value("statusBarHeight"))
        self.statusBar().showMessage(self.tr("Готово"))

    def _build_activity_bar(self) -> None:
        """Полоса активности слева: только иконки, без подписей."""
        toolbar = QToolBar(self.tr("Панель активности"), self)
        toolbar.setMovable(False)
        toolbar.setOrientation(Qt.Orientation.Vertical)
        size = self._theme.value("activityBarIconSize")
        toolbar.setIconSize(QSize(size, size))
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, toolbar)

        color = self._theme.color("textPrimary").name()
        for _key, label in MODULES:
            icon = svg_icon(
                f'<circle cx="12" cy="12" r="10" fill="none" stroke="{color}" '
                'stroke-width="2"/>',
                color,
                size,
            )
            translated = self.tr(label)
            action = QAction(icon, translated, self)
            action.triggered.connect(
                lambda _checked=False, text=translated: self._on_stub_module(text)
            )
            toolbar.addAction(action)

    def _on_stub_module(self, label: str) -> None:
        """Нажатие на заглушку модуля: сообщения в статус-баре, без логики."""
        self.statusBar().showMessage(
            self.tr("%1: ещё не реализовано").replace("%1", label)
        )

    def _on_stub(self) -> None:
        """Заглушка действия меню."""
        self.statusBar().showMessage(self.tr("Ещё не реализовано"))

    def _build_docks(self) -> None:
        """Создаёт доки: Data снизу, Manager и Chat справа, холст в центре."""
        panels = PanelManager(self)

        # Центральная область — NodeGraphQt через setCentralWidget CDockManager.
        graph = NodeGraph()
        graph_widget = graph.widget
        graph_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        graph_widget.setMinimumSize(
            self._theme.value("canvasMinWidth"),
            self._theme.value("canvasMinHeight"),
        )

        # Стилизация графа токенами активной темы.
        bg = self._theme.color("editorBackground")
        border = self._theme.color("border")
        panel = self._theme.color("panelBackground")
        text = self._theme.color("textPrimary")
        accent = self._theme.color("accent")
        apply_theme_to_graph(
            graph,
            editor_background=(
                bg.red(),
                bg.green(),
                bg.blue(),
            ),
            grid_border=(border.red(), border.green(), border.blue()),
            panel=(panel.red(), panel.green(), panel.blue()),
            text=(text.red(), text.green(), text.blue()),
            accent=(accent.red(), accent.green(), accent.blue()),
        )

        central_dock = QtAds.CDockWidget(self.dock_manager, "NodeGraph")
        central_dock.setObjectName("dock.nodegraph")
        central_dock.setWidget(graph_widget)
        central_dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        central_area = self.dock_manager.setCentralWidget(central_dock)
        central_area.setAllowedAreas(QtAds.OuterDockAreas)

        # Data — снизу, фиксированные вкладки.
        data_dock = panels.create("Data")
        if data_dock is not None:
            self.dock_manager.addDockWidget(
                QtAds.BottomDockWidgetArea, data_dock, central_area
            )
            self.menuBar().addAction(data_dock.toggleViewAction())

        # Manager — справа сверху (70% правой колонки).
        manager_dock = panels.create("Manager")
        if manager_dock is not None:
            self.dock_manager.addDockWidget(
                QtAds.RightDockWidgetArea, manager_dock, central_area
            )
            self.menuBar().addAction(manager_dock.toggleViewAction())

        # Chat — справа снизу (30% правой колонки).
        chat_dock = panels.create("Chat")
        if chat_dock is not None:
            self.dock_manager.addDockWidget(
                QtAds.RightDockWidgetArea, chat_dock, central_area
            )
            self.menuBar().addAction(chat_dock.toggleViewAction())

    def _fill_panels_menu(self) -> None:
        """Наполняет меню Panels: чекбоксы панелей и пункт создания новой."""
        self._panels_menu.clear()
        panels = PanelManager(self)
        for kind in PANEL_TYPES:
            dock = panels.create(kind)
            if dock is not None:
                action = dock.toggleViewAction()
                action.setText(QCoreApplication.translate("PanelManager", kind))
                self._panels_menu.addAction(action)
        self._panels_menu.addSeparator()
        add_menu = self._panels_menu.addMenu(self.tr("Новая панель"))
        for kind in PANEL_TYPES:
            action = add_menu.addAction(
                QCoreApplication.translate("PanelManager", kind)
            )
            action.triggered.connect(
                lambda _checked=False, k=kind: self._create_panel(k)
            )

    def _create_panel(self, kind: str) -> None:
        """Создаёт панель выбранного типа."""
        panels = PanelManager(self)
        dock = panels.create(kind)
        if dock is None:
            return
        self.dock_manager.addDockWidget(QtAds.RightDockWidgetArea, dock)

    def new_flow(self) -> None:
        """Создаёт новый холст (меню File → New flow)."""
        self.statusBar().showMessage(self.tr("Новый граф: ещё не реализовано"))

    def _on_plus_clicked(self, _area, _position) -> None:
        """Кнопка «+»: меню выбора типа новой панели."""
        self.statusBar().showMessage(self.tr("Плюс: ещё не реализовано"))

    def _on_theme_changed(self, _name: str) -> None:
        """Перекрашивает иконки доков, обновляет кисти виджетов."""
        app = QApplication.instance()
        if app is not None:
            app = cast(QApplication, app)
            app.setPalette(self._theme.palette())
        self.update()

    def closeEvent(self, event) -> None:
        """Корректное закрытие: освобождает менеджер доков."""
        self.dock_manager.deleteLater()
        super().closeEvent(event)
