"""Кнопка «+» в заголовке док-области QtAds (ui/shape).

Фабрику компонентов QtAds переопределять нельзя: Python-подкласс
CDockComponentsFactory роняет процесс в SIGSEGV ещё до вызова переопределённого
метода (см. develop/SIGSEGV.md, BUG-011). Поэтому кнопка добавляется в готовый
CDockAreaTitleBar через его layout, а новые области обрабатываются сигналом
dockAreasAdded.

Ссылки на кнопки удерживает объект PlusButtonInstaller: обёртка QtAds не должна
собираться Python-мусором, пока кнопка жива (правило владения Shiboken).
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QToolButton

logger = logging.getLogger(__name__)

PLUS_OBJECT_NAME = "titlebar.plus"


class PlusButtonInstaller(QObject):
    """Ставит кнопку «+» в заголовок каждой док-области QtAds.

    Сигнал plusClicked передаёт область и глобальную позицию нажатия.
    """

    plusClicked = Signal(QtAds.CDockAreaWidget, object)

    def __init__(
        self, manager: QtAds.CDockManager, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._buttons: list[QToolButton] = []
        manager.dockAreasAdded.connect(self._schedule_install)

    def install_now(self) -> None:
        """Добавляет кнопку во все области, где её ещё нет."""
        for title_bar in self._manager.findChildren(QtAds.CDockAreaTitleBar):
            self._install_in(title_bar)

    def _schedule_install(self) -> None:
        """Откладывает установку: область создана, её заголовок ещё собирается."""
        QTimer.singleShot(0, self.install_now)

    def _install_in(self, title_bar: QtAds.CDockAreaTitleBar) -> None:
        """Добавляет кнопку в заголовок области, если её там ещё нет."""
        if title_bar.findChild(QToolButton, PLUS_OBJECT_NAME) is not None:
            return
        button = QToolButton(title_bar)
        button.setObjectName(PLUS_OBJECT_NAME)
        button.setText("+")
        button.setAutoRaise(True)
        button.setToolTip("+")
        button.setFixedSize(18, 18)
        button.clicked.connect(lambda _checked=False, bar=title_bar: self._emit(bar))
        layout = title_bar.layout()
        layout.insertWidget(1, button)
        self._buttons.append(button)

    def _emit(self, title_bar: QtAds.CDockAreaTitleBar) -> None:
        """Передаёт область и позицию нажатой кнопки дальше."""
        area = title_bar.dockAreaWidget()
        if area is None:
            return
        button = title_bar.findChild(QToolButton, PLUS_OBJECT_NAME)
        position = button.mapToGlobal(button.rect().bottomLeft()) if button else None
        self.plusClicked.emit(area, position)
