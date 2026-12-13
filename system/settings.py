"""Единый загрузчик настроек SeisFlow.

Читает настройки по умолчанию из `/settings` и пользовательские переопределения
из `<data_root>/users/<user>/settings/`, глубоко сливает их и валидирует
pydantic-моделью с `extra="forbid"`. Настройки ресурсов задаются в процентах от
максимума (`PercentOfMax`) и не переводятся загрузчиком в абсолютные значения.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field, ValidationError

from system.errors import SettingsInvalidError, SettingsNotFoundError
from system.paths import AppPaths, install_root, resolve_paths


def _require_number(value: Any) -> Any:
    """Допускает только числа: отклоняет строки и булевы значения."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("значение должно быть числом")
    return value


#: Настройка ресурса в процентах от максимума: число в (0, 100]; имя поля
#: обязано оканчиваться суффиксом `_pct`.
PercentOfMax = Annotated[float, BeforeValidator(_require_number), Field(gt=0, le=100)]


def deep_merge(
    defaults: Mapping[str, Any], overrides: Mapping[str, Any]
) -> dict[str, Any]:
    """Глубокое слияние: словари рекурсивно, списки и скаляры заменяются."""
    merged = dict(defaults)
    for key, value in overrides.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_json(path: Path, section: str, *, required: bool) -> dict[str, Any]:
    """Читает JSON-файл настроек; типизованная ошибка при повреждении."""
    if not path.exists():
        if required:
            raise SettingsNotFoundError(
                "Файл настроек по умолчанию не найден", section=section, path=str(path)
            )
        return {}
    if not path.is_file():
        raise SettingsInvalidError(
            "Путь настроек не является файлом", section=section, path=str(path)
        )
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (ValueError, OSError) as exc:
        raise SettingsInvalidError(
            "Файл настроек не читается",
            section=section,
            path=str(path),
            reason=str(exc),
        ) from exc
    if not isinstance(data, dict):
        raise SettingsInvalidError(
            "Корень файла настроек должен быть объектом",
            section=section,
            path=str(path),
        )
    return data


def _validate[T: BaseModel](
    model: type[T],
    data: Mapping[str, Any],
    section: str,
    defaults_path: Path,
    user_path: Path,
) -> T:
    """Валидирует слитые настройки моделью; ошибка схемы — `SETTINGS_INVALID`."""
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        params: dict[str, object] = {
            "section": section,
            "path": str(defaults_path),
            "reason": str(exc),
        }
        if user_path.is_file():
            params["user_path"] = str(user_path)
        raise SettingsInvalidError("Настройки не прошли валидацию", **params) from exc


def load_settings[T: BaseModel](
    section: str,
    model: type[T],
    *,
    paths: AppPaths | None = None,
    defaults_root: Path | None = None,
) -> T:
    """Читает, глубоко сливает и валидирует настройки секции.

    `section` — путь секции без расширения, например `"ui/hidpi"` или
    `"ui/tokens"`. Источники в порядке возрастания приоритета: defaults из
    `<install>/settings`, затем переопределения из
    `<data_root>/users/<user>/settings`.
    """
    if paths is None:
        paths = resolve_paths()
    if defaults_root is None:
        defaults_root = install_root() / "settings"

    defaults_path = defaults_root / f"{section}.json"
    user_path = paths.user_settings_dir / f"{section}.json"

    defaults_data = _load_json(defaults_path, section, required=True)
    user_data = _load_json(user_path, section, required=False)

    return _validate(
        model, deep_merge(defaults_data, user_data), section, defaults_path, user_path
    )
