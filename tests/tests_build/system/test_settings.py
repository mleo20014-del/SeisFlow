"""Проверки единого загрузчика настроек."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel, BeforeValidator, ConfigDict

from system.errors import SettingsInvalidError, SettingsNotFoundError
from system.paths import AppPaths, install_root
from system.settings import PercentOfMax, _require_number, deep_merge, load_settings

pytestmark = pytest.mark.unit


class Nested(BaseModel):
    """Вложенная модель для проверки глубокого слияния."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool
    value: int


class SampleSettings(BaseModel):
    """Тестовая модель секции настроек."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["1.0"]
    name: str
    nested: Nested
    items: list[int]
    percent_pct: PercentOfMax = 50


DEFAULTS = {
    "version": "1.0",
    "name": "default",
    "nested": {"enabled": True, "value": 1},
    "items": [1, 2, 3],
    "percent_pct": 50,
}


def _write(path: Path, data: dict) -> None:
    """Записывает JSON-файл, создавая родительские каталоги."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _load(
    tmp_path: Path, *, user: dict | None = None, defaults: dict = DEFAULTS
) -> SampleSettings:
    """Загружает тестовую секцию из defaults и необязательных переопределений."""
    defaults_root = tmp_path / "settings"
    _write(defaults_root / "sample.json", defaults)
    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    if user is not None:
        _write(paths.user_settings_dir / "sample.json", user)
    return load_settings(
        "sample", SampleSettings, paths=paths, defaults_root=defaults_root
    )


# --- глубокое слияние ----------------------------------------------------------


def test_deep_merge_nested_and_scalar() -> None:
    """Вложенные словари сливаются рекурсивно, скаляры заменяются."""
    merged = deep_merge({"a": {"b": 1, "c": 2}, "s": 1}, {"a": {"b": 9}, "s": 2})
    assert merged == {"a": {"b": 9, "c": 2}, "s": 2}


def test_deep_merge_replaces_list_wholesale() -> None:
    """Списки заменяются целиком, а не сливаются поэлементно."""
    merged = deep_merge({"items": [1, 2, 3]}, {"items": [9]})
    assert merged == {"items": [9]}


def test_deep_merge_adds_user_only_key() -> None:
    """Ключ, присутствующий только у пользователя, добавляется."""
    assert deep_merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}


# --- источники и порядок -------------------------------------------------------


def test_defaults_only(tmp_path: Path) -> None:
    """Без пользовательского файла применяются значения по умолчанию."""
    settings = _load(tmp_path)
    assert settings.name == "default"
    assert settings.nested.value == 1
    assert settings.items == [1, 2, 3]
    assert settings.percent_pct == 50.0


def test_user_overrides_win_deeply(tmp_path: Path) -> None:
    """Пользователь побеждает на верхнем и вложенном уровне; список заменяется."""
    settings = _load(
        tmp_path, user={"name": "user", "nested": {"value": 9}, "items": [9]}
    )
    assert settings.name == "user"
    assert settings.nested.enabled is True
    assert settings.nested.value == 9
    assert settings.items == [9]


def test_missing_user_file_uses_defaults(tmp_path: Path) -> None:
    """Отсутствие пользовательского файла — штатная ситуация."""
    assert _load(tmp_path).name == "default"


# --- ошибки --------------------------------------------------------------------


def test_missing_defaults_raises_not_found(tmp_path: Path) -> None:
    """Отсутствие файла defaults даёт SETTINGS_NOT_FOUND."""
    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    with pytest.raises(SettingsNotFoundError):
        load_settings("sample", SampleSettings, paths=paths, defaults_root=tmp_path)


def test_unreadable_user_file_raises_invalid(tmp_path: Path) -> None:
    """Файл с невалидным UTF-8 даёт SETTINGS_INVALID, а не UnicodeDecodeError."""
    defaults_root = tmp_path / "settings"
    _write(defaults_root / "sample.json", DEFAULTS)
    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    user_file = paths.user_settings_dir / "sample.json"
    user_file.parent.mkdir(parents=True, exist_ok=True)
    user_file.write_bytes(b"\xff\xfe{not json")
    with pytest.raises(SettingsInvalidError):
        load_settings(
            "sample", SampleSettings, paths=paths, defaults_root=defaults_root
        )


def test_user_path_not_a_file_raises_invalid(tmp_path: Path) -> None:
    """Каталог вместо файла переопределений даёт SETTINGS_INVALID."""
    defaults_root = tmp_path / "settings"
    _write(defaults_root / "sample.json", DEFAULTS)
    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    (paths.user_settings_dir / "sample.json").mkdir(parents=True, exist_ok=True)
    with pytest.raises(SettingsInvalidError):
        load_settings(
            "sample", SampleSettings, paths=paths, defaults_root=defaults_root
        )


def test_unknown_key_raises_invalid(tmp_path: Path) -> None:
    """Неизвестный ключ при extra=forbid даёт SETTINGS_INVALID с путём."""
    with pytest.raises(SettingsInvalidError) as exc_info:
        _load(tmp_path, user={"extra_key": 1})
    assert exc_info.value.params["path"]


def test_wrong_type_raises_invalid(tmp_path: Path) -> None:
    """Неверный тип значения даёт SETTINGS_INVALID с путём."""
    with pytest.raises(SettingsInvalidError) as exc_info:
        _load(tmp_path, user={"name": 123})
    assert exc_info.value.params["path"]


def test_wrong_version_raises_invalid(tmp_path: Path) -> None:
    """Неверная версия даёт SETTINGS_INVALID с путём."""
    with pytest.raises(SettingsInvalidError) as exc_info:
        _load(tmp_path, user={"version": "2.0"})
    assert exc_info.value.params["path"]


# --- проценты от максимума -----------------------------------------------------


@pytest.mark.parametrize("value", [0.01, 100])
def test_percent_accepts_boundaries(tmp_path: Path, value: float) -> None:
    """Границы диапазона (0, 100] принимаются."""
    settings = _load(tmp_path, user={"percent_pct": value})
    assert settings.percent_pct == float(value)


@pytest.mark.parametrize("value", [0, 100.1, -5, True, "60%"])
def test_percent_rejects_invalid_values(tmp_path: Path, value: object) -> None:
    """Ноль, выход за диапазон, bool и строки отклоняются."""
    with pytest.raises(SettingsInvalidError):
        _load(tmp_path, user={"percent_pct": value})


# --- правило суффикса `_pct` ----------------------------------------------------


def _percent_fields_without_suffix(model: type[BaseModel]) -> list[str]:
    """Имена полей типа PercentOfMax без суффикса `_pct`."""
    violations: list[str] = []
    for name, field in model.model_fields.items():
        is_percent = any(
            isinstance(item, BeforeValidator) and item.func is _require_number
            for item in field.metadata
        )
        if is_percent and not name.endswith("_pct"):
            violations.append(name)
    return violations


def test_percent_suffix_checker_catches_violation() -> None:
    """Негативный контроль: поле PercentOfMax без суффикса обнаруживается."""

    class Bad(BaseModel):
        percent: PercentOfMax

    assert _percent_fields_without_suffix(Bad) == ["percent"]


def test_no_percent_field_without_suffix() -> None:
    """Тестовая модель соблюдает правило суффикса `_pct`."""
    assert _percent_fields_without_suffix(SampleSettings) == []


# --- реальные секции -----------------------------------------------------------


def test_real_sections_validate(tmp_path: Path) -> None:
    """Реальные секции ui/hidpi и ui/tokens проходят валидацию."""
    from ui.hidpi.bootstrap import HidpiSettings
    from ui.theme.tokens import TokensSettings

    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    hidpi = load_settings("ui/hidpi", HidpiSettings, paths=paths)
    assert "linux-wayland" in hidpi.profiles
    tokens = load_settings("ui/tokens", TokensSettings, paths=paths)
    assert {"dark", "light"} <= set(tokens.themes)


def test_tokens_without_dark_theme_are_invalid(tmp_path: Path) -> None:
    """Отсутствие темы dark даёт SETTINGS_INVALID при загрузке."""
    from ui.theme.tokens import TokensSettings

    data = json.loads(
        (install_root() / "settings" / "ui" / "tokens.json").read_text(encoding="utf-8")
    )
    del data["themes"]["dark"]
    defaults_root = tmp_path / "settings"
    _write(defaults_root / "ui" / "tokens.json", data)
    paths = AppPaths(data_root=tmp_path / "data", user_id="u")
    with pytest.raises(SettingsInvalidError):
        load_settings(
            "ui/tokens", TokensSettings, paths=paths, defaults_root=defaults_root
        )
