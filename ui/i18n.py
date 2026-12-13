"""Загрузка Qt-переводов в процессы UI и VIEWER."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

from lang.translator import resolve_language, translation_path

logger = logging.getLogger(__name__)


def install_translator(
    app: QCoreApplication, locale: QLocale | None = None, lang_dir: Path | None = None
) -> QTranslator | None:
    """Устанавливает переводчик для локали пользователя.

    Возвращает установленный QTranslator или None, если перевод не найден.
    """
    if locale is None:
        locale = QLocale.system()
    language = resolve_language(locale.name())
    if language is None:
        logger.warning(
            "Локаль %s не поддерживается, используем исходный язык.", locale.name()
        )
        return None

    qm_path = translation_path(language, lang_dir)
    translator = QTranslator(app)
    if translator.load(str(qm_path)):
        app.installTranslator(translator)
        logger.info("Файл перевода загружен: %s", qm_path.name)
        return translator

    logger.warning("Файл перевода не найден: %s", qm_path)
    return None
