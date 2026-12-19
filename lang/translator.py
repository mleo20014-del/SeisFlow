"""Каталог переводов SeisFlow (без Qt).

Определяет поддерживаемые языки и пути к файлам переводов. Загрузка
`QTranslator` и установка переводчика выполняются в `ui/i18n.py`, так как
ARCHITECT.md §3 запрещает Qt вне `/ui` и `/viewer`.
"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LANG_DIR = PROJECT_ROOT / "lang"

TRANSLATION_PREFIX = "seisflow"
SOURCE_LANGUAGE = "ru"
LANGUAGES = ("ru", "en")
TRANSLATION_LANGUAGES = ("en",)


def translation_path(language: str, lang_dir: Path | None = None) -> Path:
    """Путь к скомпилированному `.qm` для языка перевода."""
    directory = lang_dir if lang_dir is not None else LANG_DIR
    return directory / f"{TRANSLATION_PREFIX}_{language}.qm"


def resolve_language(locale_name: str) -> str | None:
    """Язык по имени локали Qt (`en_US` → `en`, `ru_RU` → `ru`); None для прочих."""
    language = locale_name.split("_", 1)[0].lower()
    return language if language in LANGUAGES else None
