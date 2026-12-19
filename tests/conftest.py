"""Глобальная конфигурация pytest SeisFlow.

Отклоняет тесты без маркера из закрытого набора `pytest.ini` на этапе сбора и
задаёт offscreen-режим для Qt-тестов до импорта PySide6, чтобы прогон был
воспроизводим без графической среды.
"""

from __future__ import annotations

import os

import pytest

# UI-тесты исполняются в offscreen-режиме (TESTING-expert); переменная задаётся
# до импорта PySide6 тестовыми модулями.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _allowed_markers(config: pytest.Config) -> frozenset[str]:
    """Извлекает имена маркеров из секции `markers` файла `pytest.ini`."""
    raw = config.getini("markers")
    return frozenset(line.split(":", 1)[0].strip() for line in raw if line.strip())


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Отклоняет тесты без маркера из закрытого набора `pytest.ini`."""
    allowed = _allowed_markers(config)
    missing = [
        item.nodeid
        for item in items
        if not {m.name for m in item.iter_markers()}.intersection(allowed)
    ]
    if missing:
        raise pytest.UsageError(
            "тесты без маркера из закрытого набора ("
            + ", ".join(sorted(allowed))
            + "): "
            + ", ".join(missing)
        )


@pytest.fixture(scope="session")
def qgui_app():
    """QGuiApplication, созданный один раз на сессию тестов в offscreen-режиме."""
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication([])
    return app
