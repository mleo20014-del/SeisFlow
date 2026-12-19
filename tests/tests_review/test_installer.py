"""Тесты установщика `seisflow --install`, манифеста и проверки SHA-256."""

from __future__ import annotations

import hashlib
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from install_app.cli import main as cli_main
from install_app.errors import (
    ArchiveError,
    ChecksumMismatchError,
    SyncError,
    UnsupportedPlatformError,
)
from install_app.install import install_binary
from install_app.manifest import (
    SUPPORTED_PLATFORMS,
    BinariesManifest,
    load_manifest,
    normalize_platform,
)
from install_app.settings import InstallSettings
from system.paths import resolve_paths

_SETTINGS = InstallSettings(
    version="1.0",
    sync_timeout_seconds=30,
    download_timeout_seconds=30,
    version_check_timeout_seconds=30,
)


def _make_manifest(archive_path: Path, sha256: str, member: str) -> BinariesManifest:
    """Строит минимальный валидный манифест `file://` для всех 4 платформ."""
    archive_kind = "zip" if archive_path.suffix == ".zip" else "tar.gz"
    return BinariesManifest.model_validate(
        {
            "schema_version": "1.0",
            "binaries": [
                {
                    "name": "nats-server",
                    "version": "2.15.1",
                    "assets": [
                        {
                            "platform": plat,
                            "archive": archive_kind,
                            "url": archive_path.as_uri(),
                            "sha256": sha256,
                            "member": member,
                        }
                        for plat in SUPPORTED_PLATFORMS
                    ],
                }
            ],
        }
    )


@pytest.mark.unit
def test_manifest_four_platforms_and_rejects_macos_intel() -> None:
    """Манифест поддерживает ровно 4 таргета и отклоняет `macos-x86_64`."""
    assert SUPPORTED_PLATFORMS == frozenset(
        {
            "linux-x86_64",
            "linux-aarch64",
            "windows-x86_64",
            "macos-arm64",
        }
    )
    manifest = load_manifest()
    nats = manifest.binaries[0]
    assert {a.platform for a in nats.assets} == SUPPORTED_PLATFORMS

    assert normalize_platform("Darwin", "arm64") == "macos-arm64"
    with pytest.raises(UnsupportedPlatformError):
        normalize_platform("Darwin", "x86_64")
    with pytest.raises(UnsupportedPlatformError):
        normalize_platform("Windows", "ARM64")


@pytest.mark.integration
def test_install_binary_verifies_sha256_before_extract_and_exec(tmp_path: Path) -> None:
    """SHA-256 сверяется до распаковки и запуска; валидный архив ставится атомарно."""
    src = tmp_path / "nats-server"
    src.write_bytes(b"fake-nats")
    archive = tmp_path / "nats.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(src, arcname="pkg/nats-server")
    good_sha = hashlib.sha256(archive.read_bytes()).hexdigest()

    ran: list[Path] = []

    def _runner(binary: Path) -> subprocess.CompletedProcess[bytes]:
        ran.append(binary)
        return subprocess.CompletedProcess([str(binary)], 0, stdout=b"v2")

    bad_manifest = _make_manifest(archive, "0" * 64, "pkg/nats-server")
    with pytest.raises(ChecksumMismatchError):
        install_binary(
            bad_manifest,
            "nats-server",
            "linux-x86_64",
            _SETTINGS,
            tmp_path / "bin_bad",
            version_runner=_runner,
        )
    assert ran == []

    ok_manifest = _make_manifest(archive, good_sha, "pkg/nats-server")
    target = install_binary(
        ok_manifest,
        "nats-server",
        "linux-x86_64",
        _SETTINGS,
        tmp_path / "bin_ok",
        version_runner=_runner,
    )
    assert target.read_bytes() == b"fake-nats"
    assert len(ran) == 1


@pytest.mark.faults
def test_install_cli_localized_errors_hide_env_manager(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Ошибки CLI выводятся локализованно с [ERROR_CODE], без traceback и без `uv`."""
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")

    def _fail_sync(settings: InstallSettings, project_root: Path | None = None) -> None:
        raise SyncError("Внутренняя ошибка uv")

    monkeypatch.setattr("install_app.cli.run_install", _fail_sync)
    assert cli_main(["--install"]) == 1
    err = capsys.readouterr().err
    assert "[INSTALL_SYNC_FAILED]" in err
    assert "uv" not in err
    assert "Traceback" not in err

    paths = resolve_paths()
    paths.user_settings_dir.mkdir(parents=True, exist_ok=True)
    (paths.user_settings_dir / "logging.json").write_text("{ broken", encoding="utf-8")
    monkeypatch.setenv("LC_ALL", "ru_RU.UTF-8")
    assert cli_main(["--install"]) == 1
    err_pre = capsys.readouterr().err
    assert "[SETTINGS_INVALID]" in err_pre
    assert "Traceback" not in err_pre


@pytest.mark.faults
def test_archive_symlink_and_bad_member_rejected(tmp_path: Path) -> None:
    """Архив с симлинком вместо бинарника отклоняется с `ArchiveError`."""
    zpath = tmp_path / "bad.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        info = zipfile.ZipInfo("pkg/nats-server")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    sha = hashlib.sha256(zpath.read_bytes()).hexdigest()
    manifest = _make_manifest(zpath, sha, "pkg/nats-server")

    with pytest.raises(ArchiveError):
        install_binary(
            manifest, "nats-server", "windows-x86_64", _SETTINGS, tmp_path / "bin"
        )
