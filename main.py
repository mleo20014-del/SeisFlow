"""
main.py — точка входа приложения.

i18n (D004/D011): механизм Qt Linguist закладывается изначально
  - Язык по умолчанию: RU.
  - Переключение RU/EN НЕ осуществляется. Нужный язык скачивается при установке
  - .qm файлы находятся в lang/.
"""

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QLocale, QTranslator
from PySide6.QtGui import QGuiApplication

logger = logging.getLogger(__name__)

# Каталог с .qm файлами переводов — рядом с main.py в корне проекта
I18N_DIR = Path(__file__).parent / "i18n"


def _install_translator(app: QGuiApplication, locale: QLocale | None = None) -> QTranslator | None:
    """
    Устанавливает переводчик для заданной локали.

    Возвращает объект QTranslator (держать в памяти всё время работы приложения).
    Если перевод не найден — приложение работает на исходном языке (EN-source).
    """
    if locale is None:
        locale = QLocale.system()

    lang = locale.name()  # например "ru_RU", "en_US"
    lang_short = lang.split("_")[0]  # "ru", "en"

    # Ищем файл перевода: сначала точное совпадение (ru_RU), затем короткое (ru)
    candidates = [
        I18N_DIR / f"seismic_{lang}.qm",
        I18N_DIR / f"seismic_{lang_short}.qm",
    ]

    translator = QTranslator(app)
    for qm_path in candidates:
        if qm_path.exists() and translator.load(str(qm_path)):
            app.installTranslator(translator)
            return translator

    # Перевод не найден — работаем на source-языке
    logger.warning("Файл перевода не найден в %s, работаем на source-языке", I18N_DIR)
    return None


def main() -> int:
    """Инициализирует Qt-приложение и запускает главный цикл событий."""
    logging.basicConfig(level=logging.INFO)


    # ── ШАГ 1: создать QGuiApplication ──────────────────────────────────────
    app = QGuiApplication(sys.argv)
    app.setApplicationName("SeismicProcessing")
    app.setApplicationVersion("0.1.0")
    app.setOrganizationName("SeismicProject")

    # ── ШАГ 2: установить переводчик (i18n, D004/D011) ───────────────────────
    # По умолчанию — системная локаль (будет RU на системах с locale=ru_RU).
    # Переключение через настройки реализуется в Фазе 2.
    _translator = _install_translator(app)



    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
