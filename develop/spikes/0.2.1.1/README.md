# Спайк 0.2.1.1: CuPy <-> torch, pylops и устройства

Скрипт `dlpack_pylops.py` проверяет утверждения `ARCHITECT.md` §8 «Процедуры,
pylops и устройства». Результаты и вывод — `develop/adr/ADR_DLPACK.md`.
Скрипт не продуктовый код: каталог `develop/` исключён из `ruff`, `mypy`, `pytest`.

## Запуск

```bash
# машина с CUDA: проверки A–E
uv run python develop/spikes/0.2.1.1/dlpack_pylops.py --report /tmp/cuda.json

# машина без CUDA (реальная или имитация): A, C, D = SKIP, проверка E обязательна
CUDA_VISIBLE_DEVICES="" uv run python develop/spikes/0.2.1.1/dlpack_pylops.py
uv run python develop/spikes/0.2.1.1/dlpack_pylops.py --force-no-cuda
```

Код возврата 0 — нет ни одного `FAIL`. Параметры (размеры блока, число повторов,
допуск) — `--help`.

## Проверки

| Код | Что проверяется |
| --- | --- |
| A | torch <-> CuPy через DLPack без копии: адреса, запись с одной стороны, strided, transposed, complex64, не-нулевой stream |
| B | результат `оператор pylops @ torch.Tensor` (CPU и CUDA) |
| C | FFT, FFT2D, Convolve1D, MatrixMult, BPFILTER на CuPy против CPU-эталона при `rtol <= 1e-4` |
| D | путь блока 64 и 128 МБ `torch -> pylops(CuPy) -> torch`: копии host<->device, время, память |
| E | без CUDA: `DEVICE_FALLBACK` без исключения; `strict_device=True` -> `DEVICE_UNAVAILABLE` |

`results/` — выводы запусков, приложенные к ADR (`cuda.json`, `no_cuda_env.json`,
`force_no_cuda.json` и `*.table.txt`).
