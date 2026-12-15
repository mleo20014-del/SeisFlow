"""Структурные проверки workflows GitHub Actions."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
CI = REPO / ".github" / "workflows" / "ci.yml"
INSTALL = REPO / ".github" / "workflows" / "install.yml"

TARGETS = {
    "ubuntu-latest",
    "ubuntu-24.04-arm",
    "windows-latest",
    "macos-latest",
    "macos-15-intel",
}

pytestmark = pytest.mark.unit


def _load(path: Path) -> dict[Any, Any]:
    """Читает YAML workflow."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _triggers(document: dict[Any, Any]) -> dict[str, Any]:
    """Триггеры `on`; PyYAML в YAML 1.1 читает ключ как True."""
    triggers = document.get("on", document.get(True))
    assert isinstance(triggers, dict)
    return cast(dict[str, Any], triggers)


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Шаги одного job."""
    return job.get("steps", [])


def _all_steps(document: dict[Any, Any]) -> list[dict[str, Any]]:
    """Шаги всех job workflow."""
    return [step for job in document["jobs"].values() for step in _steps(job)]


def test_ci_triggers_match_plan() -> None:
    """Триггеры ci.yml соответствуют плану Feature 0.1.3."""
    triggers = _triggers(_load(CI))
    assert triggers["push"]["branches"] == ["dev"]
    assert triggers["pull_request"]["branches"] == ["main"]
    assert "schedule" not in triggers
    assert "workflow_dispatch" in triggers


def test_ci_quick_job_runner_and_condition() -> None:
    """Быстрый job: push → self-hosted, ручной запуск без матрицы → ubuntu-latest."""
    document = _load(CI)
    quick = document["jobs"]["checks"]
    assert quick["runs-on"] == (
        "${{ github.event_name == 'push' && 'self-hosted' || 'ubuntu-latest' }}"
    )
    assert quick["if"] == (
        "github.event_name == 'push' || "
        "(github.event_name == 'workflow_dispatch' && "
        "!(inputs.full-matrix == true || inputs.full-matrix == 'true'))"
    )


def test_ci_full_matrix_has_five_targets() -> None:
    """Полная матрица запускается на PR и по ручному запросу."""
    document = _load(CI)
    matrix_job = document["jobs"]["checks-matrix"]
    expected = (
        "github.event_name == 'pull_request' || "
        "(github.event_name == 'workflow_dispatch' && "
        "(inputs.full-matrix == true || inputs.full-matrix == 'true'))"
    )
    assert matrix_job["if"] == expected
    assert set(matrix_job["strategy"]["matrix"]["os"]) == TARGETS


def test_ci_qt_libs_skipped_on_self_hosted_push() -> None:
    """На push (self-hosted) системные библиотеки Qt не доустанавливаются."""
    document = _load(CI)
    quick = document["jobs"]["checks"]
    qt_step = next(
        step for step in quick["steps"] if step.get("name") == "Системные библиотеки Qt"
    )
    assert "github.event_name != 'push'" in qt_step["if"]


def test_ci_manual_dispatch_can_run_matrix() -> None:
    """Ручной запуск ci.yml позволяет прогнать матрицу на текущем SHA."""
    document = _load(CI)
    dispatch = _triggers(document)["workflow_dispatch"]
    assert dispatch["inputs"]["full-matrix"]["type"] == "boolean"
    assert dispatch["inputs"]["full-matrix"]["default"] is False


def test_workflows_limit_job_time() -> None:
    """Каждый job обоих workflows ограничен по времени."""
    for path in (CI, INSTALL):
        document = _load(path)
        for job_name, job in document["jobs"].items():
            assert "timeout-minutes" in job, f"{path.name}:{job_name}"


def test_workflows_pin_setup_uv_to_exact_version() -> None:
    """`setup-uv` закреплён точной версией: плавающего тега `vN` у action нет.

    Первый реальный run ci на GitHub упал на шаге `Set up job` именно из-за
    несуществующего ref `v10`; проверка отсекает этот класс ошибок без сети.
    """
    exact = re.compile(r"v\d+\.\d+\.\d+")
    for path in (CI, INSTALL):
        versions = [
            line.strip().split("@", 1)[1]
            for line in path.read_text(encoding="utf-8").splitlines()
            if "astral-sh/setup-uv@" in line
        ]
        assert versions, f"{path.name}: нет шага setup-uv"
        for version in versions:
            assert exact.fullmatch(version), f"{path.name}: setup-uv@{version}"


def test_workflows_install_qt_system_libs_on_linux() -> None:
    """Linux-раннеры доустанавливают системные библиотеки Qt (libEGL и др.).

    Чистый образ Ubuntu не содержит `libEGL.so.1`, и импорт PySide6 падает
    уже на сборе тестов; шаг установки обязателен для каждого workflow,
    который импортирует Qt.
    """
    for path in (CI, INSTALL):
        text = path.read_text(encoding="utf-8")
        assert "libegl1" in text, f"{path.name}: нет установки libegl1"
        assert "runner.os == 'Linux'" in text, f"{path.name}: apt-шаг без условия Linux"


def test_ci_runs_required_checks() -> None:
    """Оба job выполняют обязательный набор проверок."""
    document = _load(CI)
    for job_name in ("checks", "checks-matrix"):
        runs = "\n".join(
            str(step.get("run", "")) for step in _steps(document["jobs"][job_name])
        )
        for command in (
            "uv sync --locked",
            "uv run ruff format --check",
            "uv run ruff check",
            "uv run mypy",
            "uv run python lang/update_translations.py --check",
            "uv run pytest --strict-markers",
        ):
            assert command in runs, f"{job_name}: нет {command}"


def test_ci_reports_actual_platform() -> None:
    """Каждый job печатает фактическую ОС и архитектуру."""
    document = _load(CI)
    for job_name in ("checks", "checks-matrix"):
        names = [step.get("name", "") for step in _steps(document["jobs"][job_name])]
        assert "Фактическая платформа" in names, job_name


def test_ci_has_read_permissions_and_offscreen() -> None:
    """ci.yml ограничен в правах и запускает Qt в offscreen."""
    document = _load(CI)
    assert document["permissions"]["contents"] == "read"
    assert document["env"]["QT_QPA_PLATFORM"] == "offscreen"


def test_install_triggers_are_dispatch_and_release() -> None:
    """install.yml не запускается на push и не скачивает ветку."""
    triggers = _triggers(_load(INSTALL))
    assert set(triggers) == {"workflow_dispatch", "release"}
    assert triggers["release"]["types"] == ["published"]


def test_install_matrix_has_five_targets() -> None:
    """Установочный workflow покрывает все поддерживаемые таргеты."""
    document = _load(INSTALL)
    job = document["jobs"]["install-and-smoke"]
    assert set(job["strategy"]["matrix"]["os"]) == TARGETS


def test_install_verifies_github_sha() -> None:
    """Workflow проверяет, что checkout соответствует github.sha."""
    document = _load(INSTALL)
    runs = "\n".join(str(step.get("run", "")) for step in _all_steps(document))
    assert "git rev-parse HEAD" in runs
    assert "${GITHUB_SHA}" in runs


def test_install_runs_locked_installer_and_smoke() -> None:
    """Установка и smoke выполняются только в заблокированном окружении."""
    document = _load(INSTALL)
    runs = "\n".join(str(step.get("run", "")) for step in _all_steps(document))
    assert "uv run --locked seisflow --install" in runs
    assert "uv run --locked python main.py --smoke" in runs
    assert document["env"]["QT_QPA_PLATFORM"] == "offscreen"


def test_install_checks_nats_binary() -> None:
    """Workflow проверяет установленный бинарник NATS."""
    document = _load(INSTALL)
    runs = "\n".join(str(step.get("run", "")) for step in _all_steps(document))
    assert "bin/nats-server" in runs
    assert "--version" in runs


def test_install_uploads_logs_on_failure() -> None:
    """Логи установки и smoke лежат в одном каталоге и выгружаются при падении."""
    document = _load(INSTALL)
    steps = _all_steps(document)
    install = next(step for step in steps if step.get("name") == "Установка")
    expected_root = "${{ runner.temp }}/seisflow-smoke-data"
    assert install["env"]["SEISFLOW_DATA_ROOT"] == expected_root

    upload = next(
        step
        for step in steps
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    )
    assert upload["if"] == "failure()"
    assert str(upload["with"]["path"]) == f"{expected_root}/logs"


def test_workflows_have_no_dishonest_constructs() -> None:
    """В workflows нет подавления падений и ложных успешных проверок."""
    for path in (CI, INSTALL):
        text = path.read_text(encoding="utf-8")
        for banned in (
            "continue-on-error",
            "archive/refs/heads",
            "rm -rf",
            "Remove-Item",
            "Stop-Process",
            "timeout --kill-after",
            "nats_download",
            "install.py",
            "curl ",
            "iwr ",
            "core.contracts.export",
        ):
            assert banned not in text, f"{path.name}: {banned}"
        for line in text.splitlines():
            if "uv sync" in line:
                assert "--locked" in line, f"{path.name}: незаблокированный uv sync"
