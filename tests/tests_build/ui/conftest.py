"""Настройка UI-тестов: платформа offscreen до создания Qt-приложения."""

from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def qgui_app():
    """QGuiApplication, созданный один раз на сессию тестов в offscreen-режиме."""
    import os

    from PySide6.QtGui import QGuiApplication

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication([])
    return app
