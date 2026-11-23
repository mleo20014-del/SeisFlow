"""
main.py — точка входа приложения.

Запуск приложения: инициализация Qt, темы и главного окна (ui/actions).

i18n (D004/D011): механизм Qt Linguist закладывается изначально
  - Язык по умолчанию: RU.
  - Переключение RU/EN НЕ осуществляется. Нужный язык скачивается при установке
  - .qm файлы находятся в lang/.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from lang.translator import install_translator
from ui.hidpi.bootstrap import bootstrap_hidpi
from ui.shapes.main_window import MainWindow
from ui.theme.seisflow_style import SeisFlowStyle
from ui.theme.theme_manager import ThemeManager

logger = logging.getLogger(__name__)


def run() -> int:
    """Запускает приложение и возвращает код завершения цикла событий."""
    logging.basicConfig(level=logging.INFO)

    # HiDPI: профиль выбирается по системному контракту, до создания QApplication.
    bootstrap_hidpi()

    app = QApplication(sys.argv)
    app.setApplicationName("SeisFlow")
    app.setApplicationVersion("0.1")
    app.setOrganizationName("None")

    # Контракт системы: ОС, сессия и экраны. Записывается после создания приложения.
    from system.contract import write_system_contract
    from system.platform import full_profile

    write_system_contract(full_profile())

    install_translator(app)

    # Установка темы и стилей
    theme = ThemeManager()
    app.setStyle(SeisFlowStyle(theme))
    app.setPalette(theme.palette())

    window = MainWindow(theme)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
