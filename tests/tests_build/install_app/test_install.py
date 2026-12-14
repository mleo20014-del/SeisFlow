"""Проверки загрузки и установки бинарников без внешней сети."""

from __future__ import annotations

import hashlib
import stat
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

import pytest

from install_app.errors import (
    ArchiveError,
    BinaryInvalidError,
    ChecksumMismatchError,
    DownloadError,
    SyncError,
)
from install_app.install import install_binary, sync_dependencies
from install_app.manifest import SUPPORTED_PLATFORMS, AssetSpec, BinariesManifest
from install_app.settings import InstallSettings

_SETTINGS = InstallSettings(
    version="1.0",
    sync_timeout_seconds=60,
    download_timeout_seconds=60,
    version_check_timeout_seconds=60,
)


def _make_archive(archive_path: Path, member: str, content: bytes) -> str:
    """Создаёт локальный архив с одним файлом и возвращает его SHA-256."""
    source_dir = archive_path.parent / "source"
    source_dir.mkdir(exist_ok=True)
    source = source_dir / PurePosixPath(member).name
    source.write_bytes(content)
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.write(source, arcname=member)
    else:
        with tarfile.open(archive_path, "w:gz") as archive:
            archive.add(source, arcname=member)
    return hashlib.sha256(archive_path.read_bytes()).hexdigest()


def _asset(
    archive_path: Path, member: str, sha256: str, platform: str = "linux-x86_64"
) -> AssetSpec:
    return AssetSpec.model_validate(
        {
            "platform": platform,
            "archive": "zip" if archive_path.suffix == ".zip" else "tar.gz",
            "url": archive_path.as_uri(),
            "sha256": sha256,
            "member": member,
        }
    )


def _manifest(asset: AssetSpec) -> BinariesManifest:
    """Манифест NATS с обязательными пятью таргетами; актив может быть любым."""
    data = asset.model_dump(mode="json")
    assets = [asset]
    for platform in sorted(SUPPORTED_PLATFORMS - {asset.platform}):
        assets.append(AssetSpec.model_validate({**data, "platform": platform}))
    return BinariesManifest.model_validate(
        {
            "schema_version": "1.0",
            "binaries": [
                {
                    "name": "nats-server",
                    "version": "2.15.1",
                    "assets": [item.model_dump(mode="json") for item in assets],
                }
            ],
        }
    )


def _ok_version(binary: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess([str(binary)], 0, stdout=b"nats-server v2")


@pytest.mark.integration
def test_install_binary_from_local_archive(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.zip"
    sha256 = _make_archive(archive_path, "dir/nats-server.exe", b"binary")
    manifest = _manifest(
        _asset(archive_path, "dir/nats-server.exe", sha256, "windows-x86_64")
    )

    target = install_binary(
        manifest,
        "nats-server",
        "windows-x86_64",
        _SETTINGS,
        tmp_path / "bin",
        version_runner=_ok_version,
    )

    assert target.name == "nats-server.exe"
    assert target.read_bytes() == b"binary"
    assert list((tmp_path / "bin").iterdir()) == [target]


@pytest.mark.faults
def test_uv_sync_failure_rejects_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ненулевой код подготовки окружения — типизированный `INSTALL_SYNC_FAILED`."""

    def fake_run(*args: str, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args, 2, stdout=b"", stderr=b"uv error")

    monkeypatch.setattr("install_app.install.shutil.which", lambda _name: "/fake/uv")
    monkeypatch.setattr("install_app.install.subprocess.run", fake_run)

    with pytest.raises(SyncError) as exc_info:
        sync_dependencies(_SETTINGS, project_root=tmp_path)
    assert exc_info.value.error_code == "INSTALL_SYNC_FAILED"
    assert "uv" not in str(exc_info.value)


@pytest.mark.faults
def test_sync_failure_hides_env_manager(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`OSError` и `TimeoutExpired` не раскрывают менеджер окружения.

    Ни сообщение ошибки, ни её параметры не содержат команду или путь
    внутреннего менеджера (ADR_MVP, ограничение 4).
    """
    monkeypatch.setattr("install_app.install.shutil.which", lambda _name: "/fake/uv")

    def raise_os_error(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "/fake/uv")

    def raise_timeout(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired(["/fake/uv", "sync"], 60)

    for fake_run in (raise_os_error, raise_timeout):
        monkeypatch.setattr("install_app.install.subprocess.run", fake_run)
        with pytest.raises(SyncError) as exc_info:
            sync_dependencies(_SETTINGS, project_root=tmp_path)
        # str(exc) уходит в консоль CLI; params — в диагностику.
        assert "uv" not in str(exc_info.value)
        assert "uv" not in str(exc_info.value.params["reason"])


@pytest.mark.faults
def test_checksum_mismatch_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.tar.gz"
    _make_archive(archive_path, "dir/nats-server", b"binary")
    manifest = _manifest(_asset(archive_path, "dir/nats-server", "0" * 64))

    executed: list[Path] = []

    def spy_version(binary: Path) -> subprocess.CompletedProcess[bytes]:
        executed.append(binary)
        return _ok_version(binary)

    with pytest.raises(ChecksumMismatchError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=spy_version,
        )
    assert exc_info.value.error_code == "INSTALL_CHECKSUM_MISMATCH"
    # Бинарник не запускается до сверки суммы: проверка версии идёт после неё.
    assert executed == []
    # В целевом каталоге не остаётся ни бинарника, ни извлечённых файлов.
    bin_dir = tmp_path / "bin"
    assert not (bin_dir / "nats-server").exists()
    assert list(bin_dir.iterdir()) == []


@pytest.mark.faults
def test_corrupt_archive_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.tar.gz"
    archive_path.write_bytes(b"not an archive")
    sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    manifest = _manifest(_asset(archive_path, "dir/nats-server", sha256))

    with pytest.raises(ArchiveError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=_ok_version,
        )
    assert exc_info.value.error_code == "INSTALL_ARCHIVE_INVALID"
    assert not (tmp_path / "bin" / "nats-server").exists()


@pytest.mark.faults
def test_missing_archive_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "missing.tar.gz"
    manifest = _manifest(_asset(archive_path, "dir/nats-server", "0" * 64))

    with pytest.raises(DownloadError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=_ok_version,
        )
    assert exc_info.value.error_code == "INSTALL_DOWNLOAD_FAILED"
    assert not (tmp_path / "bin" / "nats-server").exists()


@pytest.mark.faults
def test_tar_symlink_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        member = tarfile.TarInfo("dir/nats-server")
        member.type = tarfile.SYMTYPE
        member.linkname = "/etc/passwd"
        archive.addfile(member)
    sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    manifest = _manifest(_asset(archive_path, "dir/nats-server", sha256))

    with pytest.raises(ArchiveError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=_ok_version,
        )
    assert exc_info.value.error_code == "INSTALL_ARCHIVE_INVALID"
    assert not (tmp_path / "bin" / "nats-server").exists()


@pytest.mark.faults
def test_zip_symlink_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        info = zipfile.ZipInfo("dir/nats-server.exe")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    manifest = _manifest(
        _asset(archive_path, "dir/nats-server.exe", sha256, "windows-x86_64")
    )

    with pytest.raises(ArchiveError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "windows-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=_ok_version,
        )
    assert exc_info.value.error_code == "INSTALL_ARCHIVE_INVALID"
    assert not (tmp_path / "bin" / "nats-server.exe").exists()


@pytest.mark.faults
def test_invalid_binary_rejects_install(tmp_path: Path) -> None:
    archive_path = tmp_path / "nats.tar.gz"
    sha256 = _make_archive(archive_path, "dir/nats-server", b"binary")
    manifest = _manifest(_asset(archive_path, "dir/nats-server", sha256))

    def broken_version(binary: Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([str(binary)], 1)

    with pytest.raises(BinaryInvalidError) as exc_info:
        install_binary(
            manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin",
            version_runner=broken_version,
        )
    assert exc_info.value.error_code == "INSTALL_BINARY_INVALID"
    assert not (tmp_path / "bin" / "nats-server").exists()
