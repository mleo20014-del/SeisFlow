"""Логика жизненного цикла холстов: реестр, имена, политика закрытия (ui/actions).

Правила холстов хранятся здесь, визуальная часть (доки QtAds) — в ui/shape/canvas_host.py.
Закрытие холста не удаляет док-виджет: он возвращается в док-область и скрывается,
после чего кладётся в пул для переиспользования. Причина — BUG-001, см. develop/bugs.md.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class CanvasRegistry:
    """Реестр холстов: счётчик id не переиспользуется, id -> имя."""

    counter: int = 0
    names: dict[int, str] = field(default_factory=dict)

    def create(self) -> int:
        """Выделяет новый id и регистрирует холст с именем flow <id>."""
        self.counter += 1
        self.names[self.counter] = f"flow {self.counter}"
        return self.counter

    def rename(self, cid: int, new_name: str) -> tuple[bool, str]:
        """Переименовывает холст. Отклоняет пустое имя и дубликат."""
        name = new_name.strip()
        if not name:
            return False, "empty name"
        if any(other == name for oid, other in self.names.items() if oid != cid):
            return False, "duplicate name"
        self.names[cid] = name
        return True, "ok"

    def remove(self, cid: int) -> None:
        """Убирает холст из реестра."""
        self.names.pop(cid, None)

    def to_json(self) -> str:
        """Сериализует реестр для canvases.json."""
        return json.dumps({"counter": self.counter, "names": self.names})

    @classmethod
    def from_json(cls, payload: str) -> CanvasRegistry:
        """Восстанавливает реестр из строки JSON."""
        data = json.loads(payload)
        names = {int(key): value for key, value in data.get("names", {}).items()}
        return cls(counter=int(data.get("counter", 0)), names=names)

    def save(self, path: Path) -> None:
        """Атомарно сохраняет реестр в файл."""
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(self.to_json(), encoding="utf-8")
        temp.replace(path)

    @classmethod
    def load(cls, path: Path) -> CanvasRegistry:
        """Читает реестр из файла. Повреждённый файл даёт пустой реестр."""
        if not path.is_file():
            return cls()
        try:
            return cls.from_json(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError, OSError, ValueError:
            logger.exception(
                "Не удалось прочитать %s. Используется пустой реестр.", path
            )
            return cls()


@dataclass(frozen=True)
class CanvasSpec:
    """Описание холста, которое визуальный слой превращает в док-виджет."""

    cid: int
    name: str
    object_name: str


class CanvasActions:
    """Политика жизненного цикла холстов: создание, переименование, закрытие."""

    def __init__(self, registry: CanvasRegistry, host) -> None:
        self._registry = registry
        self._host = host

    @property
    def registry(self) -> CanvasRegistry:
        """Реестр холстов."""
        return self._registry

    def create(self) -> CanvasSpec:
        """Создаёт новый холст: выделяет id, имя и просит слой собрать док."""
        cid = self._registry.create()
        spec = CanvasSpec(
            cid=cid, name=self._registry.names[cid], object_name=f"dock.canvas.{cid}"
        )
        self._host.build_canvas(spec)
        logger.info("Создан холст %s", spec.name)
        return spec

    def rename(self, cid: int, new_name: str) -> tuple[bool, str]:
        """Переименовывает холст. Возвращает (успех, сообщение)."""
        ok, message = self._registry.rename(cid, new_name)
        if ok:
            self._host.rename_canvas(cid, self._registry.names[cid])
        return ok, message

    def close(self, cid: int) -> None:
        """Закрывает холст: хост возвращает док в область, скрывает и кладёт в пул."""
        if cid not in self._registry.names:
            return
        name = self._registry.names[cid]
        self._registry.remove(cid)
        self._host.recycle_canvas(cid)
        logger.info("Холст %s закрыт и отправлен в пул", name)
