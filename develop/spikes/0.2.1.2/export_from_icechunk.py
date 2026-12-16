"""Спайк 0.2.1.2: экспорт SEG-Y из Icechunk без промежуточной копии MDIO.

Конвейер собран из публичных частей ``mdio`` (``mdio.mdio_to_segy`` принимает только
путь к каталогу MDIO и читать из Icechunk не умеет)::

    readonly_session(snapshot_id).store -> xr.open_zarr -> segy_export_rechunker
      -> project_headers_to_segy_spec -> blocked_io.to_segy -> creation.concat_files

Критерий «без staging»: за время экспорта на диске под ``--work-dir`` не появляется
Zarr/MDIO-каталог; part-файлы SEG-Y и spill Dask считаются отдельно и staging не являются.

Примеры::

    uv run python develop/spikes/0.2.1.2/export_from_icechunk.py --work-dir /tmp/opencode/s2/small
    uv run python develop/spikes/0.2.1.2/export_from_icechunk.py --work-dir /tmp/opencode/s2/stress \
        --cluster --memory-limit 3GiB --n-workers 2
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
import warnings
from pathlib import Path
from typing import Any

import icechunk
import numpy as np
import xarray as xr
from common import MANIFEST_NAME, REPO_DIR, MB, ResourceSampler, build_spec, peaks_to_dict, write_json
from mdio.segy.blocked_io import to_segy
from mdio.segy.compat import encode_segy_revision
from mdio.segy.creation import concat_files, make_segy_factory
from mdio.segy.utilities import project_headers_to_segy_spec, segy_export_rechunker
from segy.schema import SegySpec

logger = logging.getLogger("spike.segy_export.export")

STAGING_MARKERS = (".zarray", ".zgroup", "zarr.json")  # признаки Zarr/MDIO-каталога на диске
SPEC_KEYS = ("shot_point", "channel")


class ExportError(RuntimeError):
    """Прототип типизированной ошибки экспорта: ``error_code`` + текст исключения источника."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


def open_snapshot(repo_path: Path, snapshot_id: str) -> xr.Dataset:
    """Открывает снапшот только на чтение и возвращает ленивый Dataset.

    Исключения источника (неизвестный снапшот, отсутствующий репозиторий) не маскируются,
    а оборачиваются в ``ExportError`` с текстом оригинала: он попадёт в ADR.
    """
    try:
        repo = icechunk.Repository.open(icechunk.local_filesystem_storage(str(repo_path)))
        session = repo.readonly_session(snapshot_id=snapshot_id)
    except Exception as exc:  # noqa: BLE001 - фиксируем текст любой ошибки источника
        raise ExportError("SNAPSHOT_NOT_FOUND", f"{type(exc).__name__}: {exc}") from exc
    return xr.open_zarr(session.store, consolidated=False, chunks={}, mask_and_scale=True)


def build_factory_and_header(dataset: xr.Dataset, spec: SegySpec) -> tuple[Any, bytes, bytes]:
    """Собирает фабрику SEG-Y и байты текстового и бинарного заголовков из ``segy_file_header``."""
    if "segy_file_header" not in dataset:
        raise ExportError("SEGY_HEADER_MISSING", "В наборе нет segy_file_header: импорт выполнен без MDIO__IMPORT__SAVE_SEGY_FILE_HEADER")
    attrs = dataset["segy_file_header"].attrs
    binary_header = dict(attrs["binaryHeader"])
    # Конвенция mdio: ревизия хранится парой major/minor, rev1-спецификация ждёт один segy_revision.
    if "segy_revision" in spec.binary_header.names:
        binary_header = encode_segy_revision(binary_header)
    factory = make_segy_factory(spec, binary_header)
    return factory, factory.create_textual_header(attrs["textHeader"]), factory.create_binary_header(binary_header)


def live_slices(trace_mask: xr.DataArray) -> dict[str, slice]:
    """Минимальное окно решётки, содержащее живые трассы; пустая маска — ошибка."""
    if int(trace_mask.sum()) == 0:
        raise ExportError("EMPTY_TRACE_MASK", "No traces will be written out. Live mask is empty.")
    live = np.nonzero(trace_mask.values)
    return {d: slice(int(i.min()), int(i.max()) + 1) for d, i in zip(trace_mask.dims, live, strict=True)}


def export_dataset(dataset: xr.Dataset, spec: SegySpec, output: Path, parts_dir: Path, compute_kwargs: dict[str, Any]) -> dict[str, Any]:
    """Экспорт Dataset в один SEG-Y файл; part-файлы пишутся в ``parts_dir``."""
    variable = dataset.attrs["attributes"]["defaultVariableName"]
    amplitude = dataset[variable]
    chunks = amplitude.encoding["preferred_chunks"]
    new_chunks = segy_export_rechunker(chunks, dict(amplitude.sizes), amplitude.dtype)
    dataset = dataset.chunk(new_chunks)
    factory, text_bytes, binary_bytes = build_factory_and_header(dataset, spec)
    window = live_slices(dataset["trace_mask"].compute())
    dataset = dataset.isel(window)
    headers = project_headers_to_segy_spec(dataset["headers"].data, spec)
    parts_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    records = to_segy(
        samples=dataset[variable].data, headers=headers, live_mask=dataset["trace_mask"].data,
        segy_factory=factory, file_root=str(parts_dir),
    )  # fmt: skip
    lazy = {"samples_is_dask": _is_dask(dataset[variable].data), "headers_is_dask": _is_dask(headers), "tasks": len(records.__dask_graph__()), "chunk_bytes": _chunk_bytes(dataset[variable])}  # fmt: skip
    block_records = records.compute(**compute_kwargs)
    t_blocks = time.perf_counter() - started
    with output.open("wb") as fp:
        fp.write(text_bytes)
        fp.write(binary_bytes)
    part_paths = [rec.path for rec in block_records.ravel() if rec != 0]
    concat_files([output, *part_paths])  # concat_files изменяет переданный список: отдаём копию
    return {"window": {k: [v.start, v.stop] for k, v in window.items()}, "new_chunks": new_chunks, "blocks_seconds": round(t_blocks, 2), "parts": len(part_paths), "lazy": lazy}  # fmt: skip


def _is_dask(data: Any) -> bool:
    """True, если массив — dask-коллекция (не прочитан целиком при построении)."""
    import dask.array as da  # noqa: PLC0415

    return isinstance(data, da.Array)


def _chunk_bytes(data: Any) -> int:
    """Размер одного dask-чанка массива в байтах (максимальный по сетке)."""
    if not hasattr(data, "chunks"):
        return 0
    return int(np.prod([max(c) for c in data.chunks])) * data.dtype.itemsize


def find_staging(root: Path) -> list[str]:
    """Возвращает пути, похожие на Zarr/MDIO-каталоги, под root (кроме репозитория Icechunk)."""
    found = []
    for marker in STAGING_MARKERS:
        found += [str(p.parent.relative_to(root)) for p in root.rglob(marker) if REPO_DIR not in p.relative_to(root).parts]
    return sorted(set(found))


def start_cluster(args: argparse.Namespace, local_dir: Path) -> Any:
    """Создаёт ``LocalCluster(processes=True, memory_limit=...)`` как в ARCHITECT.md §8."""
    from distributed import Client, LocalCluster  # noqa: PLC0415 - нужен только в режиме --cluster

    cluster = LocalCluster(
        n_workers=args.n_workers, threads_per_worker=args.threads, processes=True, memory_limit=args.memory_limit,
        local_directory=str(local_dir), dashboard_address=None,
    )  # fmt: skip
    return Client(cluster)


def run_export(args: argparse.Namespace) -> dict[str, Any]:
    """Один запуск экспорта с замерами; возвращает отчёт."""
    work = args.work_dir.resolve()
    manifest = json.loads((work / MANIFEST_NAME).read_text(encoding="utf-8"))
    output = work / args.output_name
    parts_dir, spill_dir = work / "segy_parts", work / "dask_spill"
    output.unlink(missing_ok=True)
    shutil.rmtree(parts_dir, ignore_errors=True)
    shutil.rmtree(spill_dir, ignore_errors=True)
    spec = build_spec()
    spec.trace.data.format = manifest["data_format"]
    snapshot_id = args.snapshot_id or manifest["snapshot_id"]
    keep = [work / REPO_DIR]
    client = start_cluster(args, spill_dir) if args.cluster else None
    compute_kwargs: dict[str, Any] = {} if client else {"num_workers": args.threads}
    report: dict[str, Any] = {"snapshot_id": snapshot_id, "cluster": bool(client), "memory_limit": args.memory_limit if client else None}
    try:
        with ResourceSampler(work, parts_dir, spill_dir, output, keep, args.sample_interval) as sampler:
            started = time.perf_counter()
            dataset = open_snapshot(Path(manifest["repo"]), snapshot_id)
            report["export"] = export_dataset(dataset, spec, output, parts_dir, compute_kwargs)
            report["seconds"] = round(time.perf_counter() - started, 2)
        report["peaks_mb"] = peaks_to_dict(sampler.peaks)
        report["worker_memory_events"] = _worker_memory(client)
    finally:
        if client is not None:
            client.close()
            client.cluster.close()
    report["output_bytes"] = output.stat().st_size
    report["staging_found_after"] = find_staging(work)
    report["leftover_parts_files"] = sum(1 for p in parts_dir.rglob("*") if p.is_file()) if parts_dir.exists() else 0
    return report


def _worker_memory(client: Any) -> dict[str, Any] | None:
    """Снимок лимитов памяти воркеров кластера (нет кластера — None)."""
    if client is None:
        return None
    info = client.scheduler_info()["workers"]
    return {addr: {"memory_limit_mb": w["memory_limit"] // MB} for addr, w in info.items()}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, required=True, help="каталог с prepare.json (результат prepare.py)")
    parser.add_argument("--snapshot-id", default=None, help="переопределить snapshot_id из манифеста (негативный тест)")
    parser.add_argument("--output-name", default="export.sgy", help="имя итогового файла в work-dir")
    parser.add_argument("--cluster", action="store_true", help="считать на LocalCluster(processes=True, memory_limit=...)")
    parser.add_argument("--n-workers", type=int, default=2, help="число процессов-воркеров кластера")
    parser.add_argument("--threads", type=int, default=2, help="потоков на воркер (или на локальный планировщик)")
    parser.add_argument("--memory-limit", default="3GiB", help="memory_limit одного воркера")
    parser.add_argument("--sample-interval", type=float, default=0.05, help="период опроса RSS и диска, с")
    parser.add_argument("--report", type=Path, default=None, help="путь JSON-отчёта")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Точка входа; код 1 — экспорт упал, код 3 — найден staging."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.filterwarnings("ignore")
    args = parse_args(argv)
    try:
        report = run_export(args)
    except ExportError as exc:
        logger.error("Экспорт отклонён: %s: %s", exc.error_code, exc)
        out = {"error_code": exc.error_code, "message": str(exc)}
        if args.report:
            write_json(args.report, out)
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        return 1
    if args.report:
        write_json(args.report, report)
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=1, default=str) + "\n")
    return 3 if report["staging_found_after"] else 0


if __name__ == "__main__":
    sys.exit(main())
