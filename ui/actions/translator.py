"""Установка переводчика приложения (ui/actions).

Файлы .qm лежат в /lang. Язык по умолчанию — системная локаль.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QLocale, QTranslator
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
I18N_DIR = PROJECT_ROOT / "lang"


def install_translator(
    app: QApplication, locale: QLocale | None = None
) -> QTranslator | None:
    """Устанавливает переводчик для локали пользователя.

    Возвращает установленный QTranslator или None, если перевода нет.
    """
    if locale is None:
        locale = QLocale.system()
    lang = locale.name()
    lang_short = lang.split("_")[0]
    candidates = [
        I18N_DIR / f"seismic_{lang}.qm",
        I18N_DIR / f"seismic_{lang_short}.qm",
    ]

    translator = QTranslator(app)
    for qm_path in candidates:
        if qm_path.exists() and translator.load(str(qm_path)):
            app.installTranslator(translator)
            logger.info("Файл перевода загружен: %s", qm_path.name)
            return translator

    logger.warning("Файл перевода не найден в %s, работаем на source-языке", I18N_DIR)
    return None
