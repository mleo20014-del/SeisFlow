"""Спайк 0.2.1.1: CuPy <-> torch через DLPack, pylops и правило устройств.

Проверяет утверждения ARCHITECT.md §8 «Процедуры, pylops и устройства»:

* A — обмен torch <-> CuPy через DLPack без копии;
* B — что возвращает оператор pylops, если ему передать тензор torch;
* C — операторы pylops на CuPy против CPU-эталона (rtol <= 1e-4);
* D — полный путь блока torch -> pylops(CuPy) -> torch без выхода на CPU;
* E — машина без CUDA: DEVICE_FALLBACK без исключения, DEVICE_UNAVAILABLE при strict.

Скрипт самостоятельный и не является продуктовым кодом: коды ошибок здесь
только строки отчёта, контракты появятся в Issue 1.1.1.1 и 1.2.2.1.

Запуск::

    uv run python develop/spikes/0.2.1.1/dlpack_pylops.py --report /tmp/report.json
    CUDA_VISIBLE_DEVICES="" uv run python develop/spikes/0.2.1.1/dlpack_pylops.py
    uv run python develop/spikes/0.2.1.1/dlpack_pylops.py --force-no-cuda
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import statistics
import sys
import threading
import time
import warnings
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import pylops
import scipy.signal
import torch
from pylops.signalprocessing import FFT, FFT2D, Convolve1D

try:  # на macOS cupy не устанавливается
    import cupy as cp
except ImportError:  # pragma: no cover - зависит от платформы
    cp = None

logger = logging.getLogger("spike.dlpack_pylops")

PASS, FAIL, SKIP, INFO = "PASS", "FAIL", "SKIP", "INFO"
PACKAGES = (
    "pylops", "cupy-cuda13x", "torch", "numpy", "scipy", "numba", "cuda-bindings",
    "cuda-core", "multidimio", "icechunk", "zarr", "xarray", "dask",
)  # fmt: skip
MB = 1 << 20


@dataclass
class CheckResult:
    """Результат одной проверки спайка."""

    check: str
    title: str
    status: str
    details: dict[str, Any] = field(default_factory=dict)


class DeviceUnavailableError(RuntimeError):
    """Прототип ошибки DEVICE_UNAVAILABLE (в продукте — типизированное исключение)."""

    error_code = "DEVICE_UNAVAILABLE"


# --------------------------------------------------------------------------
# Окружение и синтетика
# --------------------------------------------------------------------------


def cuda_available() -> bool:
    """Возвращает True, если CUDA доступна и torch, и CuPy."""
    if cp is None:
        return False
    try:
        return bool(torch.cuda.is_available() and cp.cuda.runtime.getDeviceCount() > 0)
    except Exception:  # noqa: BLE001 - любое исключение драйвера означает «нет CUDA»
        logger.debug("CUDA недоступна: сбой драйвера", exc_info=True)
        return False


def environment() -> dict[str, Any]:
    """Собирает версии пакетов и факты об устройстве."""
    versions: dict[str, str | None] = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    env: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "versions": versions,
        "cuda_available": cuda_available(),
        "mps_available": bool(torch.backends.mps.is_available()),
    }
    if env["cuda_available"]:
        env["gpu"] = torch.cuda.get_device_name(0)
        env["gpu_total_mb"] = torch.cuda.get_device_properties(0).total_memory // MB
    return env


def synthetic(ntr: int, nt: int, dt: float, seed: int) -> np.ndarray:
    """Строит профиль из гармоник 10 + 35 + 85 Гц со случайной фазой на трассу."""
    rng = np.random.default_rng(seed)
    phase = rng.uniform(0, 2 * np.pi, size=(ntr, 1))
    time_axis = np.arange(nt) * dt
    data = np.zeros((ntr, nt))
    for freq in (10.0, 35.0, 85.0):
        data += np.sin(2 * np.pi * freq * time_axis[None, :] + phase)
    return data.astype(np.float32)


def bandpass_reference(
    data: np.ndarray, dt: float, f_lo: float, f_hi: float
) -> np.ndarray:
    """CPU-эталон полосового фильтра: маска на rfft, float64."""
    freqs = np.fft.rfftfreq(data.shape[-1], dt)
    mask = (freqs >= f_lo) & (freqs <= f_hi)
    spec = np.fft.rfft(data.astype(np.float64), axis=-1)
    return np.fft.irfft(spec * mask, n=data.shape[-1], axis=-1)


def pylops_rfft_reference(data: np.ndarray) -> np.ndarray:
    """Независимый эталон rfft в конвенции pylops (real=True, norm=ortho).

    pylops умножает внутренние бины на sqrt(2), чтобы оператор был унитарным
    на вещественных данных (энергия сохраняется); DC и Найквист не меняются.
    Чистый ``rfft(norm="ortho")`` отличается от pylops ровно на этот множитель.
    """
    spec = np.fft.rfft(data.astype(np.float64), axis=-1, norm="ortho")
    spec[..., 1 : 1 + (data.shape[-1] - 1) // 2] *= np.sqrt(2.0)
    return spec


def rel_err(value: np.ndarray, reference: np.ndarray) -> float:
    """Относительная ошибка по норме: ||value - reference|| / ||reference||."""
    ref = np.asarray(reference)
    return float(np.linalg.norm(np.asarray(value) - ref) / np.linalg.norm(ref))


class PeakRss:
    """Контекст: фоновый сэмплер пика RSS процесса."""

    def __init__(self, interval: float = 0.01) -> None:
        self._proc = psutil.Process()
        self._interval = interval
        self._stop = threading.Event()
        self.peak = 0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _total_rss(self) -> int:
        """RSS процесса и его потомков."""
        total = self._proc.memory_info().rss
        for child in self._proc.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.NoSuchProcess:  # потомок завершился между обходом и чтением
                continue
        return total

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak, self._total_rss())
            time.sleep(self._interval)

    def __enter__(self) -> PeakRss:
        self.peak = self._total_rss()
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self.peak = max(self.peak, self._total_rss())


# --------------------------------------------------------------------------
# A. DLPack без копии
# --------------------------------------------------------------------------


def _shares_memory_t2c(tensor: torch.Tensor, other: Any) -> dict[str, Any]:
    """Сравнивает адреса и проверяет запись с одной стороны на другой."""
    same_ptr = tensor.data_ptr() == other.data.ptr
    flat_t = tensor.reshape(-1) if tensor.is_contiguous() else tensor
    marker = 12345.0
    other[(0,) * other.ndim] = marker
    torch.cuda.synchronize()
    seen = bool(tensor[(0,) * tensor.ndim].real.item() == marker)
    return {
        "same_ptr": same_ptr,
        "write_visible": seen,
        "strides_equal": tuple(s * tensor.element_size() for s in tensor.stride()) == tuple(other.strides),
        "contiguous_in": bool(flat_t.is_contiguous()),
    }  # fmt: skip


def check_a_cases() -> list[CheckResult]:
    """A1: torch -> CuPy и CuPy -> torch для разных dtype и раскладок."""
    base = torch.randn(512, 1000, device="cuda")
    cases: dict[str, torch.Tensor] = {
        "float32_contiguous": base.clone(),
        "float32_stride2": base.clone()[::2],
        "float32_transposed": base.clone().T,
        "complex64_contiguous": torch.randn(
            512, 500, device="cuda", dtype=torch.complex64
        ),
    }
    results = []
    for name, tensor in cases.items():
        to_cupy = cp.from_dlpack(tensor)
        t2c = _shares_memory_t2c(tensor, to_cupy)
        back = torch.from_dlpack(to_cupy)
        c2t_same_ptr = back.data_ptr() == to_cupy.data.ptr
        # pylops принимает плоский вектор: ravel() на не-contiguous копирует
        t2c["ravel_is_copy"] = to_cupy.ravel().data.ptr != to_cupy.data.ptr
        ok = t2c["same_ptr"] and t2c["write_visible"] and c2t_same_ptr
        results.append(
            CheckResult(
                "A",
                f"DLPack {name}",
                PASS if ok else FAIL,
                {**t2c, "c2t_same_ptr": c2t_same_ptr},
            )
        )
    return results


def check_a_streams() -> list[CheckResult]:
    """A2: данные корректны, если производитель работает на не-нулевом stream."""
    n = 1 << 22
    side = torch.cuda.Stream()
    with torch.cuda.stream(side):
        heavy = torch.randn(3072, 3072, device="cuda")
        for _ in range(8):  # длинная асинхронная работа перед fill_
            heavy = heavy @ heavy / 3072.0
        tensor = torch.empty(n, device="cuda")
        tensor.fill_(7.0)
    exported = cp.from_dlpack(tensor)  # протокол DLPack синхронизирует stream'ы
    got = float(exported.sum())
    ok_t2c = got == 7.0 * n
    # Контроль: тот же адрес без рукопожатия DLPack, поведение не гарантировано.
    with torch.cuda.stream(side):
        tensor2 = torch.empty(n, device="cuda")
        for _ in range(8):
            heavy = heavy @ heavy / 3072.0
        tensor2.fill_(7.0)
    mem = cp.cuda.UnownedMemory(tensor2.data_ptr(), n * 4, tensor2)
    raw = cp.ndarray((n,), cp.float32, cp.cuda.MemoryPointer(mem, 0))
    control = float(raw.sum())
    torch.cuda.synchronize()
    stale = control != 7.0 * n
    # Обратное направление: CuPy на собственном stream, torch читает на текущем.
    # Явной синхронизации stream'а CuPy нет: порядок обязан обеспечить DLPack.
    with cp.cuda.Stream():
        src = cp.ones((2048, 2048), cp.float32)
        for _ in range(6):
            src = src @ src / 2048.0
        src *= 3.0
        back = torch.from_dlpack(src)
    got_back = float(back.sum())
    expected = 3.0 * 2048 * 2048
    ok_c2t = abs(got_back - expected) <= 1e-4 * expected
    return [
        CheckResult("A", "DLPack torch(stream) -> CuPy", PASS if ok_t2c else FAIL, {"sum": got, "expected": 7.0 * n}),
        CheckResult("A", "DLPack CuPy(stream) -> torch", PASS if ok_c2t else FAIL, {"sum": got_back, "expected_sum": expected}),
        CheckResult("A", "Контроль без рукопожатия DLPack", INFO, {"stale_read_observed": stale, "sum": control}),
    ]  # fmt: skip


# --------------------------------------------------------------------------
# B. pylops и тензор torch
# --------------------------------------------------------------------------


def _try_apply(op: Any, vec: Any) -> dict[str, Any]:
    """Применяет оператор и возвращает тип результата или текст исключения."""
    try:
        out = op @ vec
    except Exception as exc:  # noqa: BLE001 - фиксируем любое поведение
        return {
            "result": "exception",
            "type": type(exc).__name__,
            "message": str(exc)[:160],
        }
    return {"result": "ok", "type": f"{type(out).__module__}.{type(out).__name__}"}


def check_b(cuda: bool) -> list[CheckResult]:
    """B: поведение pylops на тензорах torch (CPU и CUDA)."""
    ntr, nt = 8, 256
    fft = FFT(dims=(ntr, nt), axis=-1, real=True, dtype=np.float32, engine="numpy")
    mat = pylops.MatrixMult(
        np.random.default_rng(0).standard_normal((16, 64)).astype(np.float32)
    )
    conv = Convolve1D(
        (ntr, nt), h=np.ones(5, np.float32) / 5, offset=2, axis=-1, dtype=np.float32
    )
    ops = {
        "FFT": (fft, ntr * nt),
        "MatrixMult": (mat, 64),
        "Convolve1D": (conv, ntr * nt),
    }
    results = []
    for name, (op, size) in ops.items():
        details = {"cpu_tensor": _try_apply(op, torch.randn(size))}
        if cuda:
            details["cuda_tensor"] = _try_apply(op, torch.randn(size, device="cuda"))
        results.append(CheckResult("B", f"pylops {name} @ torch.Tensor", INFO, details))
    return results


# --------------------------------------------------------------------------
# C. pylops на CuPy против CPU-эталона
# --------------------------------------------------------------------------


def _compare(
    name: str, gpu: Any, cpu: np.ndarray, ref: np.ndarray, rtol: float
) -> CheckResult:
    """Сравнивает результат GPU с эталоном и CPU-pylops; проверяет тип результата."""
    is_cupy = isinstance(gpu, cp.ndarray)
    host = cp.asnumpy(gpu) if is_cupy else np.asarray(gpu)
    err_ref = rel_err(host, ref)
    err_cpu = rel_err(host, cpu)
    ok = is_cupy and err_ref <= rtol and err_cpu <= rtol
    details = {"stays_on_gpu": is_cupy, "dtype": str(host.dtype), "rel_err_vs_reference": err_ref, "rel_err_vs_pylops_cpu": err_cpu, "rtol": rtol}  # fmt: skip
    return CheckResult("C", name, PASS if ok else FAIL, details)


def check_c(rtol: float, dt: float, nt: int, ntr: int, seed: int) -> list[CheckResult]:
    """C: FFT, FFT2D, Convolve1D, MatrixMult и BPFILTER на CuPy против CPU."""
    data = synthetic(ntr, nt, dt, seed)
    results = []
    # FFT 1D (rfft вдоль времени, нормировка ortho)
    kw: dict[str, Any] = {
        "dims": (ntr, nt),
        "axis": -1,
        "real": True,
        "dtype": np.float32,
        "engine": "numpy",
    }
    op = FFT(**kw)
    ref = pylops_rfft_reference(data)
    cpu = (op @ data.ravel()).reshape(op.dimsd)
    gpu = (op @ cp.asarray(data).ravel()).reshape(op.dimsd)
    results.append(_compare("FFT 1D (rfft)", gpu, cpu, ref, rtol))
    # FFT 2D
    cdata = data.astype(np.complex64)
    op2 = FFT2D(dims=(ntr, nt), dtype=np.complex64)
    ref2 = np.fft.fft2(cdata.astype(np.complex128), norm="ortho")
    cpu2 = (op2 @ cdata.ravel()).reshape(ntr, nt)
    gpu2 = (op2 @ cp.asarray(cdata).ravel()).reshape(ntr, nt)
    results.append(_compare("FFT2D", gpu2, cpu2, ref2, rtol))
    # Свёртка вдоль времени
    h = scipy.signal.windows.hann(11).astype(np.float32)
    h /= h.sum()
    opc = Convolve1D((ntr, nt), h=h, offset=5, axis=-1, dtype=np.float32)
    refc = scipy.signal.convolve(
        data.astype(np.float64), h.astype(np.float64)[None, :], mode="same"
    )
    cpuc = (opc @ data.ravel()).reshape(ntr, nt)
    gpuc = (opc @ cp.asarray(data).ravel()).reshape(ntr, nt)
    results.append(_compare("Convolve1D (hann 11)", gpuc, cpuc, refc, rtol))
    # MatrixMult
    mat = np.random.default_rng(seed).standard_normal((256, 512)).astype(np.float32)
    vec = np.random.default_rng(seed + 1).standard_normal(512).astype(np.float32)
    opm_cpu, opm_gpu = pylops.MatrixMult(mat), pylops.MatrixMult(cp.asarray(mat))
    refm = mat.astype(np.float64) @ vec.astype(np.float64)
    results.append(
        _compare("MatrixMult", opm_gpu @ cp.asarray(vec), opm_cpu @ vec, refm, rtol)
    )
    results.append(_check_bandpass_c(data, dt, rtol))
    return results


def bandpass_operator(
    dims: tuple[int, int], dt: float, f_lo: float, f_hi: float, xp: Any
) -> Any:
    """Полосовой фильтр на pylops: FFT.H @ Diagonal(mask) @ FFT, массивы модуля xp."""
    fft = FFT(dims=dims, axis=-1, real=True, dtype=np.float32, engine="numpy")
    freqs = np.fft.rfftfreq(dims[-1], dt)
    mask = ((freqs >= f_lo) & (freqs <= f_hi)).astype(np.complex64)
    diag = pylops.Diagonal(
        xp.asarray(mask), dims=fft.dimsd, axis=-1, dtype=np.complex64
    )
    return fft.H @ diag @ fft


def _check_bandpass_c(data: np.ndarray, dt: float, rtol: float) -> CheckResult:
    """BPFILTER 20-60 Гц обязан оставить одну гармонику 35 Гц (SEISMIC-expert)."""
    ntr, nt = data.shape
    expected = bandpass_reference(data, dt, 20.0, 60.0)
    cpu = (bandpass_operator((ntr, nt), dt, 20.0, 60.0, np) @ data.ravel()).reshape(
        ntr, nt
    )
    gpu = (
        bandpass_operator((ntr, nt), dt, 20.0, 60.0, cp) @ cp.asarray(data).ravel()
    ).reshape(ntr, nt)
    result = _compare(
        "BPFILTER 20-60 Гц (FFT.H @ Diag @ FFT)", gpu, cpu, expected, rtol
    )
    # Независимая проверка: спектр результата содержит только 35 Гц.
    spec = np.abs(np.fft.rfft(cp.asnumpy(gpu), axis=-1)).mean(axis=0)
    freqs = np.fft.rfftfreq(nt, dt)
    peak = float(freqs[int(np.argmax(spec))])
    leak = float(spec[np.abs(freqs - 35.0) > 1.0].max() / spec.max())
    result.details.update({"peak_hz": peak, "max_leak_vs_peak": leak})
    if abs(peak - 35.0) > 1e-6 or leak > rtol:
        result.status = FAIL
    return result


# --------------------------------------------------------------------------
# D. torch -> pylops(CuPy) -> torch
# --------------------------------------------------------------------------


def _count_events(prof: Any) -> dict[str, int]:
    """Считает копии память-устройство и ядра CUDA по событиям профайлера."""
    counts = {"memcpy_htod": 0, "memcpy_dtoh": 0, "memcpy_dtod": 0, "cuda_kernels": 0}
    for event in prof.events():
        if event.device_type != torch.autograd.DeviceType.CUDA:
            continue
        name = event.name
        if name.startswith("Memcpy HtoD"):
            counts["memcpy_htod"] += 1
        elif name.startswith("Memcpy DtoH"):
            counts["memcpy_dtoh"] += 1
        elif name.startswith("Memcpy DtoD"):
            counts["memcpy_dtod"] += 1
        elif not name.startswith("Memset"):
            counts["cuda_kernels"] += 1
    return counts


def _timed(fn: Callable[[], Any], repeats: int, warmup: int, sync: bool) -> list[float]:
    """Измеряет время вызовов fn после прогрева; sync — синхронизация CUDA."""
    samples = []
    for i in range(warmup + repeats):
        if sync:
            torch.cuda.synchronize()
        start = time.perf_counter()
        fn()
        if sync:
            torch.cuda.synchronize()
        if i >= warmup:
            samples.append(time.perf_counter() - start)
    return samples


def _control_host_roundtrip(block: torch.Tensor) -> dict[str, int]:
    """Контроль детектора: заведомый путь через хост обязан дать HtoD и DtoH."""
    with torch.profiler.profile(
        activities=[
            torch.profiler.ProfilerActivity.CPU,
            torch.profiler.ProfilerActivity.CUDA,
        ]
    ) as prof:
        torch.from_numpy(block.cpu().numpy()).cuda()
        torch.cuda.synchronize()
    return _count_events(prof)


def check_d_block(block_mb: int, args: argparse.Namespace) -> CheckResult:
    """D: путь блока заданного размера целиком на GPU; копии, время, память."""
    nt = args.nt
    ntr = block_mb * MB // 4 // nt
    host = synthetic(ntr, nt, args.dt, args.seed)
    cp.get_default_memory_pool().free_all_blocks()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    op = bandpass_operator((ntr, nt), args.dt, 20.0, 60.0, cp)
    block = torch.from_numpy(host).cuda()  # загрузка входа вне измеряемого пути
    free_before = torch.cuda.mem_get_info()[0]
    ptrs: dict[str, Any] = {}

    def gpu_path() -> torch.Tensor:
        exported = cp.from_dlpack(block)
        out = op @ exported.ravel()
        result = torch.from_dlpack(out).reshape(ntr, nt)
        ptrs.update(
            in_same=exported.data.ptr == block.data_ptr(),
            out_same=result.data_ptr() == out.data.ptr,
        )
        return result

    with PeakRss() as rss:
        samples = _timed(gpu_path, args.repeats, args.warmup, sync=True)
    with torch.profiler.profile(
        activities=[
            torch.profiler.ProfilerActivity.CPU,
            torch.profiler.ProfilerActivity.CUDA,
        ]
    ) as prof:
        result = gpu_path()
        torch.cuda.synchronize()
    counts = _count_events(prof)
    free_after = torch.cuda.mem_get_info()[0]
    expected = bandpass_reference(host, args.dt, 20.0, 60.0)
    err = rel_err(result.cpu().numpy(), expected)
    cpu_op = bandpass_operator((ntr, nt), args.dt, 20.0, 60.0, np)
    cpu_samples = _timed(
        lambda: cpu_op @ host.ravel(), min(args.repeats, 3), 1, sync=False
    )
    details = {
        "block_mb": block_mb, "shape": [ntr, nt], "rel_err_vs_reference": err,
        "gpu_p50_ms": statistics.median(samples) * 1e3, "cpu_pylops_p50_ms": statistics.median(cpu_samples) * 1e3,
        "rss_peak_mb": rss.peak // MB, "device_used_after_mb": (free_before - free_after) // MB,
        "torch_peak_allocated_mb": torch.cuda.max_memory_allocated() // MB,
        "cupy_pool_total_mb": cp.get_default_memory_pool().total_bytes() // MB,
        "dlpack_in_zero_copy": ptrs["in_same"], "dlpack_out_zero_copy": ptrs["out_same"], **counts,
    }  # fmt: skip
    details["control_host_roundtrip"] = _control_host_roundtrip(block)
    host_copies = counts["memcpy_htod"] + counts["memcpy_dtoh"]
    control = details["control_host_roundtrip"]
    detector_works = control["memcpy_htod"] > 0 and control["memcpy_dtoh"] > 0
    ok = (
        detector_works
        and err <= args.rtol
        and host_copies == 0
        and ptrs["in_same"]
        and ptrs["out_same"]
        and counts["cuda_kernels"] > 0
    )
    return CheckResult(
        "D",
        f"torch -> pylops(CuPy) -> torch, блок {block_mb} МБ",
        PASS if ok else FAIL,
        details,
    )


# --------------------------------------------------------------------------
# E. Правило устройств: DEVICE_FALLBACK / DEVICE_UNAVAILABLE
# --------------------------------------------------------------------------


def run_bandpass(
    data: np.ndarray, dt: float, requested: str, strict: bool, no_cuda: bool
) -> dict[str, Any]:
    """Прототип правила ARCHITECT.md §8: запрошенное и фактическое устройство.

    ``no_cuda`` имитирует машину без CUDA (флаг --force-no-cuda или тест E).
    """
    gpu_ok = requested == "gpu" and not no_cuda and cuda_available()
    warnings_out: list[str] = []
    if requested == "gpu" and not gpu_ok:
        if strict:
            raise DeviceUnavailableError("Запрошено устройство gpu, но CUDA недоступна")
        warnings_out.append("DEVICE_FALLBACK")
    ntr, nt = data.shape
    xp = cp if gpu_ok else np
    op = bandpass_operator((ntr, nt), dt, 20.0, 60.0, xp)
    out = (op @ xp.asarray(data).ravel()).reshape(ntr, nt)
    result = cp.asnumpy(out) if gpu_ok else out
    return {
        "requested": requested,
        "actual": "gpu" if gpu_ok else "cpu",
        "warnings": warnings_out,
        "result": result,
    }


def _e_case(
    title: str,
    data: np.ndarray,
    args: argparse.Namespace,
    *,
    strict: bool,
    no_cuda: bool,
) -> CheckResult:
    """Одна ситуация правила устройств; исключение допустимо только при strict."""
    expected = bandpass_reference(data, args.dt, 20.0, 60.0)
    no_cuda_effective = no_cuda or not cuda_available()
    try:
        out = run_bandpass(data, args.dt, "gpu", strict, no_cuda)
    except DeviceUnavailableError as exc:
        ok = strict and no_cuda_effective
        return CheckResult(
            "E",
            title,
            PASS if ok else FAIL,
            {"error_code": exc.error_code, "message": str(exc)},
        )
    err = rel_err(out["result"], expected)
    if no_cuda_effective:
        ok = (
            out["actual"] == "cpu"
            and out["warnings"] == ["DEVICE_FALLBACK"]
            and not strict
        )
    else:
        ok = out["actual"] == "gpu" and not out["warnings"]
    ok = ok and err <= args.rtol
    details = {"requested": out["requested"], "actual": out["actual"], "warnings": out["warnings"], "rel_err_vs_reference": err}  # fmt: skip
    return CheckResult("E", title, PASS if ok else FAIL, details)


def check_e(args: argparse.Namespace) -> list[CheckResult]:
    """E: четыре ситуации: резерв, строгий отказ, реальное окружение."""
    data = synthetic(64, args.nt, args.dt, args.seed)
    return [
        _e_case(
            "gpu запрошен, CUDA нет (имитация), strict=False",
            data,
            args,
            strict=False,
            no_cuda=True,
        ),
        _e_case(
            "gpu запрошен, CUDA нет (имитация), strict=True",
            data,
            args,
            strict=True,
            no_cuda=True,
        ),
        _e_case(
            "gpu запрошен, реальное окружение, strict=False",
            data,
            args,
            strict=False,
            no_cuda=args.force_no_cuda,
        ),
        _e_case(
            "gpu запрошен, реальное окружение, strict=True",
            data,
            args,
            strict=True,
            no_cuda=args.force_no_cuda,
        ),
    ]


# --------------------------------------------------------------------------
# Запуск
# --------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="путь JSON-отчёта (по умолчанию не пишется)",
    )
    parser.add_argument(
        "--block-mb",
        type=int,
        nargs="+",
        default=[64, 128],
        help="размеры блока проверки D, МБ",
    )
    parser.add_argument(
        "--repeats", type=int, default=5, help="число измеряемых повторов"
    )
    parser.add_argument(
        "--warmup", type=int, default=2, help="число прогревочных повторов"
    )
    parser.add_argument(
        "--rtol", type=float, default=1e-4, help="допуск по норме (SEISMIC-expert)"
    )
    parser.add_argument("--nt", type=int, default=1000, help="число отсчётов трассы")
    parser.add_argument("--dt", type=float, default=0.002, help="шаг дискретизации, с")
    parser.add_argument(
        "--ntr", type=int, default=128, help="число трасс в проверках B-C"
    )
    parser.add_argument("--seed", type=int, default=20260101, help="сид синтетики")
    parser.add_argument(
        "--force-no-cuda", action="store_true", help="имитировать машину без CUDA"
    )
    return parser.parse_args(argv)


def run_checks(args: argparse.Namespace) -> list[CheckResult]:
    """Запускает проверки; A-D требуют CUDA и при её отсутствии помечаются SKIP."""
    cuda = cuda_available() and not args.force_no_cuda
    results: list[CheckResult] = []
    if cuda:
        results += check_a_cases() + check_a_streams()
    else:
        results.append(
            CheckResult(
                "A", "DLPack torch <-> CuPy", SKIP, {"reason": "CUDA недоступна"}
            )
        )
    results += check_b(cuda)
    if cuda:
        results += check_c(args.rtol, args.dt, args.nt, args.ntr, args.seed)
        results += [check_d_block(size, args) for size in args.block_mb]
    else:
        results.append(
            CheckResult("C", "pylops на CuPy", SKIP, {"reason": "CUDA недоступна"})
        )
        results.append(
            CheckResult(
                "D",
                "torch -> pylops(CuPy) -> torch",
                SKIP,
                {"reason": "CUDA недоступна"},
            )
        )
    results += check_e(args)
    return results


def render_table(results: list[CheckResult]) -> str:
    """Форматирует итоговую таблицу."""
    lines = [f"{'Проверка':<6}{'Статус':<7}Описание"]
    lines += [f"{r.check:<6}{r.status:<7}{r.title}" for r in results]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Точка входа; код возврата 1, если есть FAIL."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    warnings.filterwarnings("ignore")
    args = parse_args(argv)
    env = environment()
    logger.info("Окружение: %s", json.dumps(env, ensure_ascii=False))
    results = run_checks(args)
    report = {
        "environment": env,
        "force_no_cuda": args.force_no_cuda,
        "checks": [asdict(r) for r in results],
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
    sys.stdout.write(render_table(results) + "\n")
    sys.stdout.write(json.dumps({r.title: r.details for r in results if r.status != SKIP}, ensure_ascii=False, indent=1, default=str) + "\n")  # fmt: skip
    failed = [r for r in results if r.status == FAIL]
    logger.info("Итог: %d проверок, FAIL=%d", len(results), len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
