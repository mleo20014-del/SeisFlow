"""Контрактные проверки раскладки зависимостей и настроек инструментов.

Тесты читают `pyproject.toml`, `pytest.ini`, `mypy.ini` и `ruff.toml` без
импорта зависимостей и проверяют, что состав окружения, extras, группа
`worker`, маркеры pytest, CUDA-индекс и режимы mypy соответствуют планам
Features 0.1.1 и 0.1.3. Тест обязан падать при нарушении любого пункта.
"""

from __future__ import annotations

import configparser
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
PYPROJECT = REPO / "pyproject.toml"
PYTEST_INI = REPO / "pytest.ini"
MYPY_INI = REPO / "mypy.ini"


def _dep_name(dep: str) -> str:
    """Имя пакета без маркеров версии, extras и платформы."""
    return re.split(r"[<>=!~;\[\s]", dep)[0]


@pytest.fixture(scope="module")
def project() -> dict[str, Any]:
    """Словарь pyproject.toml."""
    with PYPROJECT.open("rb") as handle:
        return tomllib.load(handle)


@pytest.mark.unit
def test_default_dependencies_are_local_mode(project: dict[str, Any]) -> None:
    """Default-зависимости — локальный режим: без WebEngine, с требуемым набором."""
    deps = project["project"]["dependencies"]
    names = {_dep_name(dep).lower() for dep in deps}
    assert "pyside6-essentials" in names
    assert "pyside6-webengine" not in names
    for required in (
        "pylops",
        "pyqtgraph",
        "vtk",
        "matplotlib",
        "platformdirs",
        "numba",
        "alembic",
    ):
        assert required in names, f"в default-зависимостях нет {required}"


@pytest.mark.unit
def test_extras_replace_full(project: dict[str, Any]) -> None:
    """Extras: cloud и corp, без устаревшего full и без ai (до Epic 3.2)."""
    extras = project["project"]["optional-dependencies"]
    assert "full" not in extras
    assert set(extras) == {"cloud", "corp"}


@pytest.mark.unit
def test_worker_group_has_no_gui_or_tracking(project: dict[str, Any]) -> None:
    """Группа worker — без Qt, UI и MLflow."""
    deps = project["dependency-groups"]["worker"]
    for banned in (
        "pyside6",
        "pyqtgraph",
        "vtk",
        "matplotlib",
        "mlflow",
        "PySide6-QtAds",
    ):
        assert not any(dep.lower().startswith(banned.lower()) for dep in deps), (
            f"в группе worker есть {banned}"
        )


@pytest.mark.unit
def test_pytest_markers_are_closed_set() -> None:
    """Маркеры pytest равны закрытому набору."""
    parser = configparser.ConfigParser()
    assert parser.read(PYTEST_INI, encoding="utf-8")
    markers = parser["pytest"]["markers"]
    names = {
        line.split(":")[0].strip() for line in markers.splitlines() if line.strip()
    }
    assert names == {"unit", "contract", "integration", "faults", "ui", "perf", "gpu"}


@pytest.mark.unit
def test_torch_pinned_to_cuda_index_on_linux_and_windows(
    project: dict[str, Any],
) -> None:
    """torch привязан к индексу pytorch-cu130 только для Linux/Windows."""
    sources = project["tool"]["uv"]["sources"]["torch"]
    assert sources, "нет [tool.uv.sources] для torch"
    entry = sources[0]
    assert entry["index"] == "pytorch-cu130"
    assert "sys_platform == 'linux' or sys_platform == 'win32'" in entry["marker"]
    indexes = project["tool"]["uv"]["index"]
    idx = next(item for item in indexes if item["name"] == "pytorch-cu130")
    assert idx["explicit"] is True


STRICT_TRUE_FLAGS = {
    "disallow_any_generics",
    "disallow_subclassing_any",
    "disallow_untyped_calls",
    "disallow_untyped_defs",
    "disallow_incomplete_defs",
    "check_untyped_defs",
    "disallow_untyped_decorators",
    "warn_return_any",
    "strict_equality",
    "strict_concatenate",
    "warn_unused_ignores",
}
STRICT_FALSE_FLAGS = {"implicit_optional": False, "implicit_reexport": False}
STRICT_ZONES = {
    "core.contracts",
    "core.contracts.*",
    "proc.*.descriptor",
    "system.facts",
}


@pytest.mark.unit
def test_mypy_strict_for_contract_zones() -> None:
    """Зоны контрактов core.contracts и proc.*.descriptor проверяются строго.

    mypy 2.4.1 некорректно применяет мета-флаг `strict` в overrides глобально,
    поэтому строгость задана полным явным набором флагов `disallow_*`/`warn_*`.
    """
    parser = configparser.ConfigParser()
    assert parser.read(MYPY_INI, encoding="utf-8")
    strict_blocks = [
        section
        for section in parser.sections()
        if section.removeprefix("mypy-") in STRICT_ZONES
    ]
    assert {section.removeprefix("mypy-") for section in strict_blocks} == STRICT_ZONES
    for section in strict_blocks:
        block = parser[section]
        missing = STRICT_TRUE_FLAGS - {
            key for key in STRICT_TRUE_FLAGS if block.getboolean(key)
        }
        assert not missing, f"{section}: не хватает strict-флагов {missing}"
        for flag, expected in STRICT_FALSE_FLAGS.items():
            assert block.getboolean(flag) is expected, (
                f"{section}: {flag} != {expected}"
            )
    # warn_redundant_casts mypy 2.4.1 разрешает задавать только глобально
    assert parser["mypy"].getboolean("warn_redundant_casts") is True
