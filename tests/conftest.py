"""Глобальная конфигурация pytest SeisFlow.

Отклоняет тесты без маркера из закрытого набора на этапе сбора и задаёт
offscreen-режим для Qt-тестов до импорта PySide6, чтобы прогон был
воспроизводим без графической среды. Логика маркеров вынесена в
`tests/_pytest_markers.py`, чтобы её можно было проверять unit-тестом.
"""

from __future__ import annotations

import os

import pytest

from tests._pytest_markers import ALLOWED_MARKERS, missing_marker_ids

# UI-тесты исполняются в offscreen-режиме (TESTING-expert); переменная задаётся
# до импорта PySide6 тестовыми модулями.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Отклоняет тесты без маркера из закрытого набора."""
    missing = missing_marker_ids(items)
    if missing:
        raise pytest.UsageError(
            "тесты без маркера из закрытого набора ("
            + ", ".join(sorted(ALLOWED_MARKERS))
            + "): "
            + ", ".join(missing)
        )
