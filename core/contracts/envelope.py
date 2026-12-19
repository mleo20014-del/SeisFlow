"""Контракты Envelope, Actor, ErrorPayload и CommandResult."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from core.contracts.base import (
    ContractEnum,
    ContractModel,
    JsonObject,
    NonEmptyStr,
    ScalarMap,
    UtcDatetime,
    UuidStr,
    VersionedContractModel,
)
from core.contracts.errors import ErrorCode


class MessageKind(ContractEnum):
    """Вид сообщения управляющей плоскости."""

    __schema_description__ = "Control plane message kind."

    PROPOSAL = "PROPOSAL"
    COMMAND = "COMMAND"
    EVENT = "EVENT"


class AggregateKind(ContractEnum):
    """Тип доменного агрегата в Envelope."""

    __schema_description__ = "Domain aggregate type targeted by an Envelope."

    GRAPH = "graph"
    NODE = "node"
    JOB = "job"
    PROJECT = "project"
    BRANCH = "branch"
    TABLE = "table"
    DATASET = "dataset"


class ActorKind(ContractEnum):
    """Категория субъекта действия."""

    __schema_description__ = "Actor category."

    HUMAN = "human"
    AGENT = "agent"
    SYSTEM = "system"


class MessageSource(ContractEnum):
    """Источник сообщения."""

    __schema_description__ = "Originating message source channel."

    UI = "UI"
    AI = "AI"
    SYSTEM = "SYSTEM"


class Actor(ContractModel):
    """Субъект, инициирующий команду или предложение."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Actor initiating a command or proposal."}
    )

    id: NonEmptyStr = Field(
        title="Actor ID",
        description="Unique identifier of the authenticated actor.",
    )
    kind: ActorKind = Field(
        title="Actor Kind",
        description="Actor category: human, agent, or system.",
    )


class ErrorPayload(ContractModel):
    """Типизированное описание доменной или исполнительной ошибки."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Structured description of a domain or execution error."
        }
    )

    error_code: ErrorCode = Field(
        title="Error Code",
        description="Registered machine-readable error code.",
    )
    params: ScalarMap = Field(
        default_factory=dict,
        title="Error Parameters",
        description="Safe scalar parameters for client-side message formatting.",
    )
    correlation_id: NonEmptyStr | None = Field(
        default=None,
        title="Correlation ID",
        description="End-to-end correlation identifier for log tracing.",
    )
    operation_index: int | None = Field(
        default=None,
        ge=0,
        title="Operation Index",
        description="Zero-based index of the failing operation inside GraphPatch.",
    )
    node_path: NonEmptyStr | None = Field(
        default=None,
        title="Node Path",
        description="Logical path of the failing node (group_id/node_id or node_id).",
    )
    port_id: NonEmptyStr | None = Field(
        default=None,
        title="Port ID",
        description="Identifier of the failing port when applicable.",
    )
    traceback_ref: NonEmptyStr | None = Field(
        default=None,
        title="Traceback Reference",
        description="Reference to bounded diagnostic traceback stored out-of-band.",
    )


class Envelope(VersionedContractModel):
    """Единый конверт Proposal / Command / Event управляющей плоскости."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Unified control-plane envelope for proposals, commands, and events."
            )
        }
    )

    message_id: UuidStr = Field(
        title="Message ID",
        description="Unique UUIDv7 message identifier used as Nats-Msg-Id.",
    )
    command_id: UuidStr = Field(
        title="Command ID",
        description="Idempotency key (UUIDv7) for command deduplication.",
    )
    kind: MessageKind = Field(
        title="Message Kind",
        description="Envelope kind: PROPOSAL, COMMAND, or EVENT.",
    )
    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Target project identifier.",
    )
    aggregate: AggregateKind = Field(
        title="Aggregate",
        description="Domain aggregate targeted by the message.",
    )
    aggregate_id: NonEmptyStr = Field(
        title="Aggregate ID",
        description="Identifier of the targeted aggregate instance.",
    )
    expected_revision: int | None = Field(
        default=None,
        ge=0,
        title="Expected Revision",
        description="Expected aggregate revision for CAS; null only on creation.",
    )
    actor: Actor = Field(
        title="Actor",
        description="Actor identity derived from authenticated session.",
    )
    source: MessageSource = Field(
        title="Source",
        description="Originating channel: UI, AI, or SYSTEM.",
    )
    correlation_id: NonEmptyStr = Field(
        title="Correlation ID",
        description="End-to-end correlation identifier across processes.",
    )
    causation_id: UuidStr | None = Field(
        default=None,
        title="Causation ID",
        description="Message ID of the direct cause of this message.",
    )
    created_at: UtcDatetime = Field(
        title="Created At",
        description="UTC timestamp recorded for audit purposes only.",
    )
    payload_type: NonEmptyStr = Field(
        title="Payload Type",
        description="Registered wire contract name describing payload structure.",
    )
    payload: JsonObject = Field(
        title="Payload",
        description="Serialized JSON payload matching payload_type.",
    )
    reason: NonEmptyStr | None = Field(
        default=None,
        title="Reason",
        description="Human-readable rationale; required for AI/agent messages.",
    )

    @model_validator(mode="after")
    def _require_reason_for_ai(self) -> Envelope:
        """Проверяет наличие обоснования для сообщений ИИ-агента."""
        if (
            self.source is MessageSource.AI or self.actor.kind is ActorKind.AGENT
        ) and self.reason is None:
            raise ValueError("Поле reason обязательно для сообщений AI/agent")
        return self


class CommandAccepted(VersionedContractModel):
    """Успешный результат применения команды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Accepted command execution outcome."}
    )

    status: Literal["accepted"] = Field(
        default="accepted",
        title="Status",
        description="Accepted command outcome.",
    )
    revision: int = Field(
        ge=0,
        title="Revision",
        description="Committed aggregate revision.",
    )
    event_ids: tuple[UuidStr, ...] = Field(
        default=(),
        title="Event IDs",
        description="Identifiers of durable events emitted by the transaction.",
    )


class CommandRejected(VersionedContractModel):
    """Отклонённый результат применения команды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Rejected command execution outcome."}
    )

    status: Literal["rejected"] = Field(
        default="rejected",
        title="Status",
        description="Rejected command outcome.",
    )
    error: ErrorPayload = Field(
        title="Error",
        description="Structured error payload explaining rejection.",
    )
    current_revision: int | None = Field(
        default=None,
        ge=0,
        title="Current Revision",
        description="Current aggregate head revision on REVISION_CONFLICT.",
    )


class CommandPendingApproval(VersionedContractModel):
    """Результат постановки предложения на одобрение человека (HITL)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Proposal outcome awaiting human approval (HITL)."
        }
    )

    status: Literal["pending_approval"] = Field(
        default="pending_approval",
        title="Status",
        description="Pending human approval outcome.",
    )
    proposal_id: UuidStr = Field(
        title="Proposal ID",
        description="Identifier of the stored HITL proposal.",
    )


CommandResult = Annotated[
    CommandAccepted | CommandRejected | CommandPendingApproval,
    Field(discriminator="status"),
]
