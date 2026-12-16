"""Проверки удаления контракта системы и дубликатов ридеров (Issue 0.1.2.1)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def _git_ls_files(relative_path: str) -> str:
    result = subprocess.run(
        ["git", "ls-files", "--", relative_path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.unit
def test_system_contract_removed_from_git_and_disk() -> None:
    """config/sys/system.json и его ридеры удалены из git и с диска."""
    assert not (REPO / "config" / "sys" / "system.json").exists()
    assert _git_ls_files("config/sys/system.json") == ""
    assert not (REPO / "system" / "contract.py").exists()
    assert _git_ls_files("system/contract.py") == ""
    assert not (REPO / "system" / "platform.py").exists()
    assert _git_ls_files("system/platform.py") == ""


@pytest.mark.unit
def test_hidpi_profile_has_no_qt_env() -> None:
    """Профиль HiDPI не задаёт QT_QPA_PLATFORM (ARCHITECT.md §12)."""
    data = json.loads(
        (REPO / "settings" / "ui" / "hidpi.json").read_text(encoding="utf-8")
    )
    for profile in data["profiles"].values():
        assert "qt_env" not in profile
