"""Проверка ыбора вычислительного бэкенда (CORE-часть).

Принимает строку устройства из контракта задания и возвращает рабочий
экземпляр `work.engine.CpuEngine` или `work.engine.GpuEngine`.
Валидация доступности GPU при явном запросе ``cuda``/``mps`` выполняется
на уровне pydantic-валидатора задания; здесь — только создание экземпляра.
"""

from __future__ import annotations

import logging

from work.engine import ComputeEngine, CpuEngine, GpuEngine

logger = logging.getLogger(__name__)


def get_engine(device: str | None = None) -> ComputeEngine:
    """Вернуть вычислительный бэкенд по строке устройства из контракта.

    Args:
        device: ``cpu``, ``cuda``, ``mps`` либо ``None`` — автоопределение.

    Returns:
        Рабочий экземпляр бэкенда; неизвестная строка даёт CPU-fallback.
    """
    if device in ("cuda", "mps"):
        return GpuEngine(device)
    if device == "cpu":
        return CpuEngine()
    if device is None:
        return GpuEngine()
    logger.warning("Неизвестный бэкенд %r, используется CPU", device)
    return CpuEngine()
