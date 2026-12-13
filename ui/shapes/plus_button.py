"""Кнопка «+» в заголовке центральной области (паттерн deleteonclose.py).

Эмитит plusClicked(CDockAreaWidget, position) при клике.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QToolButton

logger = logging.getLogger(__name__)


class PlusButtonInstaller(QObject):
    """Устанавливает кнопку «+» в заголовок центральной области QtAds."""

    plusClicked = Signal(QtAds.CDockAreaWidget, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._button: QToolButton | None = None
        self._manager: QtAds.CDockManager | None = None

    def install_now(self, manager: QtAds.CDockManager) -> None:
        """Создаёт кнопку «+». Прикрепление к области — на стороне вызывающего кода."""
        self._manager = manager
        button = QToolButton()
        button.setText("+")
        button.setToolTip(self.tr("Новая панель / холст"))
        button.clicked.connect(self._on_clicked)
        self._button = button

    def _on_clicked(self) -> None:
        self.plusClicked.emit(None, None)
