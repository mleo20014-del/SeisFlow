"""Вычислительные бэкенды (CPU/NumPy и GPU/PyTorch).

Все ядра пишутся один раз поверх минимального интерфейса ``ComputeEngine``:
NumPy и PyTorch совпадают по именам большинства функций (fft.rfft, exp, sqrt,
linalg.solve), различаются только созданием массивов и переносом данных.
Вызовы Intel MKL / omsps_fft из оригинала заменены на эти функции.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

import numpy as np
from numpy.typing import NDArray

type Array = Any

logger = logging.getLogger(__name__)


class ComputeEngine(ABC):
    """Абстрактный вычислительный бэкенд для математики одного чанка."""

    name: str = "abstract"

    @property
    @abstractmethod
    def xp(self) -> Any:
        """Модуль массивов (``numpy`` или ``тензоры torch``)."""

    @abstractmethod
    def asarray(self, data: Any, dtype: str = "float32") -> Array:
        """Преобразовать данные в массив бэкенда.

        Args:
            data: Входные данные.
            dtype: Имя типа (``float32``, ``float64``, ``complex64``...).

        Returns:
            Массив бэкенда.
        """

    @abstractmethod
    def to_numpy(self, data: Array) -> NDArray[Any]:
        """Вернуть массив NumPy на хосте."""

    def arange(self, n: int, dtype: str = "float32") -> Array:
        """Аналог ``arange`` для бэкенда."""
        return self.asarray(np.arange(n), dtype)


class CpuEngine(ComputeEngine):
    """Вычислительный бэкенд на CPU с использованием NumPy."""

    name = "cpu"

    @property
    def xp(self) -> Any:
        return np

    def asarray(self, data: Any, dtype: str = "float32") -> NDArray[Any]:
        """Выполнить приведение к массиву NumPy.

        Args:
            data: Входные данные (массив или вектор).
            dtype: Тип данных NumPy.

        Returns:
            Массив NumPy.
        """
        return np.asarray(data, dtype=dtype)

    def to_numpy(self, data: Array) -> NDArray[Any]:
        return np.asarray(data)


class GpuEngine(ComputeEngine):
    """Вычислительный бэкенд на GPU с использованием PyTorch или Cupy.

    Устройство задаётся строкой ``cuda`` (для NVIDIA видеокарт с CUDA ядрами), ``mps`` (Apple Silicon)
    либо ``cpu`` (fallback).
    """

    name = "gpu"

    def __init__(self, device: str | None = None) -> None:
        import torch

        self._torch = torch
        if device is None:
            if torch.cuda.is_available():
                device = "cuda"
            elif torch.backends.mps.is_available():
                device = "mps"
            else:
                logger.warning("GPU недоступны, используется CPU")
                device = "cpu"
        self.device = device

    @property
    def xp(self) -> Any:
        return self._torch

    def asarray(self, data: Any, dtype: str = "float32") -> Any:
        """Выполнить перенос данных в тензор PyTorch или Cupy на устройство.

        Args:
            data: Входные данные (NumPy, список, тензор).
            dtype: Имя типа torch.

        Returns:
            Тензор на для вычислений на видеокарте.
        """
        t = getattr(self._torch, dtype)
        if isinstance(data, self._torch.Tensor):
            return data.to(device=self.device, dtype=t)
        return self._torch.as_tensor(np.asarray(data), dtype=t, device=self.device)

    def to_numpy(self, data: Array) -> NDArray[Any]:
        return data.detach().cpu().numpy()
