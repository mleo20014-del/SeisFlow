"""Проверки неблокирующего JSON-логирования."""

from __future__ import annotations

import json
import logging
import logging.handlers
from collections.abc import Iterator
from pathlib import Path

import pytest

from system.errors import PathNotWritableError, SettingsInvalidError
from system.logging import (
    MASK,
    LoggingSettings,
    SecretMaskingFilter,
    bind_context,
    configure_logging,
    mask_secrets,
    shutdown_logging,
)

pytestmark = pytest.mark.unit

_EXPECTED_FIELDS = {
    "ts",
    "level",
    "process",
    "logger",
    "correlation_id",
    "job_id",
    "node_id",
    "error_code",
    "message",
    "exc_info",
}


def _settings(**overrides: object) -> LoggingSettings:
    data: dict[str, object] = {
        "version": "1.0",
        "level": "INFO",
        "max_bytes": 10_000_000,
        "backup_count": 1,
    }
    data.update(overrides)
    return LoggingSettings.model_validate(data)


@pytest.fixture(autouse=True)
def _cleanup_logging() -> Iterator[None]:
    yield
    shutdown_logging()


def _configure(
    tmp_path: Path, part: str = "ui", process: str = "seisflow-ui", **overrides: object
) -> Path:
    """Настраивает логирование во временный каталог и возвращает путь к файлу."""
    logs_root = tmp_path / "logs"
    configure_logging(
        _settings(**overrides), part=part, process=process, logs_root=logs_root
    )
    return logs_root / part / f"{process}.log"


def _records(log_path: Path) -> list[dict]:
    """Разбирает JSON-строки файла лога."""
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_record_has_correlation_id(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    with bind_context(correlation_id="cid-123"):
        logging.getLogger("probe").info("сообщение")
    shutdown_logging()
    assert _records(log_path)[-1]["correlation_id"] == "cid-123"


def test_record_without_context_has_null(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    logging.getLogger("probe").info("сообщение")
    shutdown_logging()
    assert _records(log_path)[-1]["correlation_id"] is None


def test_record_has_exact_fields(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    logging.getLogger("probe").info("сообщение")
    shutdown_logging()
    assert set(_records(log_path)[-1]) == _EXPECTED_FIELDS


def test_root_uses_queue_handler(tmp_path: Path) -> None:
    _configure(tmp_path)
    handlers = logging.getLogger().handlers
    assert handlers and all(
        isinstance(handler, logging.handlers.QueueHandler) for handler in handlers
    )
    shutdown_logging()


def test_reconfigure_keeps_single_queue_handler(tmp_path: Path) -> None:
    first_log = _configure(tmp_path, process="seisflow-ui-first")
    logging.getLogger("probe").info("первая конфигурация")
    second_log = _configure(tmp_path, process="seisflow-ui-second")
    logging.getLogger("probe").info("вторая конфигурация")

    handlers = logging.getLogger().handlers
    assert len(handlers) == 1
    assert isinstance(handlers[0], logging.handlers.QueueHandler)
    shutdown_logging()

    first_text = first_log.read_text(encoding="utf-8")
    second_text = second_log.read_text(encoding="utf-8")
    assert "первая конфигурация" in first_text
    assert "вторая конфигурация" in second_text
    assert "вторая конфигурация" not in first_text
    assert first_text.count("первая конфигурация") == 1


def test_shutdown_closes_file_handler(tmp_path: Path) -> None:
    """После остановки файл лога закрыт (на Windows открытый файл не удалить)."""
    import system.logging as system_logging

    _configure(tmp_path)
    logging.getLogger("probe").info("сообщение")
    listener = system_logging._listener
    assert listener is not None
    handlers = list(listener.handlers)
    shutdown_logging()
    file_handlers = [
        handler
        for handler in handlers
        if isinstance(handler, logging.handlers.RotatingFileHandler)
    ]
    assert file_handlers
    assert all(handler.stream is None for handler in file_handlers)


def test_configure_logging_raises_on_unwritable_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fail(path: Path) -> Path:
        raise PathNotWritableError("Не удалось создать каталог", path=str(path))

    monkeypatch.setattr("system.logging.ensure_dir", _fail)
    with pytest.raises(PathNotWritableError):
        configure_logging(
            _settings(), part="ui", process="seisflow-ui", logs_root=tmp_path
        )


def test_rotation_creates_backup(tmp_path: Path) -> None:
    log_path = _configure(tmp_path, max_bytes=200, backup_count=1)
    for index in range(30):
        logging.getLogger("probe").info("сообщение номер %d", index)
    shutdown_logging()
    assert log_path.exists()
    assert log_path.with_suffix(".log.1").exists()


def test_error_code_from_seisflow_error(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    try:
        raise SettingsInvalidError("битые настройки", section="x", path="y")
    except SettingsInvalidError:
        logging.getLogger("probe").exception("сбой")
    shutdown_logging()
    record = _records(log_path)[-1]
    assert record["error_code"] == "SETTINGS_INVALID"
    assert record["exc_info"] is not None


def test_secret_masking(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    logging.getLogger("probe").info("password=%s token=%s", "hunter2", "abc123")
    logging.getLogger("probe").info("Заголовок: Authorization: Bearer deadbeef")
    try:
        raise ValueError("secret=super-secret-value")
    except ValueError:
        logging.getLogger("probe").exception("ошибка")
    shutdown_logging()
    text = log_path.read_text(encoding="utf-8")
    assert "hunter2" not in text
    assert "abc123" not in text
    assert "deadbeef" not in text
    assert "super-secret-value" not in text
    assert MASK in text


def test_plain_text_is_not_masked(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    logging.getLogger("probe").info("обычное сообщение без секретов")
    shutdown_logging()
    text = log_path.read_text(encoding="utf-8")
    assert "обычное сообщение без секретов" in text
    assert MASK not in text


def test_mask_secrets_patterns() -> None:
    assert mask_secrets("password=hunter2") == "password=[MASKED]"
    assert mask_secrets('"token": "abc"') == '"token": "[MASKED]"'
    assert (
        mask_secrets("Authorization: Bearer deadbeef")
        == "Authorization: Bearer [MASKED]"
    )
    assert mask_secrets("https://user:pass@host") == "https://user:[MASKED]@host"
    assert mask_secrets("sig=abcd") == "sig=[MASKED]"
    pem = "-----BEGIN RSA PRIVATE KEY-----\nAAAA\n-----END RSA PRIVATE KEY-----"
    masked = mask_secrets(pem)
    assert "AAAA" not in masked
    assert MASK in masked


def test_secret_masking_filter_masks_record() -> None:
    filter_ = SecretMaskingFilter()
    record = logging.LogRecord(
        "probe", logging.INFO, "f.py", 1, "password=hunter2", None, None
    )
    filter_.filter(record)
    assert record.msg == "password=[MASKED]"


def test_nested_bind_context_preserves_outer_keys(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    with bind_context(correlation_id="outer-c", job_id="outer-j"):
        with bind_context(correlation_id="inner-c"):
            logging.getLogger("probe").info("вложенный")
    shutdown_logging()
    record = _records(log_path)[-1]
    assert record["correlation_id"] == "inner-c"
    assert record["job_id"] == "outer-j"
    assert record["node_id"] is None


def test_context_filter_preserves_extra(tmp_path: Path) -> None:
    log_path = _configure(tmp_path)
    logging.getLogger("probe").info(
        "сообщение", extra={"correlation_id": "extra-c", "job_id": "extra-j"}
    )
    shutdown_logging()
    record = _records(log_path)[-1]
    assert record["correlation_id"] == "extra-c"
    assert record["job_id"] == "extra-j"


def test_mask_secrets_extended_patterns() -> None:
    """Ключи с префиксами через `_`/`-` и URL любых схем маскируются."""
    assert mask_secrets("DB_PASSWORD=hunter2") == "DB_PASSWORD=[MASKED]"
    assert (
        mask_secrets("AWS_SECRET_ACCESS_KEY=also-secret")
        == "AWS_SECRET_ACCESS_KEY=[MASKED]"
    )
    assert mask_secrets("X-Amz-Signature=deadbeef") == "X-Amz-Signature=[MASKED]"
    assert (
        mask_secrets("nats://user:pass@localhost") == "nats://user:[MASKED]@localhost"
    )
    assert mask_secrets("postgresql://user:pass@db") == "postgresql://user:[MASKED]@db"


def test_secret_masking_filter_masks_dict_arg() -> None:
    filter_ = SecretMaskingFilter()
    record = logging.LogRecord(
        "probe",
        logging.INFO,
        "f.py",
        1,
        "payload=%s",
        ({"token": "dict-secret"},),
        None,
    )
    filter_.filter(record)
    # LogRecord разворачивает одноэлементный кортеж со словарём в сам словарь.
    assert record.args == {"token": MASK}


def test_structured_secrets_never_reach_log(tmp_path: Path) -> None:
    """Вложенные словари, ключи с `_` и JSON-экранирование не пропускают секрет."""
    log_path = _configure(tmp_path)
    probe = logging.getLogger("probe")
    probe.info("payload=%s", {"token": "dict-secret-123"})
    probe.info("DB_PASSWORD=%s", "underscore-secret-123")
    probe.info('payload {"token": "%s"}', "json-secret-123")
    shutdown_logging()

    text = log_path.read_text(encoding="utf-8")
    assert "dict-secret-123" not in text
    assert "underscore-secret-123" not in text
    assert "json-secret-123" not in text
    assert MASK in text
