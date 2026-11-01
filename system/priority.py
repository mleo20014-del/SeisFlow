"""Приоритет чтения конфигураций из /users/config.

Пользовательский приоритет = 1, default = 0. Побеждает большее число.
Сведения о системе и экраны не попадают в /users/config:
они пишутся только в /config/sys/system.json.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_PRIORITY = 0
USER_PRIORITY = 1


def _read_json_file(path: Path) -> dict[str, Any] | None:
    """Читает JSON-файл. Возвращает None, если файла нет или он повреждён."""
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        logger.exception("Не удалось прочитать %s, пропускаю.", path)
        return None


def read_config(default_path: Path, user_path: Path) -> dict[str, Any]:
    """Читает конфигурацию с приоритетом.

    Пользовательский файл (приоритет 1) перекрывает default (приоритет 0).
    На данном этапе — код-заглушка: применяет все JSON-конфиги.
    """
    result: dict[str, Any] = {}
    default_data = _read_json_file(default_path)
    user_data = _read_json_file(user_path)
    if default_data is not None:
        result.update(default_data)
    if user_data is not None:
        result.update(user_data)
    return result
