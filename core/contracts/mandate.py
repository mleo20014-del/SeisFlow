"""Контракт read-only мандата просмотрщика ViewerMandate."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field, field_validator

from core.contracts.base import (
    NonEmptyStr,
    UtcDatetime,
    UuidStr,
    VersionedContractModel,
)
from core.contracts.dataset import DatasetRef

_CREDENTIALS_REF_ALLOWED = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-:/"
)


class ViewerMandate(VersionedContractModel):
    """Ограниченный по проекту, снапшоту и TTL мандат чтения для VIEWER."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Project-, snapshot-, and TTL-scoped read-only mandate for VIEWER."
            )
        }
    )

    mandate_id: UuidStr = Field(
        title="Mandate ID",
        description="Unique mandate identifier (UUIDv7).",
    )
    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Owning project identifier.",
    )
    dataset_ref: DatasetRef = Field(
        title="Dataset Ref",
        description="Pinned read-only DatasetRef (snapshot_id required).",
    )
    mode: Literal["read_only"] = Field(
        default="read_only",
        title="Mode",
        description="Access mode; always read_only for VIEWER.",
    )
    credentials_ref: NonEmptyStr | None = Field(
        default=None,
        title="Credentials Reference",
        description="Key reference in local VIEWER vault (never a raw secret value).",
    )
    expires_at: UtcDatetime = Field(
        title="Expires At",
        description=(
            "UTC expiration timestamp according to /settings/core/mandate.json."
        ),
    )
    refresh_subject: NonEmptyStr = Field(
        default="core.mandate.refresh",
        title="Refresh Subject",
        description="NATS subject used to refresh the mandate before expiration.",
    )

    @field_validator("credentials_ref")
    @classmethod
    def _validate_credentials_ref(cls, value: str | None) -> str | None:
        """Проверяет, что credentials_ref — имя ссылки, а не URL/секрет."""
        if value is None:
            return None
        if "://" in value or not set(value).issubset(_CREDENTIALS_REF_ALLOWED):
            raise ValueError(
                "credentials_ref обязан быть именем ссылки в сейфе, без URL и пробелов"
            )
        return value
