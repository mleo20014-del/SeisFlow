"""Визуальная часть холстов: док-виджеты QtAds и пул переиспользования (ui/shape).

Док-виджет холста никогда не удаляется: закрытый холст закрывается штатным
`closeDockWidget()`, переподчиняется менеджеру доков и кладётся в пул вместе со
своим графом. Это обход BUG-001 (см. develop/bugs.md).

Правила владения QtAds (develop/SIGSEGV.md):
* ссылки на доки и графы удерживаются в `CanvasHost._pool` и `CanvasHost._docks`;
* `DockWidgetDeleteOnClose` выключен явно: закрытие только скрывает док;
* закрытие по крестику приходит сигналом `closeRequested`, обработчик которого
  ведёт в `CanvasActions.close` (ui/actions/canvas_actions.py);
* содержимое дока не подменяется: переиспользуется и док, и его граф, поэтому
  `takeWidget()`/`setWidget()` после переподчинения не применяются — на этом
  пути Shiboken роняет процесс;
* новый холст добавляется вкладкой в общую область, а не отдельным элементом.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
import shiboken6
from NodeGraphQt import NodeGraph
from PySide6.QtCore import QObject, Signal

from ui.actions.canvas_actions import CanvasSpec
from ui.graph.theme_adapter import apply_theme_to_graph
from ui.theme.theme_manager import ThemeManager

logger = logging.getLogger(__name__)

CID_PROPERTY = "canvas_cid"


class CanvasHost(QObject):
    """Создаёт док-виджеты холстов, ведёт пул и применяет тему к графам."""

    canvasCreated = Signal(int)
    canvasClosed = Signal(int)
    canvasCloseRequested = Signal(int)

    def __init__(self, manager: QtAds.CDockManager, theme: ThemeManager) -> None:
        super().__init__()
        self._manager = manager
        self._theme = theme
        self._docks: dict[int, QtAds.CDockWidget] = {}
        self._graphs: dict[int, NodeGraph] = {}
        self._pool: list[tuple[QtAds.CDockWidget, NodeGraph]] = []
        self._parked: list[tuple[QtAds.CDockWidget, NodeGraph]] = []
        self._home_area: QtAds.CDockAreaWidget | None = None

    @property
    def home_area(self) -> QtAds.CDockAreaWidget | None:
        """Область, в которой живут холсты. Нужна для возврата откреплённого холста."""
        return self._home_area

    @property
    def docks(self) -> dict[int, QtAds.CDockWidget]:
        """Активные доки холстов по id."""
        return self._docks

    def build_canvas(self, spec: CanvasSpec) -> QtAds.CDockWidget:
        """Создаёт или переиспользует док под холст."""
        dock, graph = self._take_from_pool()
        dock.setObjectName(spec.object_name)
        dock.setWindowTitle(spec.name)
        graph.clear_session()
        apply_theme_to_graph(graph, self._theme)
        self._docks[spec.cid] = dock
        self._graphs[spec.cid] = graph
        dock.setProperty(CID_PROPERTY, spec.cid)
        self._attach_to_home(dock)
        self.canvasCreated.emit(spec.cid)
        return dock

    def _take_from_pool(self) -> tuple[QtAds.CDockWidget, NodeGraph]:
        """Берёт док и граф из пула либо создаёт новую пару."""
        if self._pool:
            return self._pool.pop()
        graph = self._create_graph()
        dock = self._create_dock()
        dock.setWidget(graph.widget)
        return dock, graph

    def _create_dock(self) -> QtAds.CDockWidget:
        """Новый док холста: удаление при закрытии запрещено (см. BUG-001)."""
        dock = QtAds.CDockWidget(self._manager, "flow")
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        dock.closeRequested.connect(lambda d=dock: self._on_close_requested(d))
        return dock

    def _create_graph(self) -> NodeGraph:
        """Новый граф для холста."""
        return NodeGraph()

    def _attach_to_home(self, dock: QtAds.CDockWidget) -> None:
        """Добавляет док вкладкой в область холстов: новый flow — соседняя вкладка.

        Если область холстов закрыта (закрыт последний холст), док добавляется
        в центральную область заново, и область холстов обновляется.
        """
        area = self._home_area
        if area is None or not self._area_is_open(area):
            self._manager.addDockWidget(QtAds.DockWidgetArea.CenterDockWidgetArea, dock)
            self._home_area = dock.dockAreaWidget()
        else:
            self._manager.addDockWidgetTabToArea(dock, area)
        dock.setVisible(True)

    def _area_is_open(self, area: QtAds.CDockAreaWidget) -> bool:
        """Открыта ли область: закрытую область QtAds не показывает."""
        return shiboken6.isValid(area) and area in self._manager.openedDockAreas()

    def _on_close_requested(self, dock: QtAds.CDockWidget) -> None:
        """Крестик вкладки или плавающего окна: просим политику закрытия холста."""
        cid = int(dock.property(CID_PROPERTY) or 0)
        if cid:
            self.canvasCloseRequested.emit(cid)

    def rename_canvas(self, cid: int, name: str) -> None:
        """Меняет заголовок дока. objectName и id остаются прежними."""
        dock = self._docks.get(cid)
        if dock is not None:
            dock.setWindowTitle(name)

    def recycle_canvas(self, cid: int) -> None:
        """Закрывает холст без удаления: возврат в область, скрытие, пул."""
        dock = self._docks.pop(cid, None)
        graph = self._graphs.pop(cid, None)
        if dock is None or graph is None:
            return
        dock.setProperty(CID_PROPERTY, 0)
        was_floating = dock.isFloating()
        self._return_to_area(dock)
        self._close_dock(dock)
        if was_floating:
            self._parked.append((dock, graph))
        else:
            self._pool.append((dock, graph))
        self.canvasClosed.emit(cid)

    def _return_to_area(self, dock: QtAds.CDockWidget) -> None:
        """Возвращает откреплённый док в область холстов, если она открыта."""
        area = self._home_area
        if area is None or not self._area_is_open(area) or not dock.isFloating():
            return
        self._manager.addDockWidgetTabToArea(dock, area)

    def _close_dock(self, dock: QtAds.CDockWidget) -> None:
        """Закрывает док штатным способом QtAds и оставляет объект жить под менеджером.

        После `closeDockWidget()` док теряет родителя-область, поэтому он
        переподчиняется менеджеру: C++-объект не удаляется, обёртка остаётся
        валидной, док виден через `findChildren` (BUG-001, develop/SIGSEGV.md).

        Содержимое дока при этом не трогается: `takeWidget()`/`setWidget()` после
        переподчинения приводят к падению Shiboken на финализации.
        """
        dock.closeDockWidget()
        dock.setParent(self._manager)

    def apply_theme(self) -> None:
        """Перекрашивает графы активных холстов."""
        for graph in self._graphs.values():
            apply_theme_to_graph(graph, self._theme)
