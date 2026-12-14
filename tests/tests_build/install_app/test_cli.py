"""Проверки CLI установки SeisFlow."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

from install_app.cli import main, run_install
from install_app.errors import SyncError
from install_app.install import VersionRunner
from install_app.manifest import SUPPORTED_PLATFORMS, BinariesManifest
from install_app.settings import InstallSettings
from system.paths import AppPaths, resolve_paths
from system.settings import load_settings

_SETTINGS = InstallSettings(
    version="1.0",
    sync_timeout_seconds=60,
    download_timeout_seconds=60,
    version_check_timeout_seconds=60,
)


def _local_manifest(tmp_path: Path) -> Path:
    """Манифест с ассетами `file://` для пяти таргетов — установка без сети."""
    source_dir = tmp_path / "source"
    source_dir.mkdir(exist_ok=True)
    source = source_dir / "nats-server"
    source.write_bytes(b"binary")
    archive_path = tmp_path / "nats.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(source, arcname="dir/nats-server")
    sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    base_asset = {
        "archive": "tar.gz",
        "url": archive_path.as_uri(),
        "sha256": sha256,
        "member": "dir/nats-server",
    }
    manifest = BinariesManifest.model_validate(
        {
            "schema_version": "1.0",
            "binaries": [
                {
                    "name": "nats-server",
                    "version": "2.15.1",
                    "assets": [
                        {**base_asset, "platform": platform}
                        for platform in SUPPORTED_PLATFORMS
                    ],
                }
            ],
        }
    )
    manifest_path = tmp_path / "binaries.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return manifest_path


def _ok_version(binary: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess([str(binary)], 0, stdout=b"nats-server v2")


@pytest.mark.unit
def test_internal_cli_no_args_prints_help_without_install(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Прямой вход установщика без аргументов не выполняет установку."""
    calls: list[InstallSettings] = []
    monkeypatch.setattr(
        "install_app.cli.run_install",
        lambda settings: calls.append(settings),
    )
    assert main([]) == 0
    assert "usage" in capsys.readouterr().out
    assert calls == []


@pytest.mark.unit
def test_settings_section_validates(tmp_path: Path) -> None:
    paths = AppPaths(data_root=tmp_path, user_id="tester")
    settings = load_settings("install", InstallSettings, paths=paths)
    assert settings.version == "1.0"
    assert settings.download_timeout_seconds > 0


@pytest.mark.integration
def test_run_install_uses_local_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest_path = _local_manifest(tmp_path)
    synced: list[Path] = []
    monkeypatch.setattr(
        "install_app.cli.sync_dependencies",
        lambda settings, project_root=None: synced.append(project_root),
    )
    runner: VersionRunner = _ok_version

    target = run_install(
        _SETTINGS,
        manifest_path=manifest_path,
        project_root=tmp_path / "project",
        bin_dir=tmp_path / "bin",
        platform="linux-x86_64",
        version_runner=runner,
    )

    assert target.name == "nats-server"
    assert target.read_bytes() == b"binary"
    assert synced == [tmp_path / "project"]


@pytest.mark.faults
def test_install_reports_typed_sync_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Сбой подготовки окружения попадает в JSON-лог с кодом и correlation_id."""

    def _fail(settings: InstallSettings, project_root: Path | None = None) -> None:
        raise SyncError("Не удалось подготовить окружение приложения")

    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr("install_app.cli.run_install", _fail)
    assert main(["--install"]) == 1

    log_path = tmp_path / "logs" / "install" / "seisflow-install.log"
    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    error = next(record for record in records if record["error_code"])
    assert error["error_code"] == "INSTALL_SYNC_FAILED"
    assert error["correlation_id"]


@pytest.mark.faults
def test_sync_failure_console_hides_env_manager(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Консольный вывод при сбое подготовки окружения не содержит менеджера."""

    def _fail(settings: InstallSettings, project_root: Path | None = None) -> None:
        raise SyncError(
            "Не удалось синхронизировать окружение приложения",
            reason="превышено время ожидания 60 с",
        )

    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr("install_app.cli.run_install", _fail)
    assert main(["--install"]) == 1

    captured = capsys.readouterr()
    assert "INSTALL_SYNC_FAILED" in captured.err
    assert "uv" not in captured.err


@pytest.mark.faults
def test_install_reports_typed_settings_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Битый `logging.json` даёт сообщение с кодом и код 1, а не traceback."""
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(tmp_path))
    paths = resolve_paths()
    settings_dir = paths.user_settings_dir
    settings_dir.mkdir(parents=True, exist_ok=True)
    (settings_dir / "logging.json").write_text("{ битый json", encoding="utf-8")

    calls: list[InstallSettings] = []
    monkeypatch.setattr(
        "install_app.cli.run_install",
        lambda settings: calls.append(settings),
    )

    assert main(["--install"]) == 1

    # JSON-лог ещё не настроен: сообщение с кодом уходит в stderr без стека.
    captured = capsys.readouterr()
    assert "SETTINGS_INVALID" in captured.err
    assert "Traceback" not in captured.err
    assert calls == []
