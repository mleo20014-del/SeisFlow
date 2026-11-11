"""Воспроизводитель BUG-011: Python-подкласс CDockComponentsFactory роняет процесс.

Запуск: `python scripts/ui_prototypes/factory_crash_repro.py` (offscreen).
Ожидаемый результат: падение с SIGSEGV и сообщением
`QLayout: Cannot add a null widget to QBoxLayout/`.

Разбор: develop/bugs.md (BUG-011), develop/SIGSEGV.md (раздел 4).
"""

from __future__ import annotations

import sys

import PySide6QtAds as QtAds
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget


class BrokenFactory(QtAds.CDockComponentsFactory):
    """Фабрика с переопределением метода — именно оно вызывает падение."""

    def createDockAreaTitleBar(self, manager, area) -> QtAds.CDockAreaTitleBar:
        """Родной тайтлбар: переопределение должно лишь вернуть объект."""
        return QtAds.CDockAreaTitleBar(manager, area)


def main() -> int:
    """Создаёт менеджер с собственной фабрикой: процесс падает внутри QtAds."""
    app = QApplication(sys.argv[:1])
    window = QMainWindow()
    manager = QtAds.CDockManager(window)
    window.setCentralWidget(manager)
    manager.setComponentsFactory(BrokenFactory())
    dock = QtAds.CDockWidget(manager, "panel")
    dock.setWidget(QWidget())
    manager.addDockWidget(QtAds.DockWidgetArea.CenterDockWidgetArea, dock)
    window.show()
    app.processEvents()
    print("ФАБРИКА ОТРАБОТАЛА БЕЗ ПАДЕНИЯ", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
