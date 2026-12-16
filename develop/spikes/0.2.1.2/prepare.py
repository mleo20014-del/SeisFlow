"""Спайк 0.2.1.2, подготовка входа: SEG-Y-профиль -> репозиторий Icechunk.

Создаёт в ``--work-dir`` SEG-Y (синтетика или реальный файл), импортирует его как в MVP
(``mdio.segy_to_mdio`` -> staging Zarr -> ``to_icechunk`` -> commit -> удаление staging)
и записывает ``prepare.json`` с ``snapshot_id`` для ``export_from_icechunk.py``.
Импорт НЕ является предметом измерения: это только подготовка входа.

Примеры::

    uv run python develop/spikes/0.2.1.2/prepare.py --profile small --work-dir /tmp/opencode/s2/small
    uv run python develop/spikes/0.2.1.2/prepare.py --profile stress --work-dir /tmp/opencode/s2/stress
    uv run python develop/spikes/0.2.1.2/prepare.py --real users/admin/data/seis/raw_data/F1000R1.sgy \
        --work-dir /tmp/opencode/s2/real
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any

import icechunk
import mdio
import numpy as np
from common import MB, MANIFEST_NAME, REPO_DIR, STAGING_DIR, build_spec, write_json
from icechunk.xarray import to_icechunk
from mdio.builder.templates.seismic_2d_streamer_shot import Seismic2DStreamerShotGathersTemplate
from segy.factory import SegyFactory

logger = logging.getLogger("spike.segy_export.prepare")

# Профили синтетики: (число пунктов взрыва, число каналов). Размер файла считается по формуле.
PROFILES = {"small": (120, 96), "stress": (1500, 192)}
FREQS_HZ = (10.0, 35.0, 85.0)  # гармоники по SEISMIC-expert


def trace_bytes(nt: int) -> int:
    """Размер одной трассы SEG-Y (4 байта на отсчёт, 240 байт заголовка)."""
    return 240 + 4 * nt


def synth_shot(rng: np.random.Generator, nc: int, nt: int, dt: float) -> np.ndarray:
    """Строит сейсмограмму nc x nt: сумма гармоник 10 + 35 + 85 Гц со случайной фазой на трассу."""
    phase = rng.uniform(0, 2 * np.pi, size=(nc, 1))
    axis = np.arange(nt) * dt
    data = np.zeros((nc, nt))
    for freq in FREQS_HZ:
        data += np.sin(2 * np.pi * freq * axis[None, :] + phase)
    return data.astype(np.float32)


def write_synthetic(path: Path, args: argparse.Namespace) -> dict[str, Any]:
    """Пишет детерминированный SEG-Y по пунктам взрыва; ``--dead-fraction`` трасс отсутствует.

    Отсутствующие трассы и есть «мёртвые» для MDIO: в регулярной решётке они получают
    ``trace_mask = False`` (SEISMIC-expert, live_mask).
    """
    ns, nc = PROFILES[args.profile] if args.shots is None else (args.shots, args.channels)
    nt = args.nt
    spec = build_spec()
    spec.trace.data.format = args.data_format
    factory = SegyFactory(spec=spec, sample_interval=int(args.dt * 1e6), samples_per_trace=nt)
    rng = np.random.default_rng(args.seed)
    text = "\n".join(f"C{i:02d} SEISFLOW SPIKE 0.2.1.2 SYNTHETIC".ljust(80) for i in range(1, 41))
    live_total = 0
    with path.open("wb") as fp:
        fp.write(factory.create_textual_header(text))
        fp.write(factory.create_binary_header())
        for shot in range(1, ns + 1):
            live = rng.random(nc) >= args.dead_fraction
            if not live.any():
                live[0] = True  # пункт взрыва без трасс исчезнет из решётки: держим хотя бы одну
            channels = np.nonzero(live)[0] + 1
            headers = factory.create_trace_header_template(len(channels))
            headers["shot_point"] = 1000 + shot
            headers["channel"] = channels
            headers["coordinate_scalar"] = 1
            headers["source_coord_x"] = (1000 + shot) * 25
            headers["source_coord_y"] = 5000
            headers["group_coord_x"] = (1000 + shot) * 25 + channels * 12
            headers["group_coord_y"] = 5000 + channels
            samples = synth_shot(rng, nc, nt, args.dt)[live]
            fp.write(factory.create_traces(headers, samples))
            live_total += len(channels)
    logger.info("Синтетика: %d x %d, нет трасс %.1f%%, %d МБ", ns, nc, 100 * (1 - live_total / (ns * nc)), path.stat().st_size // MB)
    return {"shots": ns, "channels": nc, "nt": nt, "live_traces": live_total, "grid_traces": ns * nc}


def segy_to_staging(source: Path, staging: Path, data_format: str, raw_headers: bool, file_header: bool) -> float:
    """MVP-импорт: SEG-Y -> каталог MDIO (Zarr). Возвращает секунды.

    По умолчанию mdio НЕ сохраняет текстовый и бинарный заголовки файла
    (``MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=0``), и экспорт без них падает с
    ``MDIOMissingVariableError``. Режим 1 обязателен для ``EXPORT_SGY``.
    """
    os.environ["MDIO__IMPORT__SAVE_SEGY_FILE_HEADER"] = "1" if file_header else "0"
    os.environ["MDIO__IMPORT__RAW_HEADERS"] = "1" if raw_headers else "0"
    spec = build_spec()
    spec.trace.data.format = data_format
    start = time.perf_counter()
    mdio.segy_to_mdio(spec, Seismic2DStreamerShotGathersTemplate(data_domain="time"), source, staging, overwrite=True)
    return time.perf_counter() - start


def staging_to_icechunk(staging: Path, repo_path: Path) -> tuple[str, float]:
    """Staging -> Icechunk: один commit в main; возвращает (snapshot_id, секунды)."""
    start = time.perf_counter()
    dataset = mdio.open_mdio(staging, chunks={})
    repo = icechunk.Repository.create(icechunk.local_filesystem_storage(str(repo_path)))
    session = repo.writable_session("main")
    to_icechunk(dataset, session, mode="w")
    snapshot_id = session.commit("spike 0.2.1.2: import")
    return snapshot_id, time.perf_counter() - start


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, default=None, help="рабочий каталог (создаётся; не в git; по умолчанию tempfile.mkdtemp)")
    parser.add_argument("--profile", choices=sorted(PROFILES), default="small", help="профиль синтетики")
    parser.add_argument("--real", type=Path, default=None, help="реальный SEG-Y вместо синтетики (по умолчанию SEISFLOW_REAL_SEGY не читается)")  # fmt: skip
    parser.add_argument("--shots", type=int, default=None, help="число пунктов взрыва (переопределяет профиль)")
    parser.add_argument("--channels", type=int, default=96, help="число каналов при --shots")
    parser.add_argument("--nt", type=int, default=2000, help="число отсчётов синтетики")
    parser.add_argument("--dt", type=float, default=0.002, help="шаг дискретизации синтетики, с")
    parser.add_argument("--dead-fraction", type=float, default=0.05, help="доля отсутствующих трасс синтетики")
    parser.add_argument("--seed", type=int, default=20260101, help="сид синтетики")
    parser.add_argument("--data-format", default="float32", help="формат отсчётов синтетики (float32 или ibm32); для --real всегда ibm32")  # fmt: skip
    parser.add_argument("--raw-headers", action="store_true", help="сохранить raw_headers (V240) при импорте")
    parser.add_argument("--no-file-header", action="store_true", help="негативный случай: импорт без segy_file_header")
    parser.add_argument("--keep-source", action="store_true", help="не удалять исходный SEG-Y синтетики")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Точка входа: готовит вход и пишет манифест."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.filterwarnings("ignore")
    args = parse_args(argv)
    if args.work_dir is None:
        args.work_dir = Path(tempfile.mkdtemp(prefix="seisflow_spike_0212_"))
    work = args.work_dir.resolve()
    if work.exists() and any(work.iterdir()):
        logger.error("Рабочий каталог %s не пуст: подготовка не перезаписывает чужие данные", work)
        return 2
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if args.real is not None:
        source, data_format, synth = args.real.resolve(), "ibm32", {}
        if not source.is_file():
            logger.error("Файл %s не найден", source)
            return 2
    else:
        source, data_format = work / "source.sgy", args.data_format
        synth = write_synthetic(source, args)
    staging = work / STAGING_DIR / "profile.mdio"
    t_import = segy_to_staging(source, staging, data_format, args.raw_headers, not args.no_file_header)
    snapshot_id, t_ice = staging_to_icechunk(staging, work / REPO_DIR)
    shutil.rmtree(work / STAGING_DIR)  # staging — только вход MVP-импорта
    if args.real is None and not args.keep_source:
        logger.info("Исходный SEG-Y синтетики оставлен для сравнения: %s", source)
    manifest = {
        "source": str(source), "source_is_real": args.real is not None, "source_bytes": source.stat().st_size,
        "data_format": data_format, "repo": str(work / REPO_DIR), "snapshot_id": snapshot_id,
        "import_seconds": round(t_import, 1), "to_icechunk_seconds": round(t_ice, 1),
        "total_seconds": round(time.perf_counter() - started, 1), "synthetic": synth, "args": vars(args),
    }  # fmt: skip
    write_json(work / MANIFEST_NAME, manifest)
    logger.info("Готово: snapshot_id=%s, манифест %s", snapshot_id, work / MANIFEST_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
