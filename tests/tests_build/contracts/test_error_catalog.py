"""Контрактные тесты реестра ErrorCode и полноты каталога RU/EN (Issue 1.1.1.3)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.contracts.envelope import ErrorPayload
from core.contracts.errors import ErrorCode
from core.contracts.export import DEFAULT_CONTRACTS_DIR, check_schemas
from core.contracts.graph import ValidationIssue
from lang.messages import MESSAGES_DIR, extract_placeholders, load_messages

REPO_ROOT = Path(__file__).resolve().parents[3]
SCAN_DIRS = ("system", "install_app", "ui", "core/contracts")


def _extract_declared_error_codes() -> set[str]:
    """Собирает строковые значения атрибута `error_code = "..."` по исходникам."""
    found: set[str] = set()
    for rel in SCAN_DIRS:
        root = REPO_ROOT / rel
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if "NodeGraphQt" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if (
                            isinstance(target, ast.Name)
                            and target.id == "error_code"
                            and isinstance(node.value, ast.Constant)
                            and isinstance(node.value.value, str)
                        ):
                            found.add(node.value.value)
                elif (
                    isinstance(node, ast.AnnAssign)
                    and isinstance(node.target, ast.Name)
                    and node.target.id == "error_code"
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    found.add(node.value.value)
    return found


@pytest.mark.contract
def test_every_error_code_has_ru_and_en_messages() -> None:
    """Каждый код из ErrorCode есть в ru.json и en.json с теми же плейсхолдерами."""
    ru = load_messages("ru", messages_dir=MESSAGES_DIR)
    en = load_messages("en", messages_dir=MESSAGES_DIR)

    for code in ErrorCode:
        assert code.value in ru, f"В ru.json отсутствует {code.value}"
        assert code.value in en, f"В en.json отсутствует {code.value}"
        assert ru[code.value].strip()
        assert en[code.value].strip()
        assert extract_placeholders(ru[code.value]) == extract_placeholders(
            en[code.value]
        )


@pytest.mark.contract
def test_all_source_error_codes_are_registered_in_enum() -> None:
    """Каждый error_code из system/install_app/ui/contracts есть в ErrorCode."""
    declared = _extract_declared_error_codes()
    registered = {code.value for code in ErrorCode}
    assert declared, "AST-сканер обязан найти хотя бы один error_code в репозитории"
    missing = sorted(declared - registered)
    assert missing == [], f"Незарегистрированные error_code: {missing}"


@pytest.mark.contract
def test_error_payload_and_validation_issue_reject_unregistered_code() -> None:
    """ErrorPayload и ValidationIssue принимают только зарегистрированные ErrorCode."""
    payload = ErrorPayload(error_code=ErrorCode.REVISION_CONFLICT)
    assert payload.error_code is ErrorCode.REVISION_CONFLICT

    issue = ValidationIssue(error_code=ErrorCode.GRAPH_CYCLE)
    assert issue.error_code is ErrorCode.GRAPH_CYCLE

    with pytest.raises(ValidationError):
        ErrorPayload.model_validate({"error_code": "UNREGISTERED_ERROR_XYZ"})
    with pytest.raises(ValidationError):
        ValidationIssue.model_validate({"error_code": "UNREGISTERED_ERROR_XYZ"})


@pytest.mark.contract
def test_exported_error_payload_schema_contains_error_code_enum() -> None:
    """Схема ErrorPayload в /config/contracts актуальна и содержит enum ErrorCode."""
    assert check_schemas(DEFAULT_CONTRACTS_DIR) == []
    schema = json.loads(
        (DEFAULT_CONTRACTS_DIR / "ErrorPayload.schema.json").read_text(encoding="utf-8")
    )
    enum_values = set(schema["$defs"]["ErrorCode"]["enum"])
    assert enum_values == {code.value for code in ErrorCode}
