"""Менеджер панелей-заглушек и типы панелей (SKILL.md §9, layout-map.md).

Панели: Data, Manager, Chat, Flow. objectName стабильны — от них зависит
восстановление раскладки. Вкладки Data фиксированы и не закрываются.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QPlainTextEdit,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

# Типы панелей, создаваемые через меню View → Panels и кнопку «+».
PANEL_TYPES: tuple[str, ...] = ("Data", "Manager", "Chat", "Flow")

# objectName по скиллу: стабильные, используются при saveState/restoreState.
_DOCK_OBJECT_NAMES = {
    "Data": "dock.data",
    "Manager": "dock.manager",
    "Chat": "dock.ai",
    "Flow": "dock.flow",
}

# Фиксированные вкладки Data — не закрываются и не перемещаются.
DATA_TABS: tuple[str, ...] = ("SEIS", "VEL", "MUTE", "PICK", "OTHER")


class PanelManager(QObject):
    """Создаёт панели-заглушки заданного типа и эмитит panelCreated(str)."""

    panelCreated = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._flow_counter = 0

    def create(self, kind: str) -> QtAds.CDockWidget | None:
        """Создаёт док-виджет типа kind или None, если тип неизвестен."""
        if kind == "Data":
            dock = self._create_data_dock()
        elif kind == "Manager":
            dock = self._create_manager_dock()
        elif kind == "Chat":
            dock = self._create_chat_dock()
        elif kind == "Flow":
            dock = self._create_flow_dock()
        else:
            logger.warning("Неизвестный тип панели: %s", kind)
            return None

        self.panelCreated.emit(kind)
        return dock

    def toggle_actions(self) -> list[tuple[str, QtAds.CDockWidget]]:
        """Возвращает пары (заголовок, dock) для меню Panels.

        Реализуется вызывающим кодом при наполнении меню; здесь — заглушка,
        чтобы зависимость от конкретных доков не всплывала в PanelManager.
        """
        return []

    # ---------------------------------------------------------------- docks

    def _create_data_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget("Data")
        dock.setObjectName(_DOCK_OBJECT_NAMES["Data"])
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )

        tabs = QTabWidget()
        tabs.setTabsClosable(False)
        tabs.setMovable(False)
        for name in DATA_TABS:
            view = QTableView()
            view.setObjectName(f"table.{name.lower()}")
            tabs.addTab(view, name)

        dock.setWidget(tabs)
        return dock

    def _create_manager_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget("Manager")
        dock.setObjectName(_DOCK_OBJECT_NAMES["Manager"])
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )

        table = QTableView()
        table.setObjectName("table.manager")
        dock.setWidget(table)
        return dock

    def _create_chat_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget("Chat")
        dock.setObjectName(_DOCK_OBJECT_NAMES["Chat"])
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )

        edit = QPlainTextEdit()
        edit.setPlaceholderText("")
        edit.setObjectName("edit.chat")
        dock.setWidget(edit)
        return dock

    def _create_flow_dock(self) -> QtAds.CDockWidget:
        self._flow_counter += 1
        dock = QtAds.CDockWidget(f"Flow {self._flow_counter}")
        dock.setObjectName(f"{_DOCK_OBJECT_NAMES['Flow']}.{self._flow_counter}")
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, True
        )

        placeholder = QWidget()
        layout = QVBoxLayout(placeholder)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QPlainTextEdit()
        label.setPlaceholderText("NodeGraphQt холст создаётся в центральной области")
        layout.addWidget(label)
        dock.setWidget(placeholder)
        return dock
