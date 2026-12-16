"""Проверки границ импортов ARCHITECT.md §3.

Правила, выраженные в ruff (TID251/TID253/C901), проверяются запуском ruff на
временных пробах внутри защищённых каталогов. Правила, которые TID251 не выражает
(строгие зоны «только stdlib/pydantic/platformdirs», запрет записи Icechunk
в viewer), проверяются AST-анализом. Каждая проверка умеет падать.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from textwrap import dedent

import pytest

REPO = Path(__file__).resolve().parents[2]

# --- ruff-пробы ---------------------------------------------------------------


def _run_ruff(path: Path) -> subprocess.CompletedProcess[str]:
    """Запускает ruff check на файле; ненулевой код возврата означает нарушение."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--output-format",
            "concise",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO,
        check=False,
    )


@contextmanager
def _probe(directory: Path, name: str, text: str) -> Iterator[Path]:
    """Создаёт временную пробу в каталоге и убирает её после проверки."""
    directory.mkdir(parents=True, exist_ok=True)
    probe_path = directory / name
    probe_path.write_text(dedent(text), encoding="utf-8")
    try:
        yield probe_path
    finally:
        probe_path.unlink(missing_ok=True)


@pytest.mark.unit
def test_banned_import_in_core_fails_tid251() -> None:
    """Запрещённый импорт внутри core/ падает с TID251 (конфиг core/ruff.toml)."""
    with _probe(
        REPO / "core",
        "_probe_tid251.py",
        '''
        """Проба: Qt в вычислительном ядре."""

        import PySide6

        _ = PySide6
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode != 0
    assert "TID251" in result.stdout


@pytest.mark.unit
def test_clean_import_in_core_passes() -> None:
    """Позитивный контроль: чистая проба в core/ проходит без замечаний."""
    with _probe(
        REPO / "core",
        "_probe_clean.py",
        '''
        """Проба без нарушений."""

        import json

        _ = json.loads
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode == 0, result.stdout


@pytest.mark.unit
def test_banned_import_in_ui_fails_tid251() -> None:
    """UI не импортирует доменное ядро (конфиг ui/ruff.toml)."""
    with _probe(
        REPO / "ui",
        "_probe_tid251.py",
        '''
        """Проба: UI лезет в ядро."""

        from core.kernel import actor

        _ = actor
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode != 0
    assert "TID251" in result.stdout


@pytest.mark.unit
def test_banned_storage_import_in_ui_fails_tid251() -> None:
    """UI не пишет в хранилища: icechunk/zarr/multidimio/storage запрещены."""
    with _probe(
        REPO / "ui",
        "_probe_storage.py",
        '''
        """Проба: UI обращается к хранилищу напрямую."""

        import icechunk

        _ = icechunk
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode != 0
    assert "TID251" in result.stdout


@pytest.mark.unit
def test_complex_function_fails_c901() -> None:
    """Функция выше порога сложности падает с C901."""
    lines = ['"""Проба: сложная функция."""', "", "def too_complex(x: int) -> int:"]
    for i in range(13):
        lines.append(f"    if x == {i}:")
        lines.append(f"        x += {i}")
    lines.append("    return x")
    with _probe(REPO, "_probe_c901.py", "\n".join(lines) + "\n") as probe:
        result = _run_ruff(probe)
    assert result.returncode != 0
    assert "C901" in result.stdout


@pytest.mark.unit
def test_torch_module_level_in_proc_fails_tid253() -> None:
    """torch на уровне модуля в proc/ падает с TID253."""
    with _probe(
        REPO / "proc",
        "_probe_tid253.py",
        '''
        """Проба: torch на уровне модуля."""

        import torch

        _ = torch
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode != 0
    assert "TID253" in result.stdout


@pytest.mark.unit
def test_torch_inside_function_in_proc_passes() -> None:
    """torch внутри блок-функции в proc/ разрешён (CUDA-контекст — на воркере)."""
    with _probe(
        REPO / "proc",
        "_probe_tid253_ok.py",
        '''
        """Проба: torch внутри функции."""


        def block() -> None:
            import torch

            _ = torch
        ''',
    ) as probe:
        result = _run_ruff(probe)
    assert result.returncode == 0, result.stdout


# --- строгие зоны (TID251 не выражает «всё, кроме» — проверяем AST) ------------

ALLOWED_STRICT_TOP = {"pydantic", "platformdirs"}


def _absolute_imports(source: str) -> list[str]:
    """Абсолютные импорты (level == 0) из исходника."""
    modules: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.append(node.module)
    return modules


def _is_strict_violation(module: str, own_prefix: str) -> bool:
    """True, если модуль вне white-list строгой зоны (stdlib/pydantic/platformdirs)."""
    top = module.split(".")[0]
    if top in ALLOWED_STRICT_TOP or top in sys.stdlib_module_names:
        return False
    return not (module == own_prefix or module.startswith(own_prefix + "."))


def _strict_zone_violations(zone: Path, own_prefix: str) -> list[str]:
    """Собирает нарушения строгой зоны по всем .py файлам зоны."""
    violations: list[str] = []
    for path in sorted(zone.rglob("*.py")):
        relative = path.relative_to(REPO).as_posix()
        source = path.read_text(encoding="utf-8")
        for module in _absolute_imports(source):
            if _is_strict_violation(module, own_prefix):
                violations.append(f"{relative}: {module}")
    return violations


@pytest.mark.unit
def test_strict_zone_checker_catches_violation() -> None:
    """Негативный контроль: чекер строгой зоны ловит нарушения."""
    assert _is_strict_violation("requests", "system")
    assert _is_strict_violation("core.kernel", "core.contracts")
    assert not _is_strict_violation("pydantic", "system")
    assert not _is_strict_violation("json", "system")
    assert not _is_strict_violation("platformdirs", "system")
    assert not _is_strict_violation("system.platform", "system")
    assert not _is_strict_violation("core.contracts.models", "core.contracts")


@pytest.mark.unit
def test_core_contracts_is_strict_zone() -> None:
    """core/contracts импортирует только stdlib, pydantic и platformdirs."""
    assert _strict_zone_violations(REPO / "core" / "contracts", "core.contracts") == []


@pytest.mark.unit
def test_system_is_strict_zone() -> None:
    """system импортирует только stdlib, pydantic и platformdirs."""
    assert _strict_zone_violations(REPO / "system", "system") == []


@pytest.mark.unit
def test_proc_descriptors_are_strict_zone() -> None:
    """proc/*/descriptor.py — только stdlib, pydantic и platformdirs."""
    violations: list[str] = []
    for descriptor in sorted((REPO / "proc").glob("*/descriptor.py")):
        own_prefix = f"proc.{descriptor.parent.name}"
        relative = descriptor.relative_to(REPO).as_posix()
        source = descriptor.read_text(encoding="utf-8")
        violations.extend(
            f"{relative}: {module}"
            for module in _absolute_imports(source)
            if _is_strict_violation(module, own_prefix)
        )
    assert violations == []


# --- запрет записи Icechunk в VIEWER (TID251 не различает чтение и запись) -----


ICECHUNK_WRITE_CALLS = {
    "commit",
    "to_icechunk",
    "store_dask",
    "to_zarr",
    "reset_branch",
}


def _icechunk_write_calls(source: str) -> list[str]:
    """Вызовы записи Icechunk в исходнике."""
    calls: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            name = func.attr
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        if name in ICECHUNK_WRITE_CALLS:
            calls.append(name)
    return calls


@pytest.mark.unit
def test_icechunk_checker_catches_violation() -> None:
    """Негативный контроль: чекер ловит запись в Icechunk."""
    assert _icechunk_write_calls("session.commit()") == ["commit"]
    assert _icechunk_write_calls("to_icechunk(ds)") == ["to_icechunk"]
    assert _icechunk_write_calls("to_zarr(ds)") == ["to_zarr"]
    assert _icechunk_write_calls("branch.reset_branch(...)") == ["reset_branch"]
    assert _icechunk_write_calls("readonly.read()") == []


@pytest.mark.unit
def test_viewer_has_no_icechunk_writes() -> None:
    """VIEWER не пишет в Icechunk: только чтение по мандату (ARCHITECT.md §3)."""
    calls: list[str] = []
    for path in sorted((REPO / "viewer").rglob("*.py")):
        relative = path.relative_to(REPO).as_posix()
        source = path.read_text(encoding="utf-8")
        calls.extend(f"{relative}: {name}" for name in _icechunk_write_calls(source))
    assert calls == []


# --- форма репозитория ---------------------------------------------------------


RUNTIME_DIR_NAMES = [
    "ai",
    "config",
    "core",
    "install_app",
    "lang",
    "logs",
    "manager",
    "monitoring",
    "proc",
    "proj",
    "settings",
    "storage",
    "system",
    "tests",
    "ui",
    "viewer",
    "work",
]


@pytest.mark.unit
def test_no_init_py_in_runtime_dirs() -> None:
    """В runtime-каталогах нет __init__.py (форк NodeGraphQt — исключение)."""
    leftovers = [
        path
        for name in RUNTIME_DIR_NAMES
        if (REPO / name).is_dir()
        for path in (REPO / name).rglob("__init__.py")
        if "NodeGraphQt" not in path.parts
    ]
    assert leftovers == []


@pytest.mark.unit
def test_license_files_exist() -> None:
    """LICENSE (GPLv3), LICENSE форка и уведомления о сторонних компонентах."""
    gpl = (REPO / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in gpl
    assert "Version 3" in gpl
    mit = (REPO / "ui" / "NodeGraphQt" / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in mit
    assert "Johnny Chan" in mit
    notices = (REPO / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "NodeGraphQt" in notices
