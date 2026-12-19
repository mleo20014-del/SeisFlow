"""Контракты ссылок на наборы данных DatasetRef и табличные объекты."""

from __future__ import annotations

from typing import Annotated

from pydantic import ConfigDict, Field, model_validator

from core.contracts.base import (
    ContractModel,
    NonEmptyStr,
    SafeUri,
    VersionedContractModel,
)

LOCATION_PATTERN = r"^(local|(s3|corp):[A-Za-z0-9][A-Za-z0-9._-]*)$"

LocationStr = Annotated[str, Field(pattern=LOCATION_PATTERN)]
PositiveInt = Annotated[int, Field(gt=0)]


class DatasetRef(VersionedContractModel):
    """Переносимая ссылка на версию набора данных в Icechunk/MDIO без секретов."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Portable, secret-free reference to an Icechunk/MDIO dataset version."
            )
        }
    )

    dataset_id: NonEmptyStr = Field(
        title="Dataset ID",
        description="Logical dataset identifier within the project.",
    )
    location: LocationStr = Field(
        title="Storage Location",
        description="Storage profile: local, s3:<profile>, or corp:<profile>.",
    )
    repo_uri: SafeUri = Field(
        title="Repository URI",
        description="Icechunk repository URI without credentials or signed parameters.",
    )
    snapshot_id: NonEmptyStr = Field(
        title="Snapshot ID",
        description="Pinned immutable Icechunk snapshot identifier (required).",
    )
    branch_hint: NonEmptyStr | None = Field(
        default=None,
        title="Branch Hint",
        description="Optional navigation hint; never used as a mutable data version.",
    )
    tag_hint: NonEmptyStr | None = Field(
        default=None,
        title="Tag Hint",
        description="Optional Icechunk tag navigation hint.",
    )
    group_path: NonEmptyStr = Field(
        title="Group Path",
        description="MDIO group path inside the Icechunk repository.",
    )
    mdio_template: NonEmptyStr = Field(
        title="MDIO Template",
        description="MDIO layout template name.",
    )
    variable: NonEmptyStr = Field(
        title="Variable",
        description="Primary array variable name inside the MDIO group.",
    )
    shape: tuple[PositiveInt, ...] = Field(
        min_length=1,
        title="Shape",
        description="Array dimensions.",
    )
    chunks: tuple[PositiveInt, ...] = Field(
        min_length=1,
        title="Chunks",
        description="Chunk sizes aligned with shape.",
    )
    dtype: NonEmptyStr = Field(
        title="Data Type",
        description="NumPy/Zarr dtype name of the variable.",
    )
    access_patterns: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Access Patterns",
        description="Available optimized access patterns (e.g., fast_inline).",
    )

    @model_validator(mode="after")
    def _validate_shape_chunks_rank(self) -> DatasetRef:
        """Проверяет совпадение размерности shape и chunks."""
        if len(self.shape) != len(self.chunks):
            raise ValueError(
                f"Размерность chunks ({len(self.chunks)}) не совпадает "
                f"с размерностью shape ({len(self.shape)})"
            )
        return self


class TableInputRef(ContractModel):
    """Закреплённая ссылка на неизменяемую ревизию TableObject ветки."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Pinned reference to an immutable branch TableObject revision."
            )
        }
    )

    object_id: NonEmptyStr = Field(
        title="Table Object ID",
        description="Identifier of the branch TableObject.",
    )
    revision: int = Field(
        ge=0,
        title="Table Revision",
        description="Pinned immutable revision of the TableObject.",
    )
