"""Единый закрытый реестр кодов ошибок SeisFlow (`ErrorCode`).

Каждый код из этого реестра обязан иметь локализованный шаблон сообщения в
`/lang/messages/ru.json` и `/lang/messages/en.json` (проверяется в CI).
Строгая зона (ARCHITECT.md §3): только stdlib.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Закрытый реестр машинно-читаемых кодов ошибок приложения."""

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        core_schema: Any,
        handler: Callable[[Any], dict[str, Any]],
    ) -> dict[str, Any]:
        """Возвращает JSON Schema с английским description для ErrorCode."""
        schema = dict(handler(core_schema))
        schema["description"] = (
            "Closed registry of machine-readable application error codes."
        )
        return schema

    # --- Системный слой (`system/errors.py`) ---
    INTERNAL_ERROR = "INTERNAL_ERROR"
    DATA_ROOT_INVALID = "DATA_ROOT_INVALID"
    PATH_NOT_WRITABLE = "PATH_NOT_WRITABLE"
    PROJECT_NAME_INVALID = "PROJECT_NAME_INVALID"
    USER_ID_UNAVAILABLE = "USER_ID_UNAVAILABLE"
    SETTINGS_NOT_FOUND = "SETTINGS_NOT_FOUND"
    SETTINGS_INVALID = "SETTINGS_INVALID"

    # --- UI bootstrap (`ui/qt_platform.py`) ---
    DISPLAY_UNAVAILABLE = "DISPLAY_UNAVAILABLE"

    # --- Установщик (`install_app/errors.py`) ---
    INSTALL_MANIFEST_INVALID = "INSTALL_MANIFEST_INVALID"
    INSTALL_PLATFORM_UNSUPPORTED = "INSTALL_PLATFORM_UNSUPPORTED"
    INSTALL_SYNC_FAILED = "INSTALL_SYNC_FAILED"
    INSTALL_DOWNLOAD_FAILED = "INSTALL_DOWNLOAD_FAILED"
    INSTALL_CHECKSUM_MISMATCH = "INSTALL_CHECKSUM_MISMATCH"
    INSTALL_ARCHIVE_INVALID = "INSTALL_ARCHIVE_INVALID"
    INSTALL_BINARY_INVALID = "INSTALL_BINARY_INVALID"

    # --- Контракты, канонизация и безопасность ---
    SCHEMA_INVALID = "SCHEMA_INVALID"
    CANONICALIZATION_FAILED = "CANONICALIZATION_FAILED"
    SECRET_LEAK_DETECTED = "SECRET_LEAK_DETECTED"

    # --- CORE: доступ, конкурентность, машина состояний, лимиты ---
    FORBIDDEN = "FORBIDDEN"
    REVISION_CONFLICT = "REVISION_CONFLICT"
    BACKPRESSURE = "BACKPRESSURE"
    SPEC_TOO_LARGE = "SPEC_TOO_LARGE"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    EXECUTION_SPEC_CONFLICT = "EXECUTION_SPEC_CONFLICT"
    MERGE_CONFLICT = "MERGE_CONFLICT"

    # --- Граф и семантическая валидация (`GRAPH-builder`) ---
    GRAPH_CYCLE = "GRAPH_CYCLE"
    UNKNOWN_NODE_TYPE = "UNKNOWN_NODE_TYPE"
    UNKNOWN_PORT = "UNKNOWN_PORT"
    PORT_TYPE_MISMATCH = "PORT_TYPE_MISMATCH"
    REQUIRED_INPUT_MISSING = "REQUIRED_INPUT_MISSING"
    DUPLICATE_EDGE = "DUPLICATE_EDGE"
    GROUP_BOUNDARY_VIOLATION = "GROUP_BOUNDARY_VIOLATION"
    GROUP_PORT_CONFLICT = "GROUP_PORT_CONFLICT"
    PARAMS_INVALID = "PARAMS_INVALID"
    PLACEMENT_INVALID = "PLACEMENT_INVALID"
    REGISTRY_REVISION_MISMATCH = "REGISTRY_REVISION_MISMATCH"

    # --- MANAGER, WORK и STORAGE ---
    SNAPSHOT_NOT_PINNED = "SNAPSHOT_NOT_PINNED"
    IMPLEMENTATION_DIGEST_MISMATCH = "IMPLEMENTATION_DIGEST_MISMATCH"
    RESOURCE_ESTIMATE_UNAVAILABLE = "RESOURCE_ESTIMATE_UNAVAILABLE"
    COMPILE_FAILED = "COMPILE_FAILED"
    DAG_TOKENIZATION_FAILED = "DAG_TOKENIZATION_FAILED"
    ICECHUNK_COMMIT_UNKNOWN = "ICECHUNK_COMMIT_UNKNOWN"
    DEVICE_UNAVAILABLE = "DEVICE_UNAVAILABLE"
    DEVICE_FALLBACK = "DEVICE_FALLBACK"
    WORKER_VERSION_MISMATCH = "WORKER_VERSION_MISMATCH"
