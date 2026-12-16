"""Проверки обязательных маркеров тестов SeisFlow."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from tests._pytest_markers import ALLOWED_MARKERS, missing_marker_ids

REPO = Path(__file__).resolve().parents[2]


class _FakeMarker:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeItem:
    def __init__(self, nodeid: str, markers: list[str]) -> None:
        self.nodeid = nodeid
        self._markers = markers

    def iter_markers(self):
        return iter(_FakeMarker(name) for name in self._markers)


@pytest.mark.unit
def test_markers_closed_set_matches_pytest_ini() -> None:
    """Закрытый набор маркеров синхронизирован с pytest.ini."""
    assert ALLOWED_MARKERS == {
        "unit",
        "contract",
        "integration",
        "faults",
        "ui",
        "perf",
        "gpu",
    }


@pytest.mark.unit
def test_missing_marker_ids_detects_unmarked_test() -> None:
    """Немаркированный тест попадает в список нарушителей."""
    assert missing_marker_ids([_FakeItem("a::test_x", ["unit"])]) == []
    assert missing_marker_ids([_FakeItem("a::test_x", [])]) == ["a::test_x"]
    # `parametrize`/`skip` — служебные маркеры, а не маркер закрытого набора.
    assert missing_marker_ids([_FakeItem("a::test_x", ["parametrize"])]) == [
        "a::test_x"
    ]


@pytest.mark.unit
def test_collection_rejects_markerless_test(tmp_path: Path) -> None:
    """pytest с hook сбора отклоняет немаркированный тест ненулевым кодом."""
    (tmp_path / "conftest.py").write_text(
        dedent(
            f"""
            import sys
            import pytest
            sys.path.insert(0, {str(REPO)!r})
            from tests._pytest_markers import missing_marker_ids

            def pytest_collection_modifyitems(config, items):
                missing = missing_marker_ids(items)
                if missing:
                    raise pytest.UsageError("MISSING_MARKER: " + ", ".join(missing))
            """
        ),
        encoding="utf-8",
    )
    (tmp_path / "test_unmarked.py").write_text(
        "def test_x():\n    assert True\n", encoding="utf-8"
    )

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONUTF8": "1"},
        check=False,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "MISSING_MARKER" in result.stdout + result.stderr, (
        result.stdout + result.stderr
    )
