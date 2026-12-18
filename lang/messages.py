"""Каталог локализованных сообщений SeisFlow без Qt (`/lang/messages/`).

Используется не-Qt процессами и CLI для форматирования сообщений и ошибок по
`error_code` и ключам CLI. Язык определяется из локали ОС (`ru*` → `ru`,
иначе `en` по умолчанию) с поддержкой явного переопределения (будущая
настройка из окна «Настройки»).
"""

from __future__ import annotations

import json
import locale
import os
import string
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from lang.translator import LANG_DIR, LANGUAGES, resolve_language

MESSAGES_DIR = LANG_DIR / "messages"
GLOSSARY_PATH = LANG_DIR / "glossary.json"
DEFAULT_LANGUAGE = "en"

_FORMATTER = string.Formatter()


class _SafeFormatDict(dict[str, object]):
    """Словарь для безопасного format_map: отсутствующие плейсхолдеры не падают."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _normalize_locale_tag(raw: str | None) -> str | None:
    """Преобразует строку локали ОС (`ru_RU.UTF-8`, `Russian_Russia`) в `ru`/`en`."""
    if not raw:
        return None
    cleaned = raw.strip().split(".", 1)[0].split("@", 1)[0]
    if not cleaned or cleaned.upper() in {"C", "POSIX"}:
        return None
    normalized = cleaned.replace("-", "_")
    if normalized.lower().startswith("russian"):
        return "ru"
    return resolve_language(normalized)


def detect_system_language(
    *,
    override: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Определяет язык: override, иначе локаль ОС (`ru*` → `ru`, иначе `en`)."""
    if override is not None and override.strip():
        resolved_override = _normalize_locale_tag(override)
        return resolved_override if resolved_override is not None else DEFAULT_LANGUAGE

    source_env = env if env is not None else os.environ
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        raw = source_env.get(var)
        if raw:
            resolved = _normalize_locale_tag(raw)
            return resolved if resolved is not None else DEFAULT_LANGUAGE

    loc_name, _ = locale.getlocale()
    resolved_loc = _normalize_locale_tag(loc_name)
    return resolved_loc if resolved_loc is not None else DEFAULT_LANGUAGE


@lru_cache(maxsize=8)
def _load_catalog_cached(path_str: str) -> dict[str, str]:
    """Кэшированная загрузка JSON-каталога одного языка."""
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Каталог сообщений должен быть JSON-объектом: {path_str}")
    return {str(k): str(v) for k, v in raw.items()}


def load_messages(
    language: str,
    *,
    messages_dir: Path | None = None,
) -> dict[str, str]:
    """Загружает словарь сообщений для указанного языка (`ru` или `en`)."""
    lang = language if language in LANGUAGES else DEFAULT_LANGUAGE
    directory = messages_dir if messages_dir is not None else MESSAGES_DIR
    path = (directory / f"{lang}.json").resolve()
    return dict(_load_catalog_cached(str(path)))


def extract_placeholders(template: str) -> frozenset[str]:
    """Возвращает множество имён плейсхолдеров `{name}` в шаблоне."""
    names: set[str] = set()
    for _, field_name, _, _ in _FORMATTER.parse(template):
        if field_name:
            names.add(field_name.split(".", 1)[0].split("[", 1)[0])
    return frozenset(names)


def format_message(
    code: str,
    params: Mapping[str, object] | None = None,
    *,
    language: str | None = None,
    messages_dir: Path | None = None,
) -> str:
    """Форматирует сообщение из каталога по ключу на языке пользователя."""
    lang = (
        language if language in LANGUAGES else detect_system_language(override=language)
    )
    catalog = load_messages(lang, messages_dir=messages_dir)
    template = catalog.get(code)
    if template is None and lang != DEFAULT_LANGUAGE:
        template = load_messages(DEFAULT_LANGUAGE, messages_dir=messages_dir).get(code)
    if template is None:
        return code
    if not params:
        return template
    return template.format_map(_SafeFormatDict(params))


def format_error(
    error_code: str,
    params: Mapping[str, object] | None = None,
    *,
    language: str | None = None,
    messages_dir: Path | None = None,
) -> str:
    """Форматирует сообщение об ошибке с префиксом `[ERROR_CODE]`."""
    text = format_message(
        error_code,
        params=params,
        language=language,
        messages_dir=messages_dir,
    )
    return f"[{error_code}] {text}"
