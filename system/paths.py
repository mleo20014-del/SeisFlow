"""Пути данных пользователя SeisFlow.

Раскладка — ARCHITECT.md §2:

    <data_root>/users/<user>/  переопределения настроек, history, mcp
    <data_root>/db/            базы данных
    <data_root>/logs/<part>/   логи частей
    <data_root>/backups/       резервные копии
    <data_root>/projects/      каталоги проектов

`data_root` определяется в порядке: переменная окружения `SEISFLOW_DATA_ROOT`,
затем `platformdirs.user_data_dir("SeisFlow")`. Каталоги создаются только явно
через `ensure_dir`.
"""

from __future__ import annotations

import getpass
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

from system.errors import (
    DataRootError,
    PathNotWritableError,
    ProjectNameError,
    UserIdError,
)

APP_NAME = "SeisFlow"


def install_root() -> Path:
    """Каталог установки: родитель пакета `system`."""
    return Path(__file__).resolve().parents[1]


def _normalize_user_id(value: str) -> str:
    """Заменяет разделители пути и непечатаемые символы на `_`."""
    cleaned = value.replace("\\", "_").replace("/", "_")
    return "".join(char if char.isprintable() else "_" for char in cleaned)


def _resolve_user_id() -> str:
    """Имя пользователя ОС с проверкой на пустое и зарезервированные имена."""
    try:
        user_id = _normalize_user_id(getpass.getuser())
    except (OSError, KeyError) as exc:
        raise UserIdError(
            "Не удалось определить пользователя операционной системы",
            reason=str(exc),
        ) from exc
    if not user_id or user_id in (".", ".."):
        raise UserIdError("Недопустимое имя пользователя ОС", user_id=user_id)
    return user_id


def _resolve_data_root(env: Mapping[str, str]) -> Path:
    """Каталог данных из окружения либо `platformdirs`."""
    raw = env.get("SEISFLOW_DATA_ROOT", "").strip()
    if raw:
        candidate = Path(raw).expanduser().resolve()
        if candidate.exists() and not candidate.is_dir():
            raise DataRootError(
                "SEISFLOW_DATA_ROOT указывает на файл, а не на каталог",
                path=str(candidate),
            )
        return candidate
    return Path(user_data_dir(APP_NAME))


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Пути данных приложения, вычисляемые от `data_root` и пользователя ОС."""

    data_root: Path
    user_id: str

    @property
    def user_dir(self) -> Path:
        """Каталог пользователя `<data_root>/users/<user_id>`."""
        return self.data_root / "users" / self.user_id

    @property
    def user_settings_dir(self) -> Path:
        """Каталог пользовательских переопределений настроек."""
        return self.user_dir / "settings"

    @property
    def db_dir(self) -> Path:
        """Каталог баз данных `<data_root>/db`."""
        return self.data_root / "db"

    @property
    def backups_dir(self) -> Path:
        """Каталог резервных копий `<data_root>/backups`."""
        return self.data_root / "backups"

    @property
    def projects_dir(self) -> Path:
        """Каталог проектов `<data_root>/projects`."""
        return self.data_root / "projects"

    def logs_dir(self, part: str) -> Path:
        """Каталог логов части `<data_root>/logs/<part>`."""
        return self.data_root / "logs" / part

    def project_root(self, slug: str) -> Path:
        """Каталог проекта `<data_root>/projects/<slug>`.

        Имя не должно быть пустым, `.`, `..` или содержать разделители пути.
        """
        if (
            not slug
            or slug in (".", "..")
            or "/" in slug
            or "\\" in slug
            or "\x00" in slug
        ):
            raise ProjectNameError("Недопустимое имя проекта", name=slug)
        return self.projects_dir / slug


def resolve_paths(env: Mapping[str, str] | None = None) -> AppPaths:
    """Вычисляет пути данных. Каталоги не создаёт."""
    if env is None:
        env = os.environ
    return AppPaths(data_root=_resolve_data_root(env), user_id=_resolve_user_id())


def ensure_dir(path: Path) -> Path:
    """Создаёт дерево каталогов и возвращает путь.

    Сбой создания/записи поднимает `PathNotWritableError`.
    """
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PathNotWritableError(
            "Не удалось создать каталог", path=str(path), reason=str(exc)
        ) from exc
    return path
