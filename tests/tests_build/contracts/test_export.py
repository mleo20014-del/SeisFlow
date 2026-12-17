"""Контрактные и модульные тесты реестра и экспортёра JSON Schema (Issue 1.1.1.1)."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from core.contracts.branch import Branch
from core.contracts.export import (
    DEFAULT_CONTRACTS_DIR,
    DEFAULT_PROC_DIR,
    check_proc_schemas,
    check_schemas,
    export_schemas,
    main,
    render_schema,
)
from core.contracts.registry import ContractRegistry, default_registry


@pytest.mark.contract
def test_repo_exported_schemas_match_models() -> None:
    """Файлы в /config/contracts и /config/proc соответствуют моделям (--check == 0)."""
    assert check_schemas(DEFAULT_CONTRACTS_DIR) == []
    assert check_proc_schemas(DEFAULT_PROC_DIR) == []
    assert main(["--check"]) == 0


@pytest.mark.contract
def test_proc_dir_check_rejects_missing_and_unexpected_schema(tmp_path: Path) -> None:
    """check_proc_schemas отклоняет отсутствующий каталог и лишнюю схему процедуры."""
    missing = tmp_path / "no_proc"
    assert check_proc_schemas(missing) != []

    missing.mkdir()
    assert check_proc_schemas(missing) == []
    (missing / "Unexpected.schema.json").write_text("{}\n", encoding="utf-8")
    assert check_proc_schemas(missing) != []


@pytest.mark.contract
def test_export_check_detects_drift_missing_and_extra_files(tmp_path: Path) -> None:
    """--check падает при порче, удалении или появлении лишнего файла схемы."""
    export_schemas(tmp_path)
    assert main(["--check", "--output-dir", str(tmp_path)]) == 0

    # 1. Порча существующей схемы.
    target = tmp_path / "Envelope.schema.json"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "\n// corrupted\n", encoding="utf-8")
    assert main(["--check", "--output-dir", str(tmp_path)]) == 1
    # --check не должен перезаписывать файл на диске.
    assert target.read_text(encoding="utf-8") != original

    # 2. Удаление файла схемы.
    target.unlink()
    errors_missing = check_schemas(tmp_path)
    assert any("Envelope.schema.json" in err for err in errors_missing)

    # 3. Лишний файл схемы.
    export_schemas(tmp_path)
    extra = tmp_path / "StaleModel.schema.json"
    extra.write_text("{}\n", encoding="utf-8")
    errors_extra = check_schemas(tmp_path)
    assert any("StaleModel.schema.json" in err for err in errors_extra)

    # Повторный export очищает лишний файл и возвращает --check в 0.
    export_schemas(tmp_path)
    assert not extra.exists()
    assert check_schemas(tmp_path) == []


@pytest.mark.contract
def test_export_is_deterministic_utf8_lf(tmp_path: Path) -> None:
    """Повторный экспорт даёт побайтно идентичные файлы с LF-переводами строк."""
    first = export_schemas(tmp_path)
    first_bytes = {p.name: p.read_bytes() for p in first}
    second = export_schemas(tmp_path)
    second_bytes = {p.name: p.read_bytes() for p in second}

    assert first_bytes == second_bytes
    for raw in first_bytes.values():
        assert b"\r\n" not in raw
        assert raw.endswith(b"\n")
        parsed = json.loads(raw.decode("utf-8"))
        assert isinstance(parsed, dict)


@pytest.mark.unit
def test_contract_registry_uniqueness_and_lookup() -> None:
    """ContractRegistry отклоняет дубликаты и возвращает записи в порядке имён."""
    reg = ContractRegistry()
    reg.register(Branch)
    with pytest.raises(ValueError):
        reg.register(Branch)

    entry = reg.get("Branch")
    assert entry.model is Branch
    with pytest.raises(FrozenInstanceError):
        entry.name = "Other"  # type: ignore[misc]
    with pytest.raises(KeyError):
        reg.get("UnknownModel")

    full = default_registry()
    names = full.names()
    assert names == tuple(sorted(names))
    for required in (
        "Envelope",
        "ErrorPayload",
        "Branch",
        "WorkGraph",
        "GroupSpec",
        "GraphPatch",
        "Layout",
        "ExecutionSpec",
        "ExecutionSpecDispatchRef",
        "DatasetRef",
        "NodeResult",
        "NodeMetricBatch",
        "NodeTypeDescriptor",
        "ViewerMandate",
    ):
        assert required in names
    assert json.loads(render_schema(Branch))["title"] == "Branch"
