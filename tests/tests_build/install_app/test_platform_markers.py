"""Матрица платформенных маркеров зависимостей."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPO = Path(__file__).resolve().parents[3]

_TARGETS = {
    "linux-x86_64": {
        "sys_platform": "linux",
        "platform_machine": "x86_64",
    },
    "linux-aarch64": {
        "sys_platform": "linux",
        "platform_machine": "aarch64",
    },
    "windows-x86_64": {
        "sys_platform": "win32",
        "platform_machine": "AMD64",
    },
    "macos-arm64": {
        "sys_platform": "darwin",
        "platform_machine": "arm64",
    },
    "macos-x86_64": {
        "sys_platform": "darwin",
        "platform_machine": "x86_64",
    },
    "windows-arm64": {
        "sys_platform": "win32",
        "platform_machine": "ARM64",
    },
}


def _project() -> dict[str, Any]:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))


def _requirements(group: str, name: str) -> list[Requirement]:
    """Все записи зависимости `name` в группе, включая различие по extras."""
    name_requirement = Requirement(name)
    target = canonicalize_name(name_requirement.name)
    entries = (
        _project()["project"]["dependencies"]
        if group == "dependencies"
        else _project()["dependency-groups"][group]
    )
    result: list[Requirement] = []
    for entry in entries:
        requirement = Requirement(entry)
        if (
            canonicalize_name(requirement.name) == target
            and requirement.extras == name_requirement.extras
        ):
            result.append(requirement)
    assert result, f"зависимость {name} не найдена в группе {group}"
    return result


def _requirement(group: str, name: str) -> Requirement:
    entries = _requirements(group, name)
    assert len(entries) == 1, f"ожидалась одна запись {name} в группе {group}"
    return entries[0]


def _applies(requirement: Requirement, target: str) -> bool:
    assert requirement.marker is not None, f"у {requirement} нет маркера платформы"
    return requirement.marker.evaluate(_TARGETS[target])


@pytest.mark.unit
@pytest.mark.parametrize("target", list(_TARGETS))
def test_torch_marker_matches_platform_matrix(target: str) -> None:
    requirement = _requirement("dependencies", "torch")
    expected = target != "macos-x86_64" and target != "windows-arm64"
    assert _applies(requirement, target) is expected


@pytest.mark.unit
def test_pylops_gpu_marker_matches_platform_matrix() -> None:
    requirement = _requirement("dependencies", "pylops[gpu-cu13]")
    for target in _TARGETS:
        expected = target in {
            "linux-x86_64",
            "linux-aarch64",
            "windows-x86_64",
        }
        assert _applies(requirement, target) is expected


@pytest.mark.unit
def test_macos_x86_64_keeps_cpu_pylops() -> None:
    requirement = _requirement("dependencies", "pylops")
    assert _applies(requirement, "macos-x86_64") is True


@pytest.mark.unit
def test_worker_group_matches_main_dependencies() -> None:
    for name in ("torch", "pylops"):
        main_markers = sorted(
            str(item.marker) for item in _requirements("dependencies", name)
        )
        worker_markers = sorted(
            str(item.marker) for item in _requirements("worker", name)
        )
        assert worker_markers == main_markers
