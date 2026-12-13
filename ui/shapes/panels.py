"""Менеджер панелей-заглушек и типы панелей (UI-style, layout-map).

Панели: Data, Manager, Chat, Flow. objectName стабильны — от них зависит
восстановление раскладки. Вкладки Data фиксированы и не закрываются.
"""

from __future__ import annotations

import logging
from typing import cast

import PySide6QtAds as QtAds
from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, QObject, Signal
from PySide6.QtWidgets import (
    QPlainTextEdit,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

# Типы панелей, создаваемые через меню View → Panels и кнопку «+».
PANEL_TYPES: tuple[str, ...] = (
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "Data")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "Manager")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "Chat")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "Flow")),
)

# objectName по скиллу: стабильные, используются при saveState/restoreState.
_DOCK_OBJECT_NAMES = {
    "Data": "dock.data",
    "Manager": "dock.manager",
    "Chat": "dock.ai",
    "Flow": "dock.flow",
}

# Фиксированные вкладки Data — не закрываются и не перемещаются.
DATA_TABS: tuple[str, ...] = (
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "SEIS")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "VEL")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "MUTE")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "PICK")),
    cast(str, QT_TRANSLATE_NOOP("PanelManager", "OTHER")),
)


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

    # ---------------------------------------------------------------- docks

    def _create_data_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget(self.tr("Data"))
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
            tabs.addTab(view, QCoreApplication.translate("PanelManager", name))

        dock.setWidget(tabs)
        return dock

    def _create_manager_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget(self.tr("Manager"))
        dock.setObjectName(_DOCK_OBJECT_NAMES["Manager"])
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )

        table = QTableView()
        table.setObjectName("table.manager")
        dock.setWidget(table)
        return dock

    def _create_chat_dock(self) -> QtAds.CDockWidget:
        dock = QtAds.CDockWidget(self.tr("Chat"))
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
        title = self.tr("Flow %1").replace("%1", str(self._flow_counter))
        dock = QtAds.CDockWidget(title)
        dock.setObjectName(f"{_DOCK_OBJECT_NAMES['Flow']}.{self._flow_counter}")
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, True
        )

        placeholder = QWidget()
        layout = QVBoxLayout(placeholder)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QPlainTextEdit()
        label.setPlaceholderText(
            self.tr("Холст NodeGraphQt создаётся в центральной области")
        )
        layout.addWidget(label)
        dock.setWidget(placeholder)
        return dock
