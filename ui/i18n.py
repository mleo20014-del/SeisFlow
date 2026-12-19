"""Загрузка Qt-переводов в процессы UI и VIEWER."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

from lang.translator import (
    TRANSLATION_LANGUAGES,
    resolve_language,
    translation_path,
)

logger = logging.getLogger(__name__)


def install_translator(
    app: QCoreApplication, locale: QLocale | None = None, lang_dir: Path | None = None
) -> QTranslator | None:
    """Устанавливает Qt-переводчик только для языков перевода (`en`).

    Исходный язык интерфейса в коде — русский: для `ru*` и прочих локалей
    переводчик не устанавливается, `tr()` возвращает исходные русские строки.
    """
    if locale is None:
        locale = QLocale.system()
    language = resolve_language(locale.name())
    if language not in TRANSLATION_LANGUAGES:
        logger.info(
            "Локаль %s использует исходный язык интерфейса без QTranslator.",
            locale.name(),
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
