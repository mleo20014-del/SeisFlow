"""Проверки манифеста бинарников и выбора платформы."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from install_app.errors import ManifestError, UnsupportedPlatformError
from install_app.manifest import (
    MANIFEST_PATH,
    SUPPORTED_PLATFORMS,
    BinariesManifest,
    current_platform,
    load_manifest,
    normalize_platform,
    select_asset,
)

_REPO_MANIFEST = load_manifest()


@pytest.mark.contract
def test_real_manifest_has_five_platform_assets() -> None:
    binary = next(
        item for item in _REPO_MANIFEST.binaries if item.name == "nats-server"
    )
    platforms = {asset.platform for asset in binary.assets}
    assert platforms == SUPPORTED_PLATFORMS
    assert binary.version == "2.15.1"


@pytest.mark.contract
def test_manifest_round_trip() -> None:
    data = _REPO_MANIFEST.model_dump(mode="json")
    assert BinariesManifest.model_validate(json.loads(json.dumps(data))) == (
        _REPO_MANIFEST
    )


@pytest.mark.unit
def test_normalize_platform_supported_matrix() -> None:
    assert normalize_platform("Linux", "x86_64") == "linux-x86_64"
    assert normalize_platform("Linux", "aarch64") == "linux-aarch64"
    assert normalize_platform("Windows", "AMD64") == "windows-x86_64"
    assert normalize_platform("Darwin", "arm64") == "macos-arm64"
    assert normalize_platform("Darwin", "x86_64") == "macos-x86_64"


@pytest.mark.unit
def test_normalize_platform_rejects_unsupported() -> None:
    with pytest.raises(UnsupportedPlatformError) as exc_info:
        normalize_platform("Windows", "ARM64")
    assert exc_info.value.error_code == "INSTALL_PLATFORM_UNSUPPORTED"


@pytest.mark.unit
def test_current_platform_is_supported() -> None:
    assert current_platform() in SUPPORTED_PLATFORMS


@pytest.mark.unit
def test_select_asset_returns_platform_file() -> None:
    asset = select_asset(_REPO_MANIFEST, "nats-server", "linux-aarch64")
    assert asset.member.endswith("nats-server")
    assert asset.sha256


@pytest.mark.unit
def test_select_asset_rejects_missing_binary() -> None:
    with pytest.raises(ManifestError) as exc_info:
        select_asset(_REPO_MANIFEST, "unknown-binary", "linux-x86_64")
    assert exc_info.value.error_code == "INSTALL_MANIFEST_INVALID"


@pytest.mark.contract
def test_manifest_rejects_unknown_field(tmp_path: Path) -> None:
    path = tmp_path / "binaries.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "binaries": [
                    {
                        "name": "nats-server",
                        "version": "2.15.1",
                        "assets": [],
                        "unexpected": 1,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError) as exc_info:
        load_manifest(path)
    assert exc_info.value.error_code == "INSTALL_MANIFEST_INVALID"


@pytest.mark.contract
def test_manifest_rejects_bad_sha256(tmp_path: Path) -> None:
    path = tmp_path / "binaries.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "binaries": [
                    {
                        "name": "nats-server",
                        "version": "2.15.1",
                        "assets": [
                            {
                                "platform": "linux-x86_64",
                                "archive": "tar.gz",
                                "url": "https://example.com/nats.tar.gz",
                                "sha256": "not-a-sha",
                                "member": "dir/nats-server",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError):
        load_manifest(path)


@pytest.mark.contract
def test_manifest_rejects_duplicate_platform(tmp_path: Path) -> None:
    asset = {
        "platform": "linux-x86_64",
        "archive": "tar.gz",
        "url": "https://example.com/nats.tar.gz",
        "sha256": "a" * 64,
        "member": "dir/nats-server",
    }
    with pytest.raises(ValidationError):
        BinariesManifest.model_validate(
            {
                "schema_version": "1.0",
                "binaries": [
                    {
                        "name": "nats-server",
                        "version": "2.15.1",
                        "assets": [asset, asset],
                    }
                ],
            }
        )


@pytest.mark.contract
def test_manifest_rejects_missing_required_platform(tmp_path: Path) -> None:
    """NATS обязан иметь ассеты для всех пяти поддерживаемых таргетов."""
    path = tmp_path / "binaries.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "binaries": [
                    {
                        "name": "nats-server",
                        "version": "2.15.1",
                        "assets": [
                            {
                                "platform": "linux-x86_64",
                                "archive": "tar.gz",
                                "url": "https://example.com/nats.tar.gz",
                                "sha256": "a" * 64,
                                "member": "dir/nats-server",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError) as exc_info:
        load_manifest(path)
    assert exc_info.value.error_code == "INSTALL_MANIFEST_INVALID"


@pytest.mark.contract
def test_manifest_path_exists() -> None:
    assert MANIFEST_PATH.is_file()
