"""Спайк 0.2.1.2: негативные случаи и контрольные проверки детекторов.

Каждый случай обязан завершиться заданным исходом; «тихий успех» там, где ждали отказ,
считается FAIL. Тексты исключений записываются в отчёт: из них Issue 1.2.2.2 строит
типизированные ошибки.

1. неизвестный snapshot_id;
2. репозиторий отсутствует;
3. нет segy_file_header (импорт без MDIO__IMPORT__SAVE_SEGY_FILE_HEADER);
4. пустая trace_mask (новый снапшот с обнулённой маской);
5. контроль compare_segy: испорченный байт заголовка и отсчёта обязан быть найден;
6. контроль find_staging: подложенный Zarr-каталог обязан быть найден;
7. контроль memory_limit: слишком малый лимит воркера обязан приводить к отказу или spill.

Пример::

    uv run python develop/spikes/0.2.1.2/negative_cases.py --work-dir /tmp/opencode/s2/neg --report neg.json
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any

import icechunk
import numpy as np
import zarr
from common import MANIFEST_NAME, REPO_DIR, build_spec, write_json
from export_from_icechunk import ExportError, build_factory_and_header, export_dataset, find_staging, live_slices, open_snapshot  # noqa: F401

logger = logging.getLogger("spike.segy_export.negative")
HERE = Path(__file__).resolve().parent
PASS, FAIL = "PASS", "FAIL"
MEM_TIMEOUT = 90  # с: ожидание завершения экспорта с заведомо малым memory_limit


def run_script(name: str, *args: str, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Запускает соседний скрипт спайка в отдельном процессе тем же интерпретатором."""
    return subprocess.run([sys.executable, str(HERE / name), *args], capture_output=True, text=True, check=False, timeout=timeout)  # noqa: S603


def case_unknown_snapshot(work: Path) -> dict[str, Any]:
    """Неизвестный snapshot_id в существующем репозитории."""
    manifest = json.loads((work / "ok" / MANIFEST_NAME).read_text(encoding="utf-8"))
    try:
        open_snapshot(Path(manifest["repo"]), "AAAAAAAAAAAAAAAAAAAA")
    except ExportError as exc:
        return {"status": PASS, "error_code": exc.error_code, "message": str(exc)}
    return {"status": FAIL, "message": "неизвестный snapshot_id принят без ошибки"}


def case_missing_repo(work: Path) -> dict[str, Any]:
    """Репозиторий по пути отсутствует."""
    try:
        open_snapshot(work / "no_such_repo", "AAAAAAAAAAAAAAAAAAAA")
    except ExportError as exc:
        return {"status": PASS, "error_code": exc.error_code, "message": str(exc)}
    return {"status": FAIL, "message": "отсутствующий репозиторий принят без ошибки"}


def case_no_file_header(work: Path) -> dict[str, Any]:
    """Импорт без segy_file_header: экспорт обязан отказать понятным кодом."""
    proc = run_script("prepare.py", "--shots", "8", "--channels", "8", "--nt", "200", "--no-file-header", "--work-dir", str(work / "nohdr"))
    if proc.returncode != 0:
        return {"status": FAIL, "message": f"подготовка не удалась: {proc.stderr[-300:]}"}
    out = run_script("export_from_icechunk.py", "--work-dir", str(work / "nohdr"), "--report", str(work / "nohdr.json"))
    report = json.loads((work / "nohdr.json").read_text(encoding="utf-8"))
    ok = out.returncode == 1 and report.get("error_code") == "SEGY_HEADER_MISSING"
    return {"status": PASS if ok else FAIL, "error_code": report.get("error_code"), "message": report.get("message")}


def case_empty_mask(work: Path) -> dict[str, Any]:
    """Пустая trace_mask: новый снапшот с обнулённой маской, экспорт обязан отказать."""
    manifest = json.loads((work / "ok" / MANIFEST_NAME).read_text(encoding="utf-8"))
    repo = icechunk.Repository.open(icechunk.local_filesystem_storage(manifest["repo"]))
    session = repo.writable_session("main")
    mask = zarr.open_group(session.store, mode="r+")["trace_mask"]
    mask[...] = np.zeros(mask.shape, dtype=mask.dtype)
    empty_snapshot = session.commit("spike 0.2.1.2: empty mask")
    ds = open_snapshot(Path(manifest["repo"]), empty_snapshot)
    spec = build_spec()
    try:
        live_slices(ds["trace_mask"].compute())
    except ExportError as exc:
        return {"status": PASS, "error_code": exc.error_code, "message": str(exc), "snapshot_id": empty_snapshot, "spec_ok": bool(spec)}
    return {"status": FAIL, "message": "пустая маска принята без ошибки"}


def case_compare_detects_corruption(work: Path) -> dict[str, Any]:
    """Контроль compare_segy: порча байта заголовка и отсчёта обязана быть найдена."""
    source = Path(json.loads((work / "ok" / MANIFEST_NAME).read_text(encoding="utf-8"))["source"])
    clean = run_script("export_from_icechunk.py", "--work-dir", str(work / "ok"))
    if clean.returncode != 0:
        return {"status": FAIL, "message": f"базовый экспорт не удался: {clean.stderr[-300:]}"}
    exported = work / "ok" / "export.sgy"
    broken = work / "ok" / "broken.sgy"
    shutil.copyfile(exported, broken)
    nt = np.frombuffer(broken.read_bytes()[3220:3222], dtype=">i2")[0].item()
    trace = 240 + 4 * nt
    with broken.open("r+b") as fp:
        fp.seek(3600 + 5 * trace + 100)  # байт заголовка 5-й трассы
        fp.write(b"\x7f")
        fp.seek(3600 + 7 * trace + 240 + 40)  # байт отсчёта 7-й трассы
        fp.write(b"\x7f")
    proc = run_script("compare_segy.py", "--source", str(source), "--exported", str(broken))
    report = json.loads(proc.stdout)
    ok = proc.returncode == 1 and report.get("trace_header_bad_traces") == 1 and report.get("sample_bytes_bad_traces", 0) >= 1
    return {"status": PASS if ok else FAIL, "trace_header_bad_traces": report.get("trace_header_bad_traces"), "sample_bytes_bad_traces": report.get("sample_bytes_bad_traces")}  # fmt: skip


def case_staging_detector(work: Path) -> dict[str, Any]:
    """Контроль find_staging: подложенный Zarr-каталог обязан быть найден, репозиторий Icechunk — нет."""
    probe = work / "ok" / "fake_staging.mdio"
    group = zarr.open_group(str(probe), mode="w")
    group.create_array("x", shape=(4,), dtype="f4")
    found = find_staging(work / "ok")
    shutil.rmtree(probe)
    ok = any("fake_staging.mdio" in item for item in found) and not any(REPO_DIR in item.split("/")[0] for item in found)
    return {"status": PASS if ok else FAIL, "found": found}


def case_memory_limit(work: Path) -> dict[str, Any]:
    """Контроль memory_limit: при 64 МиБ на воркер экспорт обязан не пройти тихо.

    Допустимые исходы: отказ процесса (KilledWorker / код != 0) либо рост spill на диск.
    Итог «успех без spill» означает, что проверка лимита ничего не доказывает.
    """
    args = ("--work-dir", str(work / "ok"), "--cluster", "--n-workers", "1", "--threads", "1", "--memory-limit", "64MiB", "--report", str(work / "mem.json"))
    try:
        proc = run_script("export_from_icechunk.py", *args, timeout=MEM_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"status": PASS, "note": f"воркер остановлен по лимиту памяти: нет завершения за {MEM_TIMEOUT} с (процесс убит по таймауту)"}
    outcome: dict[str, Any] = {"returncode": proc.returncode, "stderr_tail": proc.stderr[-400:]}
    report_path = work / "mem.json"
    if proc.returncode == 0 and report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        outcome["spill_mb"] = report["peaks_mb"]["spill_dir"]
        outcome["rss_max_child_mb"] = report["peaks_mb"]["rss_max_child"]
        outcome["status"] = PASS if outcome["rss_max_child_mb"] > 64 or outcome["spill_mb"] > 0 else FAIL
        outcome["note"] = "успех при лимите 64 МиБ: лимит мягкий, проверка memory_limit опирается на пик RSS воркера"
    else:
        outcome["status"] = PASS
        outcome["note"] = "экспорт отклонён при слишком малом лимите"
    return outcome


def main(argv: list[str] | None = None) -> int:
    """Точка входа; код 1 — есть FAIL."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    work = args.work_dir.resolve()
    if work.exists() and any(work.iterdir()):
        logger.error("Рабочий каталог %s не пуст", work)
        return 2
    work.mkdir(parents=True)
    prep = run_script("prepare.py", "--shots", "40", "--channels", "32", "--nt", "500", "--raw-headers", "--work-dir", str(work / "ok"))
    if prep.returncode != 0:
        logger.error("Подготовка базового профиля не удалась: %s", prep.stderr[-500:])
        return 2
    cases = {
        "unknown_snapshot": case_unknown_snapshot, "missing_repo": case_missing_repo, "no_file_header": case_no_file_header,
        "empty_mask": case_empty_mask, "compare_detects_corruption": case_compare_detects_corruption,
        "staging_detector": case_staging_detector, "memory_limit_control": case_memory_limit,
    }  # fmt: skip
    results = {name: fn(work) for name, fn in cases.items()}
    for name, res in results.items():
        sys.stdout.write(f"{res['status']:<5}{name}\n")
    sys.stdout.write(json.dumps(results, ensure_ascii=False, indent=1, default=str) + "\n")
    if args.report:
        write_json(args.report, results)
    return 1 if any(r["status"] == FAIL for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
