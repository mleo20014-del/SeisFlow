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
import sys
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any, Literal, cast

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


#: Сторож, отличающий «аргумент не передан» от «явно установить None»: не
#: переданный ключ сохраняет значение внешнего блока `bind_context`, тогда как
#: явный `None` сбрасывает его.
_UNSET: object = object()


@contextmanager
def bind_context(
    correlation_id: object = _UNSET,
    job_id: object = _UNSET,
    node_id: object = _UNSET,
) -> Generator[None]:
    """Устанавливает контекст корреляции на время блока и восстанавливает его.

    Ключ, не переданный во вложенный вызов, наследует значение внешнего блока:
    процесс может задать `correlation_id`, а вложенный блок задания — только
    `job_id`, не затирая сквозной идентификатор.
    """
    tokens: list[tuple[contextvars.ContextVar, contextvars.Token]] = []
    if correlation_id is not _UNSET:
        tokens.append(
            (
                _correlation_id,
                _correlation_id.set(cast("str | None", correlation_id)),
            )
        )
    if job_id is not _UNSET:
        tokens.append((_job_id, _job_id.set(cast("str | None", job_id))))
    if node_id is not _UNSET:
        tokens.append((_node_id, _node_id.set(cast("str | None", node_id))))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


class ContextFilter(logging.Filter):
    """Добавляет значения контекста корреляции в запись, не затирая `extra`.

    Значения из `extra={"correlation_id": ...}` сохраняются; контекстные
    переменные заполняют только поля, которых в записи ещё нет.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Заполняет контекстные поля записи, не перезаписывая `extra`."""
        if "correlation_id" not in record.__dict__:
            record.correlation_id = _correlation_id.get()
        if "job_id" not in record.__dict__:
            record.job_id = _job_id.get()
        if "node_id" not in record.__dict__:
            record.node_id = _node_id.get()
        return True


#: Известные слова секретных ключей. Ключ может иметь префикс из `_`/`-`
#: (`DB_PASSWORD`, `AWS_SECRET_ACCESS_KEY`, `X-Amz-Signature`), поэтому границы
#: ключа — не-алфавитно-цифровые символы с `_`, а не `\b`.
_SECRET_WORDS = "|".join(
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
    re.compile(
        rf"(?i)((?<![A-Za-z0-9_])(?:[A-Za-z0-9_-]*?(?:{_SECRET_WORDS}))"
        rf'(?![A-Za-z0-9_])\s*[:=]\s*)([^\s,"\'=]+)'
    ),
    # "key": "value" — устойчиво к JSON-экранированию \"key\": \"value\"
    re.compile(
        rf'(?i)(\\?"[A-Za-z0-9_-]*?(?:{_SECRET_WORDS})\\?"\s*[:=]\s*\\?")([^"\\]*)(\\?")'
    ),
    # 'key': 'value' — repr словаря Python с одинарными кавычками
    re.compile(rf"(?i)('[A-Za-z0-9_-]*?(?:{_SECRET_WORDS})'\s*[:=]\s*')([^']*)(')"),
    # Authorization: Bearer|Basic <токен> и authorization=токен
    re.compile(r'(?i)(\bauthorization\b\s*[:=]\s*(?:bearer|basic)?\s*)([^\s,"\']+)'),
    # presigned-параметр sig=...
    re.compile(r'(?i)(\bsig\b\s*=\s*)([^\s&"\']+)'),
    # user:pass@ в URL любой схемы
    re.compile(r"([a-z][a-z0-9+.-]*://[^/\s:@]+:)([^@\s]+)(@)"),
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


_SECRET_KEY_PATTERN = re.compile(rf"(?i)(?:{_SECRET_WORDS})$")


def _is_secret_key(key: Any) -> bool:
    """True, если ключ словаря оканчивается на известное секретное слово."""
    return isinstance(key, str) and _SECRET_KEY_PATTERN.search(key) is not None


def _mask_value(value: Any) -> Any:
    """Рекурсивно маскирует секреты в значении аргумента лога."""
    if isinstance(value, str):
        return mask_secrets(value)
    if isinstance(value, dict):
        return {
            key: MASK if _is_secret_key(key) else _mask_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_mask_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_mask_value(item) for item in value)
    return value


class SecretMaskingFilter(logging.Filter):
    """Маскирует секреты в сообщении и аргументах до форматирования."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Маскирует секреты в аргументах и, при их отсутствии, в сообщении."""
        if record.args:
            # При непустых args сообщение содержит %-плейсхолдеры и не трогается:
            # итоговую строку маскирует JsonFormatter после подстановки.
            record.args = _mask_value(record.args)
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
        """Форматтер с фиксированным именем процесса."""
        super().__init__()
        self._process = process

    def format(self, record: logging.LogRecord) -> str:
        """Форматирует запись одной JSON-строкой и маскирует секреты."""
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
        """Применяет фильтры и ставит запись в очередь; сбой не роняет поток."""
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


def use_utf8_stdio() -> None:
    """Переводит stdout и stderr процесса в UTF-8 независимо от локали ОС.

    Вызывается один раз в точке входа процесса. Нужна для русских сообщений
    в консоли Windows (cp1252) и в pipe; stdin приложение не читает.
    """
    for stream in (sys.stdout, sys.stderr):
        cast("TextIOWrapper", stream).reconfigure(encoding="utf-8")


def shutdown_logging() -> None:
    """Останавливает listener и снимает обработчики-очереди с корневого логгера."""
    global _listener
    if _listener is not None:
        _listener.stop()
        # QueueListener.stop не закрывает обработчики: открытый файл лога на
        # Windows блокирует удаление и ротацию каталога.
        for handler in _listener.handlers:
            handler.close()
        _listener = None
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, logging.handlers.QueueHandler):
            root.removeHandler(handler)
            handler.close()
