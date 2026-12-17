"""Контрактные и модульные тесты RFC 8785 canonical_json (Issue 1.1.1.2)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from core.contracts.branch import Branch, BranchKind
from core.contracts.canonical import (
    MAX_SAFE_INT,
    MIN_SAFE_INT,
    CanonicalizationError,
    canonical_json,
    canonical_json_str,
)
from core.contracts.envelope import Actor, ActorKind

GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "rfc8785_vectors.json"


def _load_rfc8785_vectors() -> list[dict[str, str]]:
    """Загружает официальные тестовые векторы RFC 8785."""
    data = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


@pytest.mark.contract
@pytest.mark.parametrize(
    "vector",
    _load_rfc8785_vectors(),
    ids=lambda v: v["name"],
)
def test_rfc8785_golden_vectors(vector: dict[str, str]) -> None:
    """canonical_json побайтно совпадает с эталонными векторами RFC 8785."""
    parsed = json.loads(vector["input_json"])
    result_bytes = canonical_json(parsed)
    expected_bytes = vector["expected"].encode("utf-8")
    assert result_bytes == expected_bytes


@pytest.mark.contract
def test_utf16_key_ordering_differs_from_codepoint_order() -> None:
    """Ключ с emoji U+1F600 (UTF-16 0xD83D) сортируется раньше U+FB33."""
    data = {"\ufb33": 1, "\U0001f600": 2}
    # По Unicode code points 0xFB33 < 0x1F600, но по RFC 8785 (UTF-16) наоборот.
    assert canonical_json_str(data) == '{"😀":2,"דּ":1}'


@pytest.mark.contract
def test_canonical_json_supports_pydantic_model() -> None:
    """canonical_json детерминированно сериализует Pydantic BaseModel."""
    branch = Branch(
        branch_id="main",
        project_id="proj-1",
        kind=BranchKind.MAIN,
        owner_actor=Actor(id="u1", kind=ActorKind.HUMAN),
    )
    raw = canonical_json(branch)
    assert raw == canonical_json(branch.model_dump(mode="json"))


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_value",
    [
        math.nan,
        math.inf,
        -math.inf,
        MAX_SAFE_INT + 1,
        MIN_SAFE_INT - 1,
        "\ud800",
        {"\ud800": 1},
        b"raw-bytes",
        {1, 2, 3},
        lambda x: x,
        dict,
        {"api_key": "sk-123"},
        {"url": "https://s3.example.com/repo?X-Amz-Signature=deadbeef"},
        {1: "non-str-key"},
    ],
)
def test_canonical_json_rejects_invalid_values(bad_value: Any) -> None:
    """Недопустимые типы, NaN/Inf, небезопасные int, суррогаты и секреты отклоняются."""
    with pytest.raises(CanonicalizationError) as exc_info:
        canonical_json(bad_value)
    assert exc_info.value.error_code == "CANONICALIZATION_FAILED"
