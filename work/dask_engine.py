"""Dask-слой-исполнитель над вычислительными бэкендами.

Принимает dask-массив (разбитый на чанки) и применяет к каждому чанку
ядро-блок из `work.engine`. Внутри чанка математика выполняется либо NumPy
(`CpuEngine`), либо PyTorch (`GpuEngine`), после чего результат чанка
возвращается в хост-память и собирается в новый ленивый dask-массив.
Материализация происходит только при вызове `.compute()` снаружи.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import dask.array as da
import numpy as np

from work.engine import ComputeEngine

#: Ядро-блок обработки одного чанка: принимает модуль массивов бэкенда
#: (numpy/torch) и массив чанка, возвращает результат той же формы.
Block = Callable[[Any, Any], Any]


def apply_chunk(engine: ComputeEngine, block: Block, chunk: Any) -> np.ndarray:
    """Применить блок-ядро к одному чанку.

    Чанк переводится в массив бэкенда (на GPU — тензор PyTorch),
    обрабатывается ядром на том же устройстве, после чего результат
    возвращается в память как массив NumPy.

    Args:
        engine: Вычислительный бэкенд (CPU или GPU).
        block: Ядро-блок: `(xp, массив чанка) -> результат той же формы`.
        chunk: Чанк dask-массива (NumPy).

    Returns:
        Обработанный чанк в памяти.
    """
    arr = engine.asarray(chunk)
    result = block(engine.xp, arr)
    return engine.to_numpy(result)


def chunked_process(
    engine: ComputeEngine,
    block: Block,
    data: da.Array,
) -> da.Array:
    """Применить блок-ядро к каждому чанку dask-массива.

    Разбивка на чанки не выполняется: массив передаётся уже разрезанным
    вызывающим кодом; формула оптимальных чанков — открытый вопрос
    и вынесена наружу.

    Args:
        engine: Вычислительный бэкенд (CPU или GPU).
        block: Ядро-блок.
        data: Ленивый dask-массив, уже разбитый на чанки вызывающим кодом.

    Returns:
        Новый ленивый dask-массив; материализация — через ``.compute()`` снаружи.
    """
    return da.map_blocks(
        lambda chunk: apply_chunk(engine, block, chunk),
        data,
        dtype=data.dtype,
    )
