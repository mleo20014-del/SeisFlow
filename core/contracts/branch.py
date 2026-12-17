"""Контракт ветки версионирования Branch."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from core.contracts.base import (
    ContractModel,
    NonEmptyStr,
    VersionedContractModel,
)
from core.contracts.envelope import Actor


class BranchKind(StrEnum):
    """Вид ветки, определяющий политику доступа и слияния."""

    MAIN = "main"
    USER = "user"
    AI_ASSIST = "ai_assist"


class BranchBase(ContractModel):
    """Точка ответвления от родительской ветки."""

    branch_id: NonEmptyStr = Field(
        title="Base Branch ID",
        description="Parent branch identifier.",
    )
    revision: int = Field(
        ge=0,
        title="Base Revision",
        description="Parent branch revision at fork time.",
    )


class Branch(VersionedContractModel):
    """Ветка версионирования графов, таблиц и наборов данных проекта."""

    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Unique branch identifier within the project.",
    )
    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Owning project identifier.",
    )
    kind: BranchKind = Field(
        title="Branch Kind",
        description="Branch kind: main, user, or ai_assist.",
    )
    owner_actor: Actor = Field(
        title="Owner Actor",
        description="Actor owning this branch.",
    )
    base: BranchBase | None = Field(
        default=None,
        title="Base",
        description="Fork origin (branch_id, revision) or null for root branch.",
    )
    archived: bool = Field(
        default=False,
        title="Archived",
        description="Whether the branch is archived (read-only).",
    )
