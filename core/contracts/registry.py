"""Реестр переносимых wire-контрактов SeisFlow."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from core.contracts.base import CONTRACT_SCHEMA_VERSION
from core.contracts.branch import Branch
from core.contracts.dataset import DatasetRef
from core.contracts.descriptor import NodeTypeDescriptor
from core.contracts.envelope import (
    CommandAccepted,
    CommandPendingApproval,
    CommandRejected,
    Envelope,
    ErrorPayload,
)
from core.contracts.execution import (
    ExecutionSpec,
    ExecutionSpecDispatchRef,
    NodeMetricBatch,
    NodeResult,
)
from core.contracts.graph import (
    GraphPatch,
    GroupSpec,
    Layout,
    WorkGraph,
    WorkGraphRevision,
    WorkGraphView,
)
from core.contracts.hashing import GraphHashInput, NodeHashInput
from core.contracts.mandate import ViewerMandate


@dataclass(frozen=True, slots=True)
class ContractEntry:
    """Запись зарегистрированного wire-контракта (внутрипроцессная структура)."""

    name: str
    model: type[BaseModel]
    schema_version: str


class ContractRegistry:
    """Реестр переносимых pydantic-контрактов без дубликатов."""

    def __init__(self) -> None:
        self._entries: dict[str, ContractEntry] = {}

    def register(
        self,
        model: type[BaseModel],
        *,
        name: str | None = None,
        schema_version: str = CONTRACT_SCHEMA_VERSION,
    ) -> ContractEntry:
        """Регистрирует модель контракта; дубликат имени отклоняется."""
        contract_name = name if name is not None else model.__name__
        if contract_name in self._entries:
            raise ValueError(f"Контракт {contract_name!r} уже зарегистрирован")
        entry = ContractEntry(
            name=contract_name,
            model=model,
            schema_version=schema_version,
        )
        self._entries[contract_name] = entry
        return entry

    def get(self, name: str) -> ContractEntry:
        """Возвращает запись контракта по имени или поднимает KeyError."""
        if name not in self._entries:
            raise KeyError(f"Незарегистрированный контракт: {name!r}")
        return self._entries[name]

    def entries(self) -> tuple[ContractEntry, ...]:
        """Возвращает все записи, детерминированно отсортированные по имени."""
        return tuple(self._entries[k] for k in sorted(self._entries))

    def names(self) -> tuple[str, ...]:
        """Возвращает отсортированный кортеж имён зарегистрированных контрактов."""
        return tuple(sorted(self._entries))


DEFAULT_CONTRACT_MODELS: tuple[type[BaseModel], ...] = (
    Branch,
    CommandAccepted,
    CommandPendingApproval,
    CommandRejected,
    DatasetRef,
    Envelope,
    ErrorPayload,
    ExecutionSpec,
    ExecutionSpecDispatchRef,
    GraphHashInput,
    GraphPatch,
    GroupSpec,
    Layout,
    NodeHashInput,
    NodeMetricBatch,
    NodeResult,
    NodeTypeDescriptor,
    ViewerMandate,
    WorkGraph,
    WorkGraphRevision,
    WorkGraphView,
)


def default_registry() -> ContractRegistry:
    """Создаёт реестр со всеми переносимыми контрактами текущей версии."""
    registry = ContractRegistry()
    for model in DEFAULT_CONTRACT_MODELS:
        registry.register(model)
    return registry
