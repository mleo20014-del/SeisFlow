"""Манифест бинарников установщика и выбор актива по платформе.

Манифест — контракт уровня 2 (ARCHITECT.md §5): pydantic-модель с
`frozen=True`, `extra="forbid"` и `schema_version`. SHA-256 берётся из
официального `SHA256SUMS` релиза и закрепляется в репозитории.
"""

from __future__ import annotations

import json
import logging
import platform as platform_module
from pathlib import Path, PurePosixPath
from typing import Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from install_app.errors import ManifestError, UnsupportedPlatformError

logger = logging.getLogger(__name__)

MANIFEST_PATH = Path(__file__).resolve().parent / "binaries.json"

#: Поддерживаемые таргеты установщика (решение владельца, план Feature 0.1.3).
PlatformKey = Literal[
    "linux-x86_64",
    "linux-aarch64",
    "windows-x86_64",
    "macos-arm64",
    "macos-x86_64",
]

SUPPORTED_PLATFORMS: frozenset[str] = frozenset(get_args(PlatformKey))

#: Обязательные платформы для бинарников Pre-Flight. Отсутствие любого
#: таргета — дефект манифеста, а не «не поддерживаемая платформа».
REQUIRED_BINARY_PLATFORMS: dict[str, frozenset[str]] = {
    "nats-server": SUPPORTED_PLATFORMS,
}


class AssetSpec(BaseModel):
    """Один архив бинарника для поддерживаемой платформы."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    platform: PlatformKey
    archive: Literal["tar.gz", "zip"]
    url: str = Field(pattern=r"^(https|file)://")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    member: str = Field(min_length=1)

    @model_validator(mode="after")
    def _member_is_safe(self) -> Self:
        """Путь внутри архива: относительный, без `..`, с именем файла."""
        member = PurePosixPath(self.member)
        if member.is_absolute() or ".." in member.parts or not member.name:
            raise ValueError(f"недопустимый путь в архиве: {self.member}")
        return self


class BinarySpec(BaseModel):
    """Бинарник и его ассеты по платформам."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_.-]+$")
    version: str = Field(min_length=1, pattern=r"^[A-Za-z0-9.+-]+$")
    assets: tuple[AssetSpec, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _assets_are_unique(self) -> Self:
        """Одна платформа — один ассет; имя файла соответствует бинарнику."""
        platforms = [asset.platform for asset in self.assets]
        if len(platforms) != len(set(platforms)):
            raise ValueError(f"дубликат платформы в ассетах {self.name}")
        required = REQUIRED_BINARY_PLATFORMS.get(self.name)
        if required is not None and set(platforms) != required:
            missing = sorted(required - set(platforms))
            raise ValueError(
                f"у {self.name} нет обязательных платформ: {', '.join(missing)}"
            )
        for asset in self.assets:
            filename = PurePosixPath(asset.member).name
            if filename not in (self.name, f"{self.name}.exe"):
                raise ValueError(
                    f"ассет {asset.platform} указывает на {filename}, "
                    f"а не на {self.name}"
                )
        return self


class BinariesManifest(BaseModel):
    """Корень манифеста `install_app/binaries.json`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0"]
    binaries: tuple[BinarySpec, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _binaries_are_unique(self) -> Self:
        """Имя бинарника уникально."""
        names = [binary.name for binary in self.binaries]
        if len(names) != len(set(names)):
            raise ValueError("дубликат имени бинарника в манифесте")
        return self


def load_manifest(path: Path = MANIFEST_PATH) -> BinariesManifest:
    """Читает и валидирует манифест; повреждение — `INSTALL_MANIFEST_INVALID`."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError(
            "Манифест бинарников не читается", path=str(path), reason=str(exc)
        ) from exc
    try:
        return BinariesManifest.model_validate(data)
    except ValidationError as exc:
        raise ManifestError(
            "Манифест бинарников не прошёл валидацию",
            path=str(path),
            reason=str(exc),
        ) from exc


def normalize_platform(os_name: str, machine: str) -> PlatformKey:
    """Ключ платформы из ОС и архитектуры; иначе типизированный отказ."""
    os_key = os_name.strip().lower()
    machine_key = machine.strip().lower()
    if os_key == "linux":
        if machine_key in ("x86_64", "amd64"):
            return "linux-x86_64"
        if machine_key in ("aarch64", "arm64"):
            return "linux-aarch64"
    elif os_key == "windows":
        if machine_key in ("amd64", "x86_64"):
            return "windows-x86_64"
    elif os_key == "darwin":
        if machine_key in ("x86_64", "amd64"):
            return "macos-x86_64"
        if machine_key == "arm64":
            return "macos-arm64"
    raise UnsupportedPlatformError(
        "Платформа не входит в поддерживаемую матрицу установщика",
        os=os_key,
        machine=machine_key,
    )


def select_asset(
    manifest: BinariesManifest, name: str, platform: PlatformKey
) -> AssetSpec:
    """Ассет бинарника для платформы; отсутствие — ошибка манифеста."""
    for binary in manifest.binaries:
        if binary.name == name:
            for asset in binary.assets:
                if asset.platform == platform:
                    return asset
            raise ManifestError(
                "В манифесте нет ассета для поддерживаемой платформы",
                binary=name,
                platform=platform,
            )
    raise ManifestError("В манифесте нет обязательного бинарника", binary=name)


def current_platform() -> PlatformKey:
    """Платформа текущего процесса."""
    return normalize_platform(platform_module.system(), platform_module.machine())
