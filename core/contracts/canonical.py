"""Каноническая сериализация JSON по стандарту RFC 8785 (JCS).

Реализация на стандартной библиотеке Python без внешних зависимостей
(строгая зона ARCHITECT.md §3). Возвращает детерминированные UTF-8 байты
для вычисления `node_hash`, `graph_hash` и `spec_digest`.
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel

from core.contracts.base import check_safe_string_value, is_secret_key
from core.contracts.errors import ErrorCode

MAX_SAFE_INT = (1 << 53) - 1
MIN_SAFE_INT = -MAX_SAFE_INT
MAX_CANONICAL_DEPTH = 64

_CONTROL_ESCAPES: dict[int, str] = {
    0x08: r"\b",
    0x09: r"\t",
    0x0A: r"\n",
    0x0C: r"\f",
    0x0D: r"\r",
    0x22: r"\"",
    0x5C: r"\\",
}


class CanonicalizationError(ValueError):
    """Ошибка канонической сериализации RFC 8785."""

    error_code: ErrorCode = ErrorCode.CANONICALIZATION_FAILED


def _split_float_digits(value: float) -> tuple[str, int]:
    """Извлекает значащие цифры и десятичный порядок n (|x| = 0.s * 10^n)."""
    rep = repr(abs(value))
    if "e" in rep or "E" in rep:
        mantissa, exp_str = rep.lower().split("e", 1)
        digits = mantissa.replace(".", "").rstrip("0")
        return digits, int(exp_str) + 1

    int_part, frac_part = rep.split(".", 1)
    if int_part != "0":
        digits = (int_part + frac_part).rstrip("0")
        return digits, len(int_part)

    stripped = frac_part.lstrip("0")
    leading_zeros = len(frac_part) - len(stripped)
    digits = stripped.rstrip("0")
    return digits, -leading_zeros


def _format_jcs_float(value: float) -> str:
    """Форматирует IEEE 754 float по ECMAScript Number::toString (RFC 8785 §3.2.2.3)."""
    if not math.isfinite(value):
        raise CanonicalizationError(
            f"Значение {value!r} запрещено в RFC 8785 canonical_json"
        )
    if value == 0.0:
        return "0"

    sign = "-" if math.copysign(1.0, value) < 0.0 else ""
    digits, n = _split_float_digits(value)
    k = len(digits)

    if k <= n <= 21:
        return f"{sign}{digits}{'0' * (n - k)}"
    if 0 < n <= 21:
        return f"{sign}{digits[:n]}.{digits[n:]}"
    if -6 < n <= 0:
        return f"{sign}0.{'0' * (-n)}{digits}"

    exp = n - 1
    exp_sign = "+" if exp >= 0 else "-"
    if k == 1:
        return f"{sign}{digits}e{exp_sign}{abs(exp)}"
    return f"{sign}{digits[0]}.{digits[1:]}e{exp_sign}{abs(exp)}"


def _format_jcs_string(value: str) -> str:
    """Экранирует строку по RFC 8785 §3.2.2.2 и отклоняет одиночные суррогаты."""
    try:
        check_safe_string_value(value)
    except ValueError as exc:
        raise CanonicalizationError(str(exc)) from exc

    out: list[str] = ['"']
    for ch in value:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise CanonicalizationError(
                f"Одиночный UTF-16 суррогат U+{code:04X} запрещён в RFC 8785"
            )
        escaped = _CONTROL_ESCAPES.get(code)
        if escaped is not None:
            out.append(escaped)
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _utf16_sort_key(key: str) -> bytes:
    """Ключ сортировки свойств объекта по UTF-16 code units (RFC 8785 §3.2.3)."""
    try:
        return key.encode("utf-16-be")
    except UnicodeEncodeError as exc:
        raise CanonicalizationError(
            f"Ключ объекта содержит недопустимый UTF-16 суррогат: {key!r}"
        ) from exc


def _serialize_mapping(value: dict[Any, Any], depth: int) -> str:
    """Сериализует JSON-объект с сортировкой ключей по UTF-16 code units."""
    validated_keys: list[str] = []
    for k in value:
        if not isinstance(k, str):
            raise CanonicalizationError("Ключи JSON-объекта обязаны быть строками")
        if is_secret_key(k):
            raise CanonicalizationError(
                f"Запрещённый ключ секрета при канонизации: {k!r}"
            )
        validated_keys.append(k)

    sorted_keys = sorted(validated_keys, key=_utf16_sort_key)
    items = [
        f"{_format_jcs_string(k)}:{_serialize_value(value[k], depth + 1)}"
        for k in sorted_keys
    ]
    return "{" + ",".join(items) + "}"


def _format_jcs_int(value: int) -> str:
    """Форматирует целое число в пределах IEEE 754 safe integer."""
    if value < MIN_SAFE_INT or value > MAX_SAFE_INT:
        raise CanonicalizationError(
            f"Целое число {value} выходит за пределы IEEE 754 safe integer"
        )
    return str(value)


def _serialize_value(value: Any, depth: int) -> str:
    """Рекурсивно сериализует значение в каноническую JSON-строку RFC 8785."""
    if depth > MAX_CANONICAL_DEPTH:
        raise CanonicalizationError(
            f"Превышена максимальная глубина канонизации ({MAX_CANONICAL_DEPTH})"
        )
    if isinstance(value, BaseModel):
        return _serialize_value(value.model_dump(mode="json"), depth)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return _format_jcs_int(value)
    if isinstance(value, float):
        return _format_jcs_float(value)
    if isinstance(value, str):
        return _format_jcs_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_serialize_value(item, depth + 1) for item in value) + "]"
    if isinstance(value, dict):
        return _serialize_mapping(value, depth)
    raise CanonicalizationError(
        f"Недопустимый тип значения для RFC 8785 canonical_json: {type(value).__name__}"
    )


def canonical_json_str(value: Any) -> str:
    """Возвращает каноническую строку JSON по RFC 8785 (JCS)."""
    return _serialize_value(value, 0)


def canonical_json(value: Any) -> bytes:
    """Возвращает канонические UTF-8 байты JSON по RFC 8785 (JCS)."""
    return canonical_json_str(value).encode("utf-8")
