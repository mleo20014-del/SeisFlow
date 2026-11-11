"""Панели-менеджеры приложения: MANAGER, AI, SQLite (ui/shape).

Панели создаются кнопкой «+» в заголовке док-области и восстанавливаются
чекбоксами меню Panels. Каждая панель — отдельный док-виджет QtAds со своим
заголовком («MANAGER», «AI», «SQLite», «MANAGER 2» и так далее).

Правила владения QtAds (develop/SIGSEGV.md):
* ссылки на док и его содержимое удерживаются в `PanelManager._panels` и
  `PanelManager._contents`;
* `DockWidgetDeleteOnClose` выключен: закрытая панель остаётся жить и
  восстанавливается чекбоксом меню Panels;
* закрытие по крестику приходит сигналом `closeRequested`.

Первые экземпляры MANAGER и AI сохраняют старые objectName (`dock.manager`,
`dock.ai`): на них ссылаются существующие тесты раскладки.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QTableWidget, QWidget

logger = logging.getLogger(__name__)

PANEL_TYPES = ("MANAGER", "AI", "SQLite")

MANAGER_COLUMNS = ("Имя", "Тип", "Состояние")
SQLITE_COLUMNS = ("Таблица", "Записей", "Путь")

LEGACY_NAMES = {"MANAGER": "dock.manager", "AI": "dock.ai"}


class PanelManager(QObject):
    """Создаёт и ведёт панели-менеджеры, отдаёт действия для меню Panels."""

    panelCreated = Signal(str)

    def __init__(
        self, manager: QtAds.CDockManager, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._panels: dict[str, QtAds.CDockWidget] = {}
        self._contents: dict[str, QWidget] = {}
        self._counters: dict[str, int] = {kind: 0 for kind in PANEL_TYPES}

    @property
    def panels(self) -> dict[str, QtAds.CDockWidget]:
        """Панели по objectName."""
        return self._panels

    def adopt(self, dock: QtAds.CDockWidget) -> None:
        """Берёт под управление уже созданный док (панель Data).

        Такой док не создаётся кнопкой «+», но его тоже можно скрыть и
        восстановить чекбоксом меню Panels.
        """
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        dock.closeRequested.connect(lambda d=dock: self._close_panel(d))
        self._panels[dock.objectName()] = dock
        self._contents[dock.objectName()] = dock.widget()

    def create(self, kind: str) -> QtAds.CDockWidget | None:
        """Создаёт новую панель типа kind. Размещением занимается вызывающий."""
        if kind not in PANEL_TYPES:
            logger.warning("Неизвестный тип панели: %s", kind)
            return None
        self._counters[kind] += 1
        index = self._counters[kind]
        title = kind if index == 1 else f"{kind} {index}"
        object_name = self._object_name(kind, index)
        dock = QtAds.CDockWidget(self._manager, title)
        dock.setObjectName(object_name)
        content = self._build_content(kind, index)
        dock.setWidget(content)
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        self._panels[object_name] = dock
        self._contents[object_name] = content
        dock.closeRequested.connect(lambda d=dock: self._close_panel(d))
        logger.info("Создана панель %s (%s)", title, object_name)
        self.panelCreated.emit(object_name)
        return dock

    def _object_name(self, kind: str, index: int) -> str:
        """Имя дока панели: у первых MANAGER и AI оно прежнее."""
        if index == 1 and kind in LEGACY_NAMES:
            return LEGACY_NAMES[kind]
        return f"dock.panel.{kind.lower()}.{index}"

    def _build_content(self, kind: str, index: int) -> QWidget:
        """Содержимое панели: таблица-заглушка для менеджеров и SQLite."""
        if kind == "SQLite":
            table = QTableWidget(0, len(SQLITE_COLUMNS))
            table.setHorizontalHeaderLabels(SQLITE_COLUMNS)
            table.setObjectName(f"panel.sqlite.{index}")
            return table
        table = QTableWidget(0, len(MANAGER_COLUMNS))
        table.setHorizontalHeaderLabels(MANAGER_COLUMNS)
        table.setObjectName(f"panel.{kind.lower()}.{index}")
        return table

    def _close_panel(self, dock: QtAds.CDockWidget) -> None:
        """Крестик панели: закрывает док, но не удаляет его."""
        dock.closeDockWidget()

    def toggle_actions(self) -> list[tuple[str, QtAds.CDockWidget]]:
        """Панели для меню Panels: заголовок и док."""
        return [(dock.windowTitle(), dock) for dock in self._panels.values()]
