"""Логика обязательных маркеров pytest SeisFlow.

Каждый тест обязан иметь маркер из закрытого набора (`pytest.ini`). Проверка
выполняется на этапе сбора, поэтому немаркированный тест не может молча
выпасть из выборки `pytest -m "..."` на приёмке.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

#: Закрытый набор маркеров (дублирует `pytest.ini`; синхронизируется тестом).
ALLOWED_MARKERS: frozenset[str] = frozenset(
    {"unit", "contract", "integration", "faults", "ui", "perf", "gpu"}
)


def missing_marker_ids(items: Iterable[Any]) -> list[str]:
    """Идентификаторы тестов без маркера из закрытого набора."""
    missing: list[str] = []
    for item in items:
        names = {marker.name for marker in item.iter_markers()}
        if not names.intersection(ALLOWED_MARKERS):
            missing.append(item.nodeid)
    return missing
