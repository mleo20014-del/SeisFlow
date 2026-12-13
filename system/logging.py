"""Неблокирующее JSON-логирование SeisFlow.

Каждый процесс настраивает `logging` один раз через `configure_logging`: записи
попадают в `QueueHandler`, а файл пишет `QueueListener` в отдельном потоке.
Формат — одна JSON-строка на запись. Значения `correlation_id` приходят из
`contextvars`, секреты маскируются фильтром и форматтером.
"""

from __future__ import annotations

import atexit
import contextvars
import json
import logging
import logging.config
import logging.handlers
import queue
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from system.errors import SeisFlowError
from system.paths import ensure_dir

MASK = "[MASKED]"

_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)
_job_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "job_id", default=None
)
_node_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "node_id", default=None
)


class LoggingSettings(BaseModel):
    """Настройки логирования (`settings/logging.json`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["1.0"]
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    max_bytes: int = Field(gt=0)
    backup_count: int = Field(ge=0)


@contextmanager
def bind_context(
    correlation_id: str | None = None,
    job_id: str | None = None,
    node_id: str | None = None,
) -> Iterator[None]:
    """Устанавливает контекст корреляции на время блока и восстанавливает его."""
    tokens = (
        _correlation_id.set(correlation_id),
        _job_id.set(job_id),
        _node_id.set(node_id),
    )
    try:
        yield
    finally:
        _correlation_id.reset(tokens[0])
        _job_id.reset(tokens[1])
        _node_id.reset(tokens[2])


class ContextFilter(logging.Filter):
    """Добавляет значения контекста корреляции в каждую запись."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = _correlation_id.get()
        record.job_id = _job_id.get()
        record.node_id = _node_id.get()
        return True


_SECRET_KEYS = "|".join(
    (
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "access_key",
        "secret_key",
        "private_key",
        "credential",
        "credentials",
        "signature",
        "session_token",
        "refresh_token",
    )
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # key=value и key: value
    re.compile(rf'(?i)(\b(?:{_SECRET_KEYS})\b\s*[:=]\s*)([^\s,"\'=]+)'),
    # "key": "value"
    re.compile(rf'(?i)("(?:{_SECRET_KEYS})"\s*[:=]\s*")([^"]*)(")'),
    # Authorization: Bearer|Basic <токен> и authorization=токен
    re.compile(r'(?i)(\bauthorization\b\s*[:=]\s*(?:bearer|basic)?\s*)([^\s,"\']+)'),
    # presigned-параметр sig=...
    re.compile(r'(?i)(\bsig\b\s*=\s*)([^\s&"\']+)'),
    # user:pass@ в URL
    re.compile(r"(https?://[^/\s:@]+:)([^@\s]+)(@)"),
    # PEM-блок приватного ключа
    re.compile(
        r"(-----BEGIN [^-]*PRIVATE KEY-----)(.*?)(-----END [^-]*PRIVATE KEY-----)",
        re.DOTALL,
    ),
)


def _mask_match(match: re.Match[str]) -> str:
    """Заменяет захваченный секрет (группа 2) на `[MASKED]`."""
    groups = list(match.groups())
    if len(groups) > 1:
        groups[1] = MASK
    return "".join(group for group in groups if group is not None)


def mask_secrets(text: str) -> str:
    """Заменяет значения секретов в строке на `[MASKED]`."""
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(_mask_match, text)
    return text


def _mask_value(value: Any) -> Any:
    """Маскирует строковое значение, если в нём есть секрет."""
    return mask_secrets(value) if isinstance(value, str) else value


class SecretMaskingFilter(logging.Filter):
    """Маскирует секреты в сообщении и аргументах до форматирования."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(_mask_value(arg) for arg in record.args)
            elif isinstance(record.args, dict):
                record.args = {
                    key: _mask_value(value) for key, value in record.args.items()
                }
            elif isinstance(record.args, str):
                record.args = mask_secrets(record.args)
        elif isinstance(record.msg, str):
            record.msg = mask_secrets(record.msg)
        return True


def _error_code(record: logging.LogRecord) -> str | None:
    """Код ошибки из `extra` или из типизованного исключения."""
    code = getattr(record, "error_code", None)
    if code is not None:
        return str(code)
    if record.exc_info and isinstance(record.exc_info[1], SeisFlowError):
        return record.exc_info[1].error_code
    return None


class JsonFormatter(logging.Formatter):
    """Форматирует запись одной JSON-строкой с полями по LOGGING-expert."""

    def __init__(self, process: str) -> None:
        super().__init__()
        self._process = process

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "process": self._process,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", None),
            "job_id": getattr(record, "job_id", None),
            "node_id": getattr(record, "node_id", None),
            "error_code": _error_code(record),
            "message": record.getMessage(),
            "exc_info": self.formatException(record.exc_info)
            if record.exc_info
            else None,
        }
        return mask_secrets(json.dumps(payload, ensure_ascii=False, default=str))


_listener: logging.handlers.QueueListener | None = None
_atexit_registered = False


class _QueueHandler(logging.handlers.QueueHandler):
    """QueueHandler, применяющий фильтры перед постановкой в очередь."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if not self.filter(record):
                return
            self.enqueue(self.prepare(record))
        except Exception:
            self.handleError(record)


def configure_logging(
    settings: LoggingSettings, *, part: str, process: str, logs_root: Path
) -> None:
    """Настраивает неблокирующее JSON-логирование процесса.

    Повторный вызов останавливает прежний listener и заменяет обработчики.
    """
    global _listener, _atexit_registered

    shutdown_logging()

    ensure_dir(logs_root / part)
    log_path = logs_root / part / f"{process}.log"

    records_queue: queue.Queue[logging.LogRecord] = queue.Queue()

    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {
                "context": {"()": ContextFilter},
                "secrets": {"()": SecretMaskingFilter},
            },
            "formatters": {
                "json": {"()": JsonFormatter, "process": process},
            },
            "handlers": {
                "queue": {
                    "class": "system.logging._QueueHandler",
                    "queue": records_queue,
                    "formatter": "json",
                    "filters": ["context", "secrets"],
                }
            },
            "root": {"level": settings.level, "handlers": ["queue"]},
        }
    )

    file_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=settings.max_bytes,
        backupCount=settings.backup_count,
        encoding="utf-8",
    )

    _listener = logging.handlers.QueueListener(
        records_queue, file_handler, respect_handler_level=True
    )
    _listener.start()

    if not _atexit_registered:
        atexit.register(shutdown_logging)
        _atexit_registered = True


def shutdown_logging() -> None:
    """Останавливает listener и снимает обработчики-очереди с корневого логгера."""
    global _listener
    if _listener is not None:
        _listener.stop()
        _listener = None
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, logging.handlers.QueueHandler):
            root.removeHandler(handler)
            handler.close()
