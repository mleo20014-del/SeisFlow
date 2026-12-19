"""Экспортёр JSON Schema для переносимых контрактов SeisFlow.

Использование:
    uv run python -m core.contracts.export          # записать схемы в /config/contracts
    uv run python -m core.contracts.export --check  # проверить соответствие без записи
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel

from core.contracts.registry import ContractRegistry, default_registry

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACTS_DIR = PROJECT_ROOT / "config" / "contracts"
DEFAULT_PROC_DIR = PROJECT_ROOT / "config" / "proc"

SCHEMA_SUFFIX = ".schema.json"
CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")

logger = logging.getLogger(__name__)


def render_schema(model: type[BaseModel]) -> str:
    """Возвращает детерминированную JSON Schema модели (UTF-8, LF)."""
    schema = model.model_json_schema()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def expected_schemas(registry: ContractRegistry) -> dict[str, str]:
    """Строит отображение `<ModelName>.schema.json` → текст JSON Schema."""
    return {
        f"{entry.name}{SCHEMA_SUFFIX}": render_schema(entry.model)
        for entry in registry.entries()
    }


def export_schemas(
    output_dir: Path = DEFAULT_CONTRACTS_DIR,
    registry: ContractRegistry | None = None,
) -> list[Path]:
    """Записывает актуальные JSON Schema на диск и удаляет устаревшие файлы."""
    active_registry = registry if registry is not None else default_registry()
    expected = expected_schemas(active_registry)
    output_dir.mkdir(parents=True, exist_ok=True)

    for existing in sorted(output_dir.glob(f"*{SCHEMA_SUFFIX}")):
        if existing.name not in expected:
            existing.unlink()

    written: list[Path] = []
    for filename, content in sorted(expected.items()):
        target = output_dir / filename
        target.write_text(content, encoding="utf-8", newline="\n")
        written.append(target)
    return written


def check_schemas(
    output_dir: Path = DEFAULT_CONTRACTS_DIR,
    registry: ContractRegistry | None = None,
) -> list[str]:
    """Сравнивает файлы на диске со схемами моделей; возвращает список расхождений."""
    active_registry = registry if registry is not None else default_registry()
    expected = expected_schemas(active_registry)
    if not output_dir.is_dir():
        return [f"Каталог схем не найден: {output_dir}"]

    errors: list[str] = []
    actual_files = {p.name: p for p in sorted(output_dir.glob(f"*{SCHEMA_SUFFIX}"))}

    for filename in sorted(set(actual_files) - set(expected)):
        errors.append(f"Лишний файл схемы на диске: {filename}")

    for filename, expected_text in sorted(expected.items()):
        if CYRILLIC_RE.search(expected_text):
            errors.append(f"Схема содержит кириллицу (только EN): {filename}")
        path = actual_files.get(filename)
        if path is None:
            errors.append(f"Отсутствует файл схемы: {filename}")
            continue
        actual_text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if actual_text != expected_text:
            errors.append(f"Схема устарела или изменена вручную: {filename}")

    return errors


def check_proc_schemas(proc_dir: Path = DEFAULT_PROC_DIR) -> list[str]:
    """Проверяет каталог схем процедур `/config/proc` на наличие и отсутствие лишних."""
    if not proc_dir.is_dir():
        return [f"Каталог схем процедур не найден: {proc_dir}"]
    errors: list[str] = []
    for extra in sorted(proc_dir.glob(f"*{SCHEMA_SUFFIX}")):
        errors.append(
            f"Неожиданный файл схемы процедуры в {proc_dir.name}: {extra.name}"
        )
    return errors


def build_parser() -> argparse.ArgumentParser:
    """Аргументы CLI экспортёра JSON Schema контрактов."""
    parser = argparse.ArgumentParser(
        prog="core.contracts.export",
        description="Экспорт и проверка JSON Schema контрактов SeisFlow",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Проверить соответствие файлов на диске моделям без записи",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_CONTRACTS_DIR,
        help="Каталог для файлов JSON Schema контрактов",
    )
    parser.add_argument(
        "--proc-dir",
        type=Path,
        default=DEFAULT_PROC_DIR,
        help="Каталог для файлов JSON Schema процедур",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI; возвращает 0 при успехе и 1 при расхождениях."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args(argv)
    output_dir: Path = args.output_dir
    proc_dir: Path = args.proc_dir

    if args.check:
        errors = check_schemas(output_dir=output_dir) + check_proc_schemas(
            proc_dir=proc_dir
        )
        if errors:
            for err in errors:
                logger.error("%s", err)
            return 1
        logger.info("Схемы контрактов актуальны: %s", output_dir)
        return 0

    written = export_schemas(output_dir=output_dir)
    proc_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Экспортировано схем контрактов: %d (%s)", len(written), output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
