#!/usr/bin/env python3
"""Обновление и компиляция переводов Qt Linguist.

Шаг 1 (lupdate): сканирует исходники `.py` → обновляет `.ts`.
Шаг 2 (lrelease): компилирует `.ts` → `.qm`.

Использование:
    uv run python lang/update_translations.py            # lupdate + lrelease
    uv run python lang/update_translations.py --release  # только lrelease
    uv run python lang/update_translations.py --check    # проверить актуальность .qm
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from lang.messages import extract_placeholders
from lang.translator import LANGUAGES as MESSAGE_LANGUAGES
from lang.translator import TRANSLATION_LANGUAGES

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LANG_DIR = PROJECT_ROOT / "lang"

LANGUAGES = TRANSLATION_LANGUAGES

# Исходники для lupdate (без форка ui/NodeGraphQt).
SOURCE_DIRS = (
    str(PROJECT_ROOT / "ui" / "shapes"),
    str(PROJECT_ROOT / "ui" / "theme"),
    str(PROJECT_ROOT / "ui" / "icons"),
    str(PROJECT_ROOT / "ui" / "hidpi"),
    str(PROJECT_ROOT / "ui" / "i18n.py"),
    str(PROJECT_ROOT / "main.py"),
)

logger = logging.getLogger(__name__)


def _pyside6_dir() -> Path | None:
    """Каталог пакета PySide6, где лежат бинарники lupdate/lrelease."""
    spec = importlib.util.find_spec("PySide6")
    if spec is None:
        return None
    locations = spec.submodule_search_locations or []
    return Path(locations[0]) if locations else None


def find_tool(name: str) -> str | None:
    """Ищет lupdate/lrelease: бинарник в пакете PySide6, затем pyside6-<name> в PATH."""
    pyside6 = _pyside6_dir()
    if pyside6 is not None:
        candidate = pyside6 / (name + (".exe" if sys.platform == "win32" else ""))
        if candidate.exists():
            return str(candidate)
    return shutil.which(f"pyside6-{name}")


def render_ts(lupdate_bin: str, language: str, ts_file: Path) -> bool:
    """Обновляет `.ts` в указанном файле из исходников через `lupdate`.

    Если файл уже содержит переводы, `lupdate` сохраняет их и лишь дописывает
    новые/убирает устаревшие сообщения; для свежего файла все переводы будут
    пустыми (`unfinished`).
    """
    cmd = [
        lupdate_bin,
        "-extensions",
        "py",
        "-no-obsolete",
        "-locations",
        "relative",
        "-source-language",
        "ru",
        "-target-language",
        language,
        *SOURCE_DIRS,
        "-ts",
        str(ts_file),
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        logger.error("lupdate не выполнился для %s: %s", language, result.stderr)
        return False
    return True


def run_lupdate(lupdate_bin: str, language: str) -> bool:
    """Обновляет `.ts` для языка из исходников."""
    ts_file = LANG_DIR / f"seisflow_{language}.ts"
    return render_ts(lupdate_bin, language, ts_file)


def run_lrelease(lrelease_bin: str, language: str) -> bool:
    """Компилирует `.ts` → `.qm`."""
    ts_file = LANG_DIR / f"seisflow_{language}.ts"
    qm_file = LANG_DIR / f"seisflow_{language}.qm"
    cmd = [lrelease_bin, "-fail-on-unfinished", str(ts_file), "-qm", str(qm_file)]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        logger.error("lrelease не выполнился для %s: %s", language, result.stderr)
        return False
    return True


def unfinished_messages(ts_file: Path) -> list[str]:
    """Источники строк с незавершённым или пустым переводом."""
    root = ElementTree.parse(ts_file).getroot()
    unfinished: list[str] = []
    for message in root.iter("message"):
        source = message.findtext("source") or ""
        translation = message.find("translation")
        if translation is None:
            unfinished.append(source)
            continue
        if (
            translation.get("type") == "unfinished"
            or not (translation.text or "").strip()
        ):
            unfinished.append(source)
    return unfinished


def _qm_is_current(ts_file: Path, qm_file: Path, lrelease_bin: str) -> bool:
    """True, если свежая компиляция `.ts` побайтно совпадает с `.qm`.

    Сбой запуска `lrelease` поднимает `RuntimeError`: это не «устаревший» файл,
    а неисправность инструмента, и она не должна маскироваться под статус.
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_qm = Path(tmp) / qm_file.name
        cmd = [lrelease_bin, "-fail-on-unfinished", str(ts_file), "-qm", str(tmp_qm)]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"lrelease не выполнился для {ts_file.name}: {result.stderr.strip()}"
            )
        return qm_file.read_bytes() == tmp_qm.read_bytes()


def _language_errors(lang_dir: Path, language: str, lrelease_bin: str) -> list[str]:
    """Ошибки одной пары `.ts`/`.qm`."""
    ts_file = lang_dir / f"seisflow_{language}.ts"
    qm_file = lang_dir / f"seisflow_{language}.qm"
    if not ts_file.is_file():
        return [f"отсутствует {ts_file.name}"]

    errors: list[str] = []
    unfinished = unfinished_messages(ts_file)
    if unfinished:
        errors.append(f"{ts_file.name}: незавершённые переводы ({len(unfinished)})")
    if not qm_file.is_file():
        errors.append(f"отсутствует {qm_file.name}")
        return errors

    try:
        is_current = _qm_is_current(ts_file, qm_file, lrelease_bin)
    except RuntimeError as exc:
        return errors + [str(exc)]
    if not is_current:
        errors.append(f"{qm_file.name}: устарел относительно {ts_file.name}")
    return errors


def check_translations(
    lang_dir: Path = LANG_DIR,
    languages: tuple[str, ...] = LANGUAGES,
    lrelease_bin: str | None = None,
) -> int:
    """Проверяет `.ts` и `.qm`: без незавершённых строк, `.qm` актуальны."""
    if lrelease_bin is None:
        lrelease_bin = find_tool("lrelease")
    if lrelease_bin is None:
        logger.error("lrelease не найден")
        return 1

    errors: list[str] = []
    for language in languages:
        errors.extend(_language_errors(lang_dir, language, lrelease_bin))

    if errors:
        for error in errors:
            logger.error("%s", error)
        return 1
    logger.info(
        "Переводы актуальны: %s", ", ".join(f"seisflow_{lang}" for lang in languages)
    )
    return 0


def _ts_content(ts_file: Path) -> list[tuple[str, str, str | None, bool]]:
    """Семантический слепок `.ts`: контекст, источник, перевод, незавершённость.

    `<location>` не входит: это навигационные метаданные, зависящие от пути
    вывода `lupdate`, а не от содержания перевода.
    """
    root = ElementTree.parse(ts_file).getroot()
    items: list[tuple[str, str, str | None, bool]] = []
    for context in root.iter("context"):
        ctx = context.findtext("name") or ""
        for message in context.iter("message"):
            source = message.findtext("source") or ""
            translation = message.find("translation")
            if translation is None:
                items.append((ctx, source, None, False))
                continue
            text = translation.text or ""
            unfinished = translation.get("type") == "unfinished"
            items.append((ctx, source, text, unfinished))
    return sorted(items)


def _ts_current_errors(lang_dir: Path, language: str, lupdate_bin: str) -> list[str]:
    """Ошибки свежести `.ts` относительно исходников."""
    ts_file = lang_dir / f"seisflow_{language}.ts"
    if not ts_file.is_file():
        return [f"отсутствует {ts_file.name}"]

    with tempfile.TemporaryDirectory() as tmp:
        rendered = Path(tmp) / ts_file.name
        # Копия с переводами нужна: lupdate сохраняет существующие переводы и
        # дописывает новые/убирает устаревшие, а свежий файл был бы пустым.
        shutil.copyfile(ts_file, rendered)
        if not render_ts(lupdate_bin, language, rendered):
            return [f"{ts_file.name}: lupdate не выполнился"]
        if _ts_content(ts_file) != _ts_content(rendered):
            return [f"{ts_file.name}: устарел относительно исходников"]
    return []


def check_sources_current(
    lang_dir: Path = LANG_DIR,
    languages: tuple[str, ...] = LANGUAGES,
    lupdate_bin: str | None = None,
) -> int:
    """Проверяет, что `.ts` соответствуют исходникам (вывод `lupdate` без diff)."""
    if lupdate_bin is None:
        lupdate_bin = find_tool("lupdate")
    if lupdate_bin is None:
        logger.error("lupdate не найден")
        return 1

    errors: list[str] = []
    for language in languages:
        errors.extend(_ts_current_errors(lang_dir, language, lupdate_bin))

    if errors:
        for error in errors:
            logger.error("%s", error)
        return 1
    logger.info("Файлы .ts актуальны: %s", ", ".join(languages))
    return 0


def _read_message_catalog(path: Path) -> tuple[dict[str, str] | None, list[str]]:
    """Читает JSON-каталог сообщений и проверяет типы/непустоту значений."""
    if not path.is_file():
        return None, [f"отсутствует каталог сообщений {path.name}"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, [f"{path.name}: некорректный JSON ({exc})"]
    if not isinstance(raw, dict):
        return None, [f"{path.name}: корень обязан быть JSON-объектом"]

    errors: list[str] = []
    catalog: dict[str, str] = {}
    for key, val in raw.items():
        if not isinstance(key, str) or not isinstance(val, str) or not val.strip():
            errors.append(f"{path.name}: пустое или нестроковое значение ключа {key!r}")
        else:
            catalog[key] = val
    return catalog, errors


def _validate_glossary(glossary_path: Path) -> list[str]:
    """Проверяет наличие и структуру `/lang/glossary.json`."""
    if not glossary_path.is_file():
        return [f"отсутствует глоссарий {glossary_path.name}"]
    try:
        raw = json.loads(glossary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{glossary_path.name}: некорректный JSON ({exc})"]
    terms = raw.get("untranslatable_terms") if isinstance(raw, dict) else None
    if (
        not isinstance(terms, list)
        or not terms
        or not all(isinstance(t, str) and t.strip() for t in terms)
    ):
        return [f"{glossary_path.name}: некорректный список untranslatable_terms"]
    return []


def _compare_catalog_pair(
    base_lang: str,
    base_cat: dict[str, str],
    other_lang: str,
    other_cat: dict[str, str],
) -> list[str]:
    """Сравнивает ключи и плейсхолдеры двух языковых каталогов."""
    errors: list[str] = []
    missing = sorted(set(base_cat) - set(other_cat))
    extra = sorted(set(other_cat) - set(base_cat))
    if missing:
        errors.append(
            f"{other_lang}.json: отсутствуют ключи ({', '.join(missing[:5])})"
        )
    if extra:
        errors.append(f"{other_lang}.json: лишние ключи ({', '.join(extra[:5])})")
    for key in sorted(set(base_cat) & set(other_cat)):
        if extract_placeholders(base_cat[key]) != extract_placeholders(other_cat[key]):
            errors.append(
                f"Несовпадение плейсхолдеров для ключа {key!r} "
                f"({base_lang} vs {other_lang})"
            )
    return errors


def check_message_catalogs(
    lang_dir: Path = LANG_DIR,
    languages: tuple[str, ...] = MESSAGE_LANGUAGES,
) -> int:
    """Проверяет `/lang/messages/{ru,en}.json` и `glossary.json` на согласованность."""
    messages_dir = lang_dir / "messages"
    errors: list[str] = _validate_glossary(lang_dir / "glossary.json")
    catalogs: dict[str, dict[str, str]] = {}

    for language in languages:
        cat, cat_errors = _read_message_catalog(messages_dir / f"{language}.json")
        errors.extend(cat_errors)
        if cat is not None:
            catalogs[language] = cat

    if len(catalogs) >= 2:
        base_lang = languages[0]
        base_cat = catalogs[base_lang]
        for other_lang in languages[1:]:
            errors.extend(
                _compare_catalog_pair(
                    base_lang, base_cat, other_lang, catalogs[other_lang]
                )
            )

    if errors:
        for error in errors:
            logger.error("%s", error)
        return 1
    logger.info("Каталоги сообщений актуальны: %s", ", ".join(languages))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Аргументы CLI скрипта обновления переводов."""
    parser = argparse.ArgumentParser(
        description="Обновление и компиляция переводов Qt Linguist"
    )
    parser.add_argument(
        "--release", action="store_true", help="Только компилировать .ts → .qm"
    )
    parser.add_argument(
        "--check", action="store_true", help="Проверить актуальность .qm (для CI)"
    )
    return parser


def main() -> int:
    """Точка входа CLI."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()

    if args.check:
        qm_code = check_translations()
        ts_code = check_sources_current()
        msg_code = check_message_catalogs()
        return 1 if qm_code or ts_code or msg_code else 0

    errors = 0
    if not args.release:
        lupdate_bin = find_tool("lupdate")
        if lupdate_bin is None:
            logger.error("lupdate не найден")
            return 1
        for language in LANGUAGES:
            if not run_lupdate(lupdate_bin, language):
                errors += 1

    lrelease_bin = find_tool("lrelease")
    if lrelease_bin is None:
        logger.error("lrelease не найден")
        return 1
    for language in LANGUAGES:
        if not run_lrelease(lrelease_bin, language):
            errors += 1

    if errors:
        return 1
    logger.info("Переводы обновлены: %s", ", ".join(LANGUAGES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
