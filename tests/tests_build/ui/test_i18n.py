"""Проверки установки Qt-переводов."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication, QLocale

from ui.i18n import install_translator


@pytest.mark.ui
def test_english_translation_loads(qgui_app) -> None:
    translator = install_translator(qgui_app, QLocale("en_US"))
    assert translator is not None
    assert QCoreApplication.translate("MainWindow", "Готово") == "Ready"
    qgui_app.removeTranslator(translator)


@pytest.mark.ui
def test_russian_translation_loads(qgui_app) -> None:
    translator = install_translator(qgui_app, QLocale("ru_RU"))
    assert translator is not None
    assert QCoreApplication.translate("MainWindow", "Готово") == "Готово"
    qgui_app.removeTranslator(translator)


@pytest.mark.ui
def test_unsupported_locale_returns_none(qgui_app) -> None:
    assert install_translator(qgui_app, QLocale("de_DE")) is None
