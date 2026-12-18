"""Модульные тесты каталога сообщений `/lang/messages/` и локали ОС."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lang.messages import (
    detect_system_language,
    extract_placeholders,
    format_error,
    format_message,
)
from lang.update_translations import check_message_catalogs

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"LC_ALL": "ru_RU.UTF-8"}, "ru"),
        ({"LANG": "ru"}, "ru"),
        ({"LC_MESSAGES": "Russian_Russia.1251"}, "ru"),
        ({"LC_ALL": "en_US.UTF-8"}, "en"),
        ({"LANG": "C"}, "en"),
        ({"LANG": "POSIX"}, "en"),
        ({"LANG": "de_DE.UTF-8"}, "en"),
    ],
)
def test_detect_system_language_from_env(env: dict[str, str], expected: str) -> None:
    """Определение языка из переменных локали ОС: ru* → ru, иначе en."""
    assert detect_system_language(env=env) == expected


def test_detect_system_language_override_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Явный override побеждает локаль ОС; пустая локаль даёт en по умолчанию."""
    assert detect_system_language(override="ru", env={"LANG": "en_US.UTF-8"}) == "ru"
    assert detect_system_language(override="en", env={"LANG": "ru_RU.UTF-8"}) == "en"
    assert detect_system_language(override="fr", env={"LC_ALL": "ru_RU.UTF-8"}) == "en"

    monkeypatch.setattr("lang.messages.locale.getlocale", lambda: (None, None))
    assert detect_system_language(env={}) == "en"


def test_format_message_and_error_safe_placeholders(tmp_path: Path) -> None:
    """format_message безопасно подставляет {name}, не падая на неполных params."""
    (tmp_path / "ru.json").write_text(
        json.dumps({"DEMO_ERR": "Ошибка в {path}: {reason}"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "en.json").write_text(
        json.dumps({"DEMO_ERR": "Error in {path}: {reason}"}, ensure_ascii=False),
        encoding="utf-8",
    )

    assert (
        format_message(
            "DEMO_ERR",
            {"path": "/tmp/a", "reason": "bad", "extra": 1},
            language="ru",
            messages_dir=tmp_path,
        )
        == "Ошибка в /tmp/a: bad"
    )
    assert (
        format_error(
            "DEMO_ERR", {"path": "/tmp/a"}, language="en", messages_dir=tmp_path
        )
        == "[DEMO_ERR] Error in /tmp/a: {reason}"
    )
    assert (
        format_message("UNKNOWN_KEY", language="fr", messages_dir=tmp_path)
        == "UNKNOWN_KEY"
    )
    assert extract_placeholders("a {x} b {y.attr}") == frozenset({"x", "y"})


def test_check_message_catalogs_catches_mismatch_and_invalid_files(
    tmp_path: Path,
) -> None:
    """check_message_catalogs проходит на репозитории и падает при расхождениях."""
    assert check_message_catalogs() == 0

    msg_dir = tmp_path / "messages"
    msg_dir.mkdir()
    glossary = tmp_path / "glossary.json"
    glossary.write_text(
        json.dumps({"schema_version": "0.1", "untranslatable_terms": ["SEG-Y"]}),
        encoding="utf-8",
    )
    (msg_dir / "ru.json").write_text(
        json.dumps({"K1": "Привет {name}"}, ensure_ascii=False), encoding="utf-8"
    )
    (msg_dir / "en.json").write_text(
        json.dumps({"K1": "Hello {name}"}), encoding="utf-8"
    )
    assert check_message_catalogs(lang_dir=tmp_path) == 0

    # Несовпадение плейсхолдеров.
    (msg_dir / "en.json").write_text(
        json.dumps({"K1": "Hello {other}"}), encoding="utf-8"
    )
    assert check_message_catalogs(lang_dir=tmp_path) == 1

    # Отсутствующий ключ.
    (msg_dir / "en.json").write_text(json.dumps({}), encoding="utf-8")
    assert check_message_catalogs(lang_dir=tmp_path) == 1

    # Пустое значение.
    (msg_dir / "en.json").write_text(json.dumps({"K1": "   "}), encoding="utf-8")
    assert check_message_catalogs(lang_dir=tmp_path) == 1

    # Отсутствующий глоссарий.
    (msg_dir / "en.json").write_text(
        json.dumps({"K1": "Hello {name}"}), encoding="utf-8"
    )
    glossary.unlink()
    assert check_message_catalogs(lang_dir=tmp_path) == 1
