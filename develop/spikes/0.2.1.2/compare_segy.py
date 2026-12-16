"""Спайк 0.2.1.2: побайтное сравнение экспортированного SEG-Y с исходным.

Сравнивает по порядку трасс: текстовый заголовок (3200 Б), бинарный заголовок (400 Б),
заголовки трасс (240 Б, с разбивкой по байтам) и отсчёты. Для IBM-float отсчёты
дополнительно сравниваются после декодирования (преобразование IBM -> IEEE float32 -> IBM
может не быть побайтным обращением). Число трасс исходника и экспорта может отличаться
на число «мёртвых» трасс: в этом случае сравнение выполняется по ключу (shot_point, channel).

Пример::

    uv run python develop/spikes/0.2.1.2/compare_segy.py --source a.sgy --exported b.sgy --data-format ibm32
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
from common import CHANNEL_BYTE, SHOT_BYTE, write_json
from segy.ibm import ibm2ieee  # noqa: F401  (проверка наличия декодера до запуска)

logger = logging.getLogger("spike.segy_export.compare")

TEXT_LEN, BIN_LEN, TRACE_HDR = 3200, 400, 240
CHUNK_TRACES = 20000


def read_geometry(path: Path) -> tuple[int, int]:
    """Возвращает (samples_per_trace, число трасс) по бинарному заголовку и размеру файла."""
    with path.open("rb") as fp:
        fp.seek(TEXT_LEN + 20)
        nt = int(np.frombuffer(fp.read(2), dtype=">i2")[0])
    traces, rest = divmod(path.stat().st_size - TEXT_LEN - BIN_LEN, TRACE_HDR + 4 * nt)
    if rest:
        raise ValueError(f"Размер {path} не кратен длине трассы: хвост {rest} Б")
    return nt, traces


def trace_view(path: Path, nt: int, traces: int) -> np.memmap:
    """Матрица трасс (traces x (240 + 4*nt)) как uint8 без загрузки в память."""
    return np.memmap(path, dtype=np.uint8, mode="r", offset=TEXT_LEN + BIN_LEN, shape=(traces, TRACE_HDR + 4 * nt))


def keys(view: np.memmap, lo: int, hi: int) -> np.ndarray:
    """Ключ трассы (shot_point, channel) из байтов 9 и 13 (int32 big-endian)."""
    cols = np.asarray(view[lo:hi, : TRACE_HDR])
    shot = cols[:, SHOT_BYTE - 1 : SHOT_BYTE + 3].copy().view(">i4").ravel().astype(np.int64)
    chan = cols[:, CHANNEL_BYTE - 1 : CHANNEL_BYTE + 3].copy().view(">i4").ravel().astype(np.int64)
    return shot * 100000 + chan


def decode(samples: np.ndarray, data_format: str) -> np.ndarray:
    """Декодирует отсчёты (uint8 N x 4*nt) в float32."""
    raw = np.ascontiguousarray(samples).view(">u4" if data_format == "ibm32" else ">f4")
    return ibm2ieee(raw.astype(np.uint32)) if data_format == "ibm32" else raw.astype(np.float32)


def compare(args: argparse.Namespace) -> dict[str, Any]:
    """Сравнивает два файла и возвращает отчёт."""
    nt_a, n_a = read_geometry(args.source)
    nt_b, n_b = read_geometry(args.exported)
    report: dict[str, Any] = {"source_traces": n_a, "exported_traces": n_b, "nt_source": nt_a, "nt_exported": nt_b}
    with args.source.open("rb") as fa, args.exported.open("rb") as fb:
        text_a, text_b = fa.read(TEXT_LEN), fb.read(TEXT_LEN)
        bin_a, bin_b = fa.read(BIN_LEN), fb.read(BIN_LEN)
    report["text_header_equal"] = text_a == text_b
    diff_bin = [i + TEXT_LEN + 1 for i in range(BIN_LEN) if bin_a[i] != bin_b[i]]
    report["binary_header_equal"] = not diff_bin
    report["binary_header_diff_bytes"] = diff_bin[:20]
    if nt_a != nt_b:
        report["error"] = "samples_per_trace различается"
        return report
    va, vb = trace_view(args.source, nt_a, n_a), trace_view(args.exported, nt_b, n_b)
    # Соответствие трасс: ключи (shot_point, channel); экспорт не содержит мёртвых трасс.
    ka, kb = keys(va, 0, n_a), keys(vb, 0, n_b)
    report["export_order_sorted"] = bool(np.all(np.diff(kb) > 0))
    pos = np.searchsorted(ka, kb) if np.all(np.diff(ka) > 0) else None
    if pos is None or np.any(pos >= n_a) or not np.array_equal(ka[np.minimum(pos, n_a - 1)], kb):
        report["error"] = "ключи экспорта не являются подмножеством исходника в том же порядке"
        return report
    report["dead_traces_dropped"] = int(n_a - n_b)
    report["dead_traces_note"] = "экспорт содержит только живые трассы; отсутствующие в исходнике не восстанавливаются"
    hdr_bad = np.zeros(TRACE_HDR, dtype=np.int64)
    traces_bad_hdr = traces_bad_raw = traces_bad_dec = 0
    max_rel = 0.0
    for lo in range(0, n_b, CHUNK_TRACES):
        hi = min(lo + CHUNK_TRACES, n_b)
        a = np.asarray(va[pos[lo:hi]])
        b = np.asarray(vb[lo:hi])
        neq = a[:, :TRACE_HDR] != b[:, :TRACE_HDR]
        hdr_bad += neq.sum(axis=0)
        traces_bad_hdr += int(neq.any(axis=1).sum())
        raw_neq = (a[:, TRACE_HDR:] != b[:, TRACE_HDR:]).any(axis=1)
        traces_bad_raw += int(raw_neq.sum())
        if raw_neq.any():
            da, db = decode(a[raw_neq, TRACE_HDR:], args.data_format), decode(b[raw_neq, TRACE_HDR:], args.data_format)
            bad = ~np.isclose(da, db, rtol=0, atol=0)
            traces_bad_dec += int(bad.any(axis=1).sum())
            scale = np.maximum(np.abs(da), np.finfo(np.float32).tiny)
            max_rel = max(max_rel, float((np.abs(da - db) / scale).max()))
    report["trace_header_bad_traces"] = traces_bad_hdr
    bad_bytes = np.nonzero(hdr_bad)[0]
    report["trace_header_bad_byte_ranges"] = _ranges(bad_bytes)
    report["sample_bytes_bad_traces"] = traces_bad_raw
    report["sample_decoded_bad_traces"] = traces_bad_dec
    report["sample_max_relative_diff_in_mismatched"] = max_rel
    report["identical"] = bool(report["text_header_equal"] and report["binary_header_equal"] and traces_bad_hdr == 0 and traces_bad_raw == 0)
    return report


def _ranges(idx: np.ndarray) -> list[list[int]]:
    """Сворачивает номера байтов (0-based) в диапазоны [первый, последний] (1-based)."""
    out: list[list[int]] = []
    for i in idx.tolist():
        if out and i == out[-1][1]:
            out[-1][1] = i + 1
        else:
            out.append([i + 1, i + 1])
    return out


def main(argv: list[str] | None = None) -> int:
    """Точка входа; код 0 — файлы идентичны, 1 — есть различия."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--exported", type=Path, required=True)
    parser.add_argument("--data-format", choices=("float32", "ibm32"), default="float32")
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    report = compare(args)
    if args.report:
        write_json(args.report, report)
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    return 0 if report.get("identical") else 1


if __name__ == "__main__":
    sys.exit(main())
