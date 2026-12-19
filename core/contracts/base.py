"""Базовые типы и валидаторы переносимых контрактов SeisFlow.

Строгая зона (ARCHITECT.md §3): только stdlib, pydantic и platformdirs.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, ClassVar
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
)
from pydantic.json_schema import JsonSchemaValue

CONTRACT_SCHEMA_VERSION = "0.1"

SCHEMA_VERSION_PATTERN = r"^\d+\.\d+$"
SHA256_HEX_PATTERN = r"^[0-9a-f]{64}$"

MAX_JSON_DEPTH = 16

# Запрещённые ключевые слова секретов в произвольных JSON-словарях контрактов.
_SECRET_KEY_TOKENS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "access_key",
        "private_key",
        "credentials",
        "auth_token",
        "bearer",
        "aws_secret_access_key",
    }
)

# Параметры query-строки, указывающие на подписанный URL или утечку секрета.
_SIGNED_QUERY_KEYS = frozenset(
    {
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "awsaccesskeyid",
        "signature",
        "sig",
        "token",
        "secret",
        "password",
        "api_key",
        "apikey",
        "access_key",
    }
)

_SECRET_COMPOUND_MARKERS = (
    "api_key",
    "apikey",
    "access_key",
    "private_key",
    "auth_token",
    "access_token",
    "refresh_token",
    "session_token",
    "security_token",
    "bearer",
)

_PEM_HEADER_RE = re.compile(r"-----BEGIN [A-Z0-9 ]+-----")
_BEARER_VALUE_RE = re.compile(r"^\s*Bearer\s+\S+", re.IGNORECASE)
_URL_IN_TEXT_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s\"'<>]+")


def _validate_non_empty(value: str) -> str:
    """Проверяет, что строка не пуста и не состоит из одних пробелов."""
    if not value.strip():
        raise ValueError("Строка не должна быть пустой")
    return value


def _validate_utc_datetime(value: datetime) -> datetime:
    """Требует datetime с часовым поясом и нормализует его к UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Временная метка обязана содержать часовой пояс (UTC)")
    return value.astimezone(UTC)


def _validate_uuid_str(value: str) -> str:
    """Проверяет строковое представление UUID и возвращает каноническую форму."""
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError(f"Некорректный UUID: {value!r}") from exc
    return str(parsed)


def is_secret_key(key: str) -> bool:
    """True, если имя ключа указывает на секрет (исключая ссылки *_ref)."""
    lowered = key.strip().lower()
    if lowered.endswith("_ref"):
        return False
    if lowered in _SECRET_KEY_TOKENS:
        return True
    if any(marker in lowered for marker in _SECRET_COMPOUND_MARKERS):
        return True
    parts = set(re.split(r"[^a-z0-9]+", lowered))
    return bool(parts & {"password", "passwd", "secret", "credentials"})


def _check_query_for_secrets(raw_query: str) -> None:
    """Отклоняет параметры подписи и секретов в query или fragment URI."""
    if not raw_query:
        return
    query_keys = {k.lower() for k in parse_qs(raw_query, keep_blank_values=True)}
    forbidden = query_keys & _SIGNED_QUERY_KEYS
    if forbidden:
        joined = ", ".join(sorted(forbidden))
        raise ValueError(
            f"URI содержит запрещённые параметры подписи/секрета: {joined}"
        )


def validate_safe_uri(uri: str) -> str:
    """Отклоняет URI с пробелами по краям, учётными данными или signed URL."""
    _validate_non_empty(uri)
    if uri != uri.strip() or any(ord(ch) < 32 for ch in uri):
        raise ValueError(
            "URI не должен содержать крайние пробелы и управляющие символы"
        )
    parsed = urlsplit(uri)
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URI не должен содержать учётные данные")
    _check_query_for_secrets(parsed.query)
    _check_query_for_secrets(parsed.fragment)
    return uri


def check_safe_string_value(value: str) -> None:
    """Проверяет строковое значение на явные признаки секрета или signed URL."""
    if _PEM_HEADER_RE.search(value):
        raise ValueError("Значение содержит PEM-блок ключа/сертификата")
    if _BEARER_VALUE_RE.match(value):
        raise ValueError("Значение содержит Bearer-токен")
    for match in _URL_IN_TEXT_RE.finditer(value):
        validate_safe_uri(match.group(0))


def _validate_json_scalar(value: Any) -> str | int | float | bool | None:
    """Проверяет, что значение является безопасным JSON-скаляром."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Значения NaN и Infinity запрещены в контрактах")
        return value
    if isinstance(value, str):
        check_safe_string_value(value)
        return value
    raise ValueError(
        f"Недопустимый тип JSON-скаляра в контракте: {type(value).__name__}"
    )


def _validate_json_value(value: Any, *, depth: int = 0) -> Any:
    """Рекурсивно проверяет JSON-структуру на допустимые типы и отсутствие секретов."""
    if depth > MAX_JSON_DEPTH:
        raise ValueError(f"Превышена максимальная глубина JSON ({MAX_JSON_DEPTH})")
    if isinstance(value, (type(None), bool, int, float, str)):
        return _validate_json_scalar(value)
    if isinstance(value, list):
        return [_validate_json_value(item, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError("Ключи JSON-объекта обязаны быть строками")
            if is_secret_key(k):
                raise ValueError(f"Запрещённый ключ секрета в контракте: {k!r}")
            result[k] = _validate_json_value(v, depth=depth + 1)
        return result
    raise ValueError(f"Недопустимый тип значения в контракте: {type(value).__name__}")


def validate_json_mapping(value: dict[str, Any]) -> dict[str, Any]:
    """Проверяет словарь произвольных JSON-значений (params, payload, schema)."""
    validated = _validate_json_value(value, depth=0)
    if not isinstance(validated, dict):
        raise ValueError("Ожидался JSON-объект")
    return validated


def validate_scalar_mapping(value: Any) -> dict[str, str | int | float | bool | None]:
    """Проверяет плоский словарь безопасных JSON-скаляров до приведения типов."""
    if not isinstance(value, dict):
        raise ValueError("Ожидался словарь скалярных параметров")
    result: dict[str, str | int | float | bool | None] = {}
    for k, v in value.items():
        if not isinstance(k, str):
            raise ValueError("Ключи словаря обязаны быть строками")
        if is_secret_key(k):
            raise ValueError(f"Запрещённый ключ секрета в контракте: {k!r}")
        result[k] = _validate_json_scalar(v)
    return result


NonEmptyStr = Annotated[str, Field(min_length=1), AfterValidator(_validate_non_empty)]
UuidStr = Annotated[
    str, Field(min_length=32, max_length=36), AfterValidator(_validate_uuid_str)
]
UtcDatetime = Annotated[datetime, AfterValidator(_validate_utc_datetime)]
SafeUri = Annotated[str, Field(min_length=1), AfterValidator(validate_safe_uri)]
Sha256Hex = Annotated[str, Field(pattern=SHA256_HEX_PATTERN)]
SchemaVersionStr = Annotated[str, Field(pattern=SCHEMA_VERSION_PATTERN)]

JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
JsonObject = Annotated[dict[str, Any], AfterValidator(validate_json_mapping)]
ScalarMap = Annotated[dict[str, JsonScalar], BeforeValidator(validate_scalar_mapping)]


class ContractEnum(StrEnum):
    """Базовый StrEnum переносимых контрактов в JSON Schema."""

    __schema_description__: ClassVar[str] = ""

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        core_schema: Any,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        """Возвращает JSON Schema перечисления с английским description."""
        schema = dict(handler(core_schema))
        if cls.__schema_description__:
            schema["description"] = cls.__schema_description__
        return schema


class ContractModel(BaseModel):
    """Базовая неизменяемая модель переносимого контракта (уровень 2)."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )


class VersionedContractModel(ContractModel):
    """Базовая версионированная модель переносимого контракта."""

    schema_version: SchemaVersionStr = Field(
        default=CONTRACT_SCHEMA_VERSION,
        title="Schema Version",
        description="Contract schema version in MAJOR.MINOR format.",
    )
