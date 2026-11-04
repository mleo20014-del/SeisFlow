"""Чтение и запись контракта системы /config/sys/system.json.

Сериализация/десериализация через pydantic
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = PROJECT_ROOT / "config" / "sys" / "system.json"


class ScreenInfo(BaseModel):
    name: str
    device_pixel_ratio: float
    logical_dpi: float
    geometry: list[int]


class OsInfo(BaseModel):
    name: str
    session: str


class CpuInfo(BaseModel):
    threads: int


class GpuInfo(BaseModel):
    available: bool
    backend: str | None = None


class SystemContract(BaseModel):
    """Контракт системы."""

    model_config = {"populate_by_name": True}

    version: str
    os: OsInfo
    screens: list[ScreenInfo] = []
    cpu: CpuInfo
    gpu: GpuInfo


def write_system_contract(data: dict[str, Any], path: Path = CONTRACT_PATH) -> None:
    """Записывает профиль системы в system.json через pydantic."""
    path.parent.mkdir(parents=True, exist_ok=True)
    contract = SystemContract(**data)
    path.write_text(
        contract.model_dump_json(indent=2, ensure_ascii=False, by_alias=True),
        encoding="utf-8",
    )
    logger.info("Контракт системы записан в %s", path)


def load_system_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    """Читает system.json через pydantic. Возвращает пустой словарь, если файла нет."""
    if not path.is_file():
        logger.warning("Контракт системы не найден: %s", path)
        return {}
    try:
        contract = SystemContract.model_validate_json(path.read_text(encoding="utf-8"))
        return contract.model_dump(by_alias=True)
    except json.JSONDecodeError, OSError, ValueError:
        logger.exception("Не удалось прочитать %s. Возвращён пустой контракт.", path)
        return {}
