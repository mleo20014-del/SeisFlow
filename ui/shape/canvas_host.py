"""Визуальная часть холстов: док-виджеты QtAds и пул переиспользования (ui/shape).

Док-виджет холста никогда не удаляется: закрытый холст возвращается в док-область,
скрывается и кладётся в пул. Это обход BUG-001 (см. develop/bugs.md).
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from NodeGraphQt import NodeGraph
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QLabel

from ui.actions.canvas_actions import CanvasSpec
from ui.graph.theme_adapter import apply_theme_to_graph
from ui.theme.theme_manager import ThemeManager

logger = logging.getLogger(__name__)


class CanvasHost(QObject):
    """Создаёт док-виджеты холстов, ведёт пул и применяет тему к графам."""

    canvasCreated = Signal(int)
    canvasClosed = Signal(int)

    def __init__(self, manager: QtAds.CDockManager, theme: ThemeManager) -> None:
        super().__init__()
        self._manager = manager
        self._theme = theme
        self._docks: dict[int, QtAds.CDockWidget] = {}
        self._graphs: dict[int, NodeGraph] = {}
        self._pool: list[QtAds.CDockWidget] = []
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
        dock = self._pool.pop() if self._pool else self._create_dock(spec)
        dock.setObjectName(spec.object_name)
        dock.setWindowTitle(spec.name)
        graph = self._create_graph(spec)
        dock.setWidget(graph.widget)
        self._docks[spec.cid] = dock
        self._graphs[spec.cid] = graph
        if self._home_area is None:
            self._home_area = dock.dockAreaWidget()
        self.canvasCreated.emit(spec.cid)
        return dock

    def _create_dock(self, spec: CanvasSpec) -> QtAds.CDockWidget:
        """Новый док холста: без DockWidgetDeleteOnClose (см. BUG-001)."""
        dock = QtAds.CDockWidget(spec.name)
        dock.setObjectName(spec.object_name)
        dock.setWidget(QLabel(spec.name))
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        self._manager.addDockWidget(QtAds.DockWidgetArea.CenterDockWidgetArea, dock)
        return dock

    def _create_graph(self, spec: CanvasSpec) -> NodeGraph:
        """Новый граф для холста с применённой темой."""
        graph = NodeGraph()
        apply_theme_to_graph(graph, self._theme)
        return graph

    def rename_canvas(self, cid: int, name: str) -> None:
        """Меняет заголовок дока. objectName и id остаются прежними."""
        dock = self._docks.get(cid)
        if dock is not None:
            dock.setWindowTitle(name)

    def recycle_canvas(self, cid: int) -> None:
        """Закрывает холст без удаления: возврат в область, скрытие, пул."""
        dock = self._docks.pop(cid, None)
        graph = self._graphs.pop(cid, None)
        if graph is not None:
            graph.clear_session()
        if dock is None:
            return
        self._return_to_area(dock)
        dock.setVisible(False)
        self._pool.append(dock)

    def _return_to_area(self, dock: QtAds.CDockWidget) -> None:
        """Возвращает откреплённый док в область холстов, если она есть."""
        if self._home_area is None or not dock.isFloating():
            return
        self._manager.addDockWidgetTabToArea(dock, self._home_area)

    def apply_theme(self) -> None:
        """Перекрашивает графы активных холстов."""
        for graph in self._graphs.values():
            apply_theme_to_graph(graph, self._theme)
