"""Загрузка, проверка и установка бинарников SeisFlow.

Архив скачивается во временный каталог рядом с целевым, сумма сверяется с
манифестом до распаковки, извлекается только ожидаемый файл, бинарник
проверяется запуском и лишь затем атомарно занимает целевой путь.
"""

from __future__ import annotations

import hashlib
import hmac
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from install_app.errors import (
    ArchiveError,
    BinaryInvalidError,
    ChecksumMismatchError,
    DownloadError,
    SyncError,
)
from install_app.manifest import AssetSpec, BinariesManifest, PlatformKey, select_asset
from install_app.settings import InstallSettings
from system.paths import ensure_dir, install_root

#: Проверка версии бинарника; отдельный тип упрощает изоляцию тестов.
VersionRunner = Callable[[Path], subprocess.CompletedProcess[bytes]]


def _run_version(
    binary: Path, timeout_seconds: int
) -> subprocess.CompletedProcess[bytes]:
    """Запускает `<binary> --version`; сбой — типизированная ошибка."""
    try:
        return subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BinaryInvalidError(
            "Не удалось проверить версию бинарника",
            binary=str(binary),
            reason=str(exc),
        ) from exc


def _sync_failure_reason(exc: OSError | subprocess.TimeoutExpired) -> str:
    """Описание сбоя без команды и пути внутреннего менеджера окружения.

    `str(exc)` для `TimeoutExpired` содержит команду, а для `OSError` —
    путь к бинарнику менеджера, поэтому описание строится из класса и
    `strerror`.
    """
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"превышено время ожидания {exc.timeout} с"
    return f"{exc.__class__.__name__}: {exc.strerror or 'сбой операционной системы'}"


def sync_dependencies(
    settings: InstallSettings, project_root: Path | None = None
) -> None:
    """Воспроизводит окружение установки (ADR_MVP, ограничение 4)."""
    root = project_root if project_root is not None else install_root()
    uv_path = shutil.which("uv")
    if uv_path is None:
        raise SyncError("Не найден внутренний менеджер окружения", project=str(root))
    try:
        result = subprocess.run(
            [uv_path, "sync", "--locked", "--no-dev"],
            cwd=root,
            capture_output=True,
            timeout=settings.sync_timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SyncError(
            "Не удалось синхронизировать окружение приложения",
            project=str(root),
            reason=_sync_failure_reason(exc),
        ) from exc
    if result.returncode != 0:
        output = (result.stderr or result.stdout)[-2000:]
        raise SyncError(
            "Не удалось подготовить окружение приложения",
            project=str(root),
            code=result.returncode,
            reason=output.decode("utf-8", errors="replace"),
        )


def _download_archive(asset: AssetSpec, work_dir: Path, timeout_seconds: int) -> Path:
    """Скачивает архив и сверяет SHA-256 с манифестом."""
    archive_path = work_dir / f"{asset.platform}.{asset.archive}"
    digest = hashlib.sha256()
    try:
        with (
            urllib.request.urlopen(asset.url, timeout=timeout_seconds) as response,
            archive_path.open("wb") as target,
        ):
            while chunk := response.read(64 * 1024):
                digest.update(chunk)
                target.write(chunk)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise DownloadError(
            "Не удалось скачать архив",
            url=asset.url,
            reason=str(exc),
        ) from exc
    actual = digest.hexdigest()
    if not hmac.compare_digest(actual, asset.sha256):
        raise ChecksumMismatchError(
            "SHA-256 архива не совпал с манифестом",
            url=asset.url,
            expected=asset.sha256,
            actual=actual,
        )
    return archive_path


def _extract_member(asset: AssetSpec, archive_path: Path, work_dir: Path) -> Path:
    """Извлекает только ожидаемый обычный файл из архива."""
    extracted = work_dir / PurePosixPath(asset.member).name
    try:
        if asset.archive == "tar.gz":
            with tarfile.open(archive_path, "r:gz") as archive:
                member = archive.getmember(asset.member)
                if not member.isfile():
                    raise ValueError(f"член архива не является файлом: {asset.member}")
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError(f"член архива не читается: {asset.member}")
                with source, extracted.open("wb") as target:
                    shutil.copyfileobj(source, target)
        else:
            with zipfile.ZipFile(archive_path) as archive:
                info = archive.getinfo(asset.member)
                if info.is_dir():
                    raise ValueError(f"член архива является каталогом: {asset.member}")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError(f"член архива является ссылкой: {asset.member}")
                source = archive.open(info)
                with source, extracted.open("wb") as target:
                    shutil.copyfileobj(source, target)
    except (tarfile.TarError, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ArchiveError(
            "Не удалось извлечь бинарник из архива",
            archive=str(archive_path),
            member=asset.member,
            reason=str(exc),
        ) from exc
    try:
        if sys.platform != "win32":
            extracted.chmod(0o755)
    except OSError as exc:
        raise ArchiveError(
            "Не удалось выставить права бинарника",
            archive=str(archive_path),
            member=asset.member,
            reason=str(exc),
        ) from exc
    return extracted


def install_binary(
    manifest: BinariesManifest,
    name: str,
    platform: PlatformKey,
    settings: InstallSettings,
    bin_dir: Path,
    version_runner: VersionRunner | None = None,
) -> Path:
    """Устанавливает бинарник `name` для платформы и возвращает целевой путь."""
    asset = select_asset(manifest, name, platform)
    ensure_dir(bin_dir)

    target = bin_dir / PurePosixPath(asset.member).name
    with tempfile.TemporaryDirectory(dir=bin_dir, prefix="install-") as tmp_name:
        work_dir = Path(tmp_name)
        archive_path = _download_archive(
            asset, work_dir, settings.download_timeout_seconds
        )
        extracted = _extract_member(asset, archive_path, work_dir)

        runner = (
            version_runner
            if version_runner is not None
            else lambda binary: _run_version(
                binary, settings.version_check_timeout_seconds
            )
        )
        result = runner(extracted)
        if result.returncode != 0:
            raise BinaryInvalidError(
                "Бинарник не прошёл проверку версии",
                binary=str(target),
                code=result.returncode,
            )
        try:
            extracted.replace(target)
        except OSError as exc:
            raise BinaryInvalidError(
                "Не удалось заменить бинарник",
                binary=str(target),
                reason=str(exc),
            ) from exc
    return target


if __name__ == "__main__":
    from install_app.cli import main

    sys.exit(main())
