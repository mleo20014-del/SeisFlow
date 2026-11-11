"""Тесты вычислительных бэкендов (``work/engine.py``) и dask-слоя (``work/dask_engine.py``).

Проверяются на примере одномерной свёртки в режиме ``same`` через быстрое
преобразование Фурье::

    y = irfft(rfft(x, n=L) * rfft(h, n=L), n=L)[start:start + n]

Эталон — ``numpy.convolve(x, h, mode='same')``.

"""

from __future__ import annotations

import logging

import dask.array as da
import numpy as np
import pytest
import torch

from work.dask_engine import apply_chunk, chunked_process
from work.engine import ComputeEngine, CpuEngine, GpuEngine

logger = logging.getLogger(__name__)

#: Допуск при сравнении результатов бэкендов с эталоном NumPy.
TOLERANCE = 1e-5
ATOL = 1e-8

#: Длина тестового сигнала и ядро свёртки.
SIGNAL_LEN = 64
KERNEL = np.array([0.25, 0.5, 0.25], dtype=np.float32)


def conv_same_block(xp, chunk, kernel):
    """Ядро свёртки same-режима через БПФ для одного чанка.

    Работает одинаково с модулем ``numpy`` и с модулем ``torch`` — именно
    такое ядро передаётся в ``Block``-типизированные функции dask-слоя.

    Args:
        xp: Модуль массивов бэкенда (``numpy`` или ``torch``).
        chunk: Чанк данных (1D).
        kernel: Ядро свёртки (1D, короче чанка).

    Returns:
        Результат свёртки той же длины, что и чанк.
    """
    n = chunk.shape[-1]
    m = kernel.shape[0]
    L = n + m - 1
    start = (L - n) // 2
    y = xp.fft.irfft(xp.fft.rfft(chunk, n=L) * xp.fft.rfft(kernel, n=L), n=L)
    return y[start : start + n]


def _reference_convolve(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Эталонная свёртка same-режима на NumPy."""
    return np.convolve(x, h, mode="same")


@pytest.fixture(params=["cpu", "gpu"])
def engine(request) -> ComputeEngine:
    """Вычислительный бэкенд для параметризованных тестов.

    * ``cpu``      — ``CpuEngine`` (NumPy).
    * ``gpu``  — ``GpuEngine(device='cuda/mps')``.
    """
    if request.param == "cpu":
        return CpuEngine()
    if request.param == "gpu":
        return GpuEngine(device="cuda")
    raise ValueError(f"Неизвестный параметр фикстуры: {request.param}")


# ───────────────────────────── engine.py ──────────────────────────────


def test_cpu_engine_round_trip_preserves_values() -> None:
    """``asarray`` → ``to_numpy`` сохраняет значения и форму массива."""
    engine = CpuEngine()
    
    assert engine.name == "cpu"
    assert engine.xp is np

    data = np.linspace(0.0, 1.0, 16, dtype=np.float32)

    arr = engine.asarray(data, dtype="float32")
    back = engine.to_numpy(arr)

    assert back.shape == data.shape
    assert np.allclose(back, data, rtol=TOLERANCE, atol=ATOL)


def test_gpu_engine_round_trip_preserves_values() -> None:
    """``GpuEngine(device='cpu')`` корректно выполняет round-trip массива."""
    engine = GpuEngine(device="cuda")

    assert engine.name == "gpu"
    assert engine.xp is torch

    data = np.linspace(0.0, 1.0, 16, dtype=np.float32)

    arr = engine.asarray(data, dtype="float32")
    back = engine.to_numpy(arr)

    assert back.shape == data.shape
    assert np.allclose(back, data, rtol=TOLERANCE, atol=ATOL)


# ──────────────────── CPU  ─────────────────────────────────────────────


def test_apply_chunk_single_chunk_matches_reference() -> None:
    """``apply_chunk`` на одном чанке совпадает с эталоном NumPy."""
    engine = CpuEngine()
    x = np.linspace(0.0, 1.0, SIGNAL_LEN, dtype=np.float32)
    expected = _reference_convolve(x, KERNEL)

    result = apply_chunk(engine, lambda xp, c: conv_same_block(xp, c, KERNEL), x)

    assert isinstance(result, np.ndarray)
    assert result.shape == expected.shape
    assert np.allclose(result, expected, rtol=TOLERANCE, atol=ATOL)


# ──────────────────── GPU/CUDA (только при наличии железа) ─────────────


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA недоступна")
def test_cuda_engine_matches_numpy() -> None:
    """Реальный CUDA-бэкенд считает свёртку в допуске к эталону NumPy."""
    engine = GpuEngine(device="cuda")
    x = np.linspace(0.0, 1.0, SIGNAL_LEN, dtype=np.float32)
    expected = _reference_convolve(x, KERNEL)

    result = conv_same_block(engine.xp, engine.asarray(x), engine.asarray(KERNEL))
    result = engine.to_numpy(result)

    assert engine.name == "gpu"
    assert result.shape == expected.shape
    assert np.allclose(result, expected, rtol=TOLERANCE, atol=ATOL)


def test_chunked_process_single_chunk_matches_reference() -> None:
    """``chunked_process`` с одним чанком совпадает с эталоном NumPy."""
    engine = CpuEngine()
    x = np.linspace(0.0, 1.0, SIGNAL_LEN, dtype=np.float32)
    expected = _reference_convolve(x, KERNEL)
    data = da.from_array(x, chunks=(SIGNAL_LEN,))

    result = chunked_process(
        engine,
        lambda xp, c: conv_same_block(xp, c, KERNEL),
        data,
    ).compute()

    assert isinstance(result, np.ndarray)
    assert result.shape == expected.shape
    assert np.allclose(result, expected, rtol=TOLERANCE, atol=ATOL)


def test_chunked_process_multi_chunk_applies_block_per_chunk() -> None:
    """``chunked_process`` применяет блок к каждому чанку независимо.

    Разбивка на чанки не добавляет оверлэп/хало, поэтому результат на границах
    чанков отличается от глобального эталона ``np.convolve(same)`` — это
    известное ограничение ``map_blocks`` без оверлэпа (разбивка остаётся за
    вызывающим кодом, см. документацию ``work.dask_engine``). Тест проверяет
    только то, что каждый выходной чанк равен свёртке соответствующего
    входного чанка, т.о. блок применяется корректно на чанк.
    """
    engine = CpuEngine()
    x = np.linspace(0.0, 1.0, SIGNAL_LEN, dtype=np.float32)
    chunk_size = SIGNAL_LEN // 2
    data = da.from_array(x, chunks=(chunk_size, chunk_size))

    result = chunked_process(
        engine,
        lambda xp, c: conv_same_block(xp, c, KERNEL),
        data,
    ).compute()

    assert result.shape == x.shape
    assert result.dtype == x.dtype
    for i in range(data.numblocks[0]):
        sl = slice(i * chunk_size, (i + 1) * chunk_size)
        expected = conv_same_block(np, x[sl], KERNEL)
        assert np.allclose(result[sl], expected, rtol=TOLERANCE, atol=ATOL), (
            f"чанк {i} не совпадает со свёрткой входного чанка"
        )


def test_chunked_process_preserves_shape_and_dtype() -> None:
    """``chunked_process`` сохраняет форму и dtype исходного массива."""
    engine = CpuEngine()
    x = np.linspace(0.0, 1.0, SIGNAL_LEN, dtype=np.float32)
    data = da.from_array(x, chunks=(SIGNAL_LEN // 4,))

    result = chunked_process(
        engine,
        lambda xp, c: conv_same_block(xp, c, KERNEL),
        data,
    ).compute()

    assert result.shape == x.shape
    assert result.dtype == x.dtype



