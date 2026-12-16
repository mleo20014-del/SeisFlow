"""Общие части спайка 0.2.1.2: спецификация SEG-Y, шаблон MDIO, замеры, манифест.

Спецификация одна и для синтетики, и для реального профиля ``F1000R1.SGY``
(2D морская съёмка: 898 пунктов взрыва x 192 канала, IBM float):
``shot_point`` = байт 9 (``orig_field_record_num``), ``channel`` = байт 13
(``trace_num_orig_record``). Это решение спайка, а не продуктовый контракт.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import psutil
from segy.schema import HeaderField, SegySpec
from segy.standards import get_segy_standard

logger = logging.getLogger("spike.segy_export")

MB = 1 << 20
SHOT_BYTE = 9
CHANNEL_BYTE = 13
MANIFEST_NAME = "prepare.json"
REPO_DIR = "icechunk"
STAGING_DIR = "staging"  # только prepare.py: вход для спайка, не предмет измерения


def build_spec() -> SegySpec:
    """Возвращает копию стандарта SEG-Y rev1 с осями shot_point и channel."""
    spec = get_segy_standard(1.0).model_copy(deep=True)
    spec.trace.header.customize(
        fields=[
            HeaderField(name="shot_point", byte=SHOT_BYTE, format="int32"),
            HeaderField(name="channel", byte=CHANNEL_BYTE, format="int32"),
        ]
    )
    return spec


def dir_size(path: Path) -> int:
    """Суммарный размер файлов каталога; исчезающие файлы пропускаются."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:  # part-файл удалён склейкой между обходом и stat
                continue
    return total


def subdirs_size_excluding(root: Path, excluded: list[Path]) -> int:
    """Размер подкаталогов root, кроме excluded: рост означает staging.

    Файлы верхнего уровня (исходный SEG-Y, манифест, итоговый файл) не считаются:
    staging — это именно каталог Zarr/MDIO.
    """
    skip = {p.resolve() for p in excluded}
    total = 0
    for entry in root.iterdir():
        if entry.is_dir() and entry.resolve() not in skip:
            total += dir_size(entry)
    return total


@dataclass
class Peaks:
    """Пики, записанные сэмплером за время работы."""

    rss_total: int = 0
    rss_max_child: int = 0
    parts_dir: int = 0
    spill_dir: int = 0
    other_dirs: int = 0
    output_file: int = 0
    disk_total: int = 0
    samples: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


class ResourceSampler:
    """Фоновый сэмплер: RSS процесса и потомков, размеры part-файлов и «прочих» каталогов.

    ``parts_dir`` — каталог part-файлов ``to_segy``; ``output`` — итоговый файл;
    ``spill_dir`` — каталог сброса памяти Dask (считается отдельно, это не staging);
    ``keep`` — каталоги, которые не считаются staging (репозиторий Icechunk).
    Всё остальное под ``work_dir`` считается «прочими» каталогами: рост означает staging.
    """

    def __init__(self, work_dir: Path, parts_dir: Path, spill_dir: Path, output: Path, keep: list[Path], interval: float) -> None:
        self._work_dir, self._parts_dir, self._spill_dir, self._output = work_dir, parts_dir, spill_dir, output
        self._keep, self._interval = keep, interval
        self._proc = psutil.Process()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.peaks = Peaks()

    def _rss(self) -> tuple[int, int]:
        """Возвращает (RSS всех процессов, максимальный RSS потомка)."""
        total, biggest = self._proc.memory_info().rss, 0
        for child in self._proc.children(recursive=True):
            try:
                rss = child.memory_info().rss
            except psutil.NoSuchProcess:  # потомок завершился между обходом и чтением
                continue
            total += rss
            biggest = max(biggest, rss)
        return total, biggest

    def _sample(self) -> None:
        p = self.peaks
        total, biggest = self._rss()
        parts = dir_size(self._parts_dir) if self._parts_dir.exists() else 0
        spill = dir_size(self._spill_dir) if self._spill_dir.exists() else 0
        other = subdirs_size_excluding(self._work_dir, [*self._keep, self._parts_dir, self._spill_dir])
        out = self._output.stat().st_size if self._output.exists() else 0
        p.rss_total, p.rss_max_child = max(p.rss_total, total), max(p.rss_max_child, biggest)
        p.parts_dir, p.other_dirs, p.output_file = max(p.parts_dir, parts), max(p.other_dirs, other), max(p.output_file, out)
        p.spill_dir = max(p.spill_dir, spill)
        p.disk_total = max(p.disk_total, parts + out + other + spill)
        p.samples += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample()
            time.sleep(self._interval)

    def __enter__(self) -> ResourceSampler:
        self._sample()
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Пишет JSON-отчёт (UTF-8, кириллица читаема)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def peaks_to_dict(peaks: Peaks) -> dict[str, Any]:
    """Переводит пики в словарь: размеры в МБ, число замеров как есть."""
    raw = asdict(peaks)
    raw.pop("extra")
    return {k: (v if k == "samples" else v // MB) for k, v in raw.items()}
