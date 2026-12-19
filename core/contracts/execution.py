"""Контракты исполнения: ExecutionSpec, DispatchRef, NodeResult, NodeMetricBatch."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from core.contracts.base import (
    ContractEnum,
    ContractModel,
    NonEmptyStr,
    ScalarMap,
    SchemaVersionStr,
    Sha256Hex,
    UtcDatetime,
    UuidStr,
    VersionedContractModel,
)
from core.contracts.dataset import DatasetRef, TableInputRef
from core.contracts.envelope import ErrorPayload
from core.contracts.graph import Endpoint, PlacementHint, WorkGraph

METRIC_NAME_PATTERN = r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$"
MAX_METRICS_PER_BATCH = 256
MAX_METRIC_BATCH_BYTES = 65_536

MetricNameStr = Annotated[str, Field(pattern=METRIC_NAME_PATTERN)]


class JobClass(ContractEnum):
    """Класс задания (RUN — основной расчёт, PREVIEW — интерактивный предпросмотр)."""

    __schema_description__ = (
        "Job execution class: RUN for standard execution or PREVIEW for interactive."
    )

    RUN = "RUN"
    PREVIEW = "PREVIEW"


class ServiceClass(ContractEnum):
    """Приоритет обслуживания задания в очередях WORK."""

    __schema_description__ = "Job queue priority class in WORK streams."

    HIGH = "high"
    MEDIUM = "medium"


class JobStatus(ContractEnum):
    """Статусы машины состояний задания (ARCHITECT.md §7, CORE-builder)."""

    __schema_description__ = "Job state machine lifecycle status."

    SUBMITTED = "SUBMITTED"
    VALIDATED = "VALIDATED"
    QUEUED = "QUEUED"
    WAITING_FOR_HUMAN = "WAITING_FOR_HUMAN"
    DISPATCHED = "DISPATCHED"
    WAITING_FOR_RESOURCES = "WAITING_FOR_RESOURCES"
    RUNNING = "RUNNING"
    COMMITTING = "COMMITTING"
    SUCCEEDED = "SUCCEEDED"
    PARTIALLY_FAILED = "PARTIALLY_FAILED"
    FAILED = "FAILED"
    RETRY_WAIT = "RETRY_WAIT"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"


class NodeExecutionStatus(ContractEnum):
    """Терминальный статус исполнения листовой ноды в попытке задания."""

    __schema_description__ = (
        "Terminal execution status of a leaf node in a job attempt."
    )

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SKIPPED_CACHED = "SKIPPED_CACHED"
    SKIPPED_CULLED = "SKIPPED_CULLED"


class ImplementationDigestRef(ContractModel):
    """Зафиксированный digest реализации конкретного типа ноды."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Pinned implementation digest of a specific node type."
        }
    )

    node_type: NonEmptyStr = Field(
        title="Node Type",
        description="Registered leaf node type identifier.",
    )
    node_schema_version: SchemaVersionStr = Field(
        title="Node Schema Version",
        description="Parameter schema version.",
    )
    implementation_version: NonEmptyStr = Field(
        title="Implementation Version",
        description="Semantic version of node implementation.",
    )
    implementation_digest: Sha256Hex = Field(
        title="Implementation Digest",
        description="SHA-256 digest of node implementation and numeric_deps.",
    )


class ManagerLimits(ContractModel):
    """Абсолютные лимиты ресурсов, вычисленные MANAGER из процентов настроек."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Absolute resource limits computed by MANAGER from percentage settings."
            )
        }
    )

    wall_time_s: int | None = Field(
        default=None,
        gt=0,
        title="Wall Time (s)",
        description="Optional job wall-clock limit in seconds.",
    )
    memory_per_worker_bytes: int = Field(
        gt=0,
        title="Memory Per Worker (bytes)",
        description="Absolute per-worker memory limit in bytes.",
    )
    n_workers: int = Field(
        ge=1,
        title="CPU Workers",
        description="Number of local/cluster CPU workers.",
    )
    gpu_workers: int = Field(
        default=0,
        ge=0,
        title="GPU Workers",
        description="Number of GPU workers allocated for the job.",
    )


class ManagerParallelism(ContractModel):
    """Лимиты параллелизма заданий и сегментов в MANAGER."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Concurrency limits for jobs and DAG segments in MANAGER."
        }
    )

    max_concurrent_segments: int = Field(
        ge=1,
        title="Max Concurrent Segments",
        description="Maximum number of concurrently executing DAG segments.",
    )
    max_concurrent_jobs: int = Field(
        ge=1,
        title="Max Concurrent Jobs",
        description="Maximum number of concurrently executing jobs.",
    )


class ManagerConfigSnapshot(ContractModel):
    """Зафиксированная конфигурация MANAGER на момент запуска задания."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Frozen MANAGER configuration captured at job submission."
        }
    )

    placement_default: PlacementHint = Field(
        default_factory=PlacementHint,
        title="Default Placement",
        description="Default cluster and storage location placement.",
    )
    service_class: ServiceClass = Field(
        default=ServiceClass.MEDIUM,
        title="Service Class",
        description="Queue priority class: high or medium.",
    )
    limits: ManagerLimits = Field(
        title="Limits",
        description="Resolved absolute worker resource limits.",
    )
    parallelism: ManagerParallelism = Field(
        title="Parallelism",
        description="Concurrency limits for jobs and segments.",
    )
    retries: int = Field(
        default=0,
        ge=0,
        title="Retries",
        description="Internal Dask task retries within the same attempt.",
    )
    survey_order: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Survey Order",
        description="Optional ordering of survey profiles.",
    )


class ExecutionSpec(VersionedContractModel):
    """Неизменяемая спецификация запуска задания, хранимая в Project DB."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Immutable job execution specification stored in Project DB."
        }
    )

    job_id: UuidStr = Field(
        title="Job ID",
        description="Unique job identifier (UUIDv7).",
    )
    attempt: int = Field(
        ge=1,
        title="Attempt",
        description="Monotonic attempt number assigned by CORE.",
    )
    job_class: JobClass = Field(
        default=JobClass.RUN,
        title="Job Class",
        description="Execution class: RUN or PREVIEW.",
    )
    command_id: UuidStr = Field(
        title="Command ID",
        description="Idempotency key of the RunGraph/RetryJob command.",
    )
    correlation_id: NonEmptyStr = Field(
        title="Correlation ID",
        description="End-to-end correlation identifier.",
    )
    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Project identifier.",
    )
    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Branch identifier.",
    )
    graph_id: NonEmptyStr = Field(
        title="Graph ID",
        description="Graph identifier.",
    )
    graph_revision: int = Field(
        ge=0,
        title="Graph Revision",
        description="Pinned graph revision.",
    )
    graph_hash: Sha256Hex = Field(
        title="Graph Hash",
        description="Canonical semantic hash of the pinned graph.",
    )
    graph: WorkGraph = Field(
        title="WorkGraph",
        description="Frozen domain graph snapshot.",
    )
    selected_outputs: tuple[Endpoint, ...] = Field(
        min_length=1,
        title="Selected Outputs",
        description="Target output endpoints determining ancestor closure.",
    )
    pinned_inputs: tuple[DatasetRef, ...] = Field(
        default=(),
        title="Pinned Inputs",
        description="External DatasetRef inputs with mandatory snapshot_id.",
    )
    pinned_tables: tuple[TableInputRef, ...] = Field(
        default=(),
        title="Pinned Tables",
        description="Pinned TableObject revisions used by the job.",
    )
    manager_config_revision: NonEmptyStr = Field(
        title="Manager Config Revision",
        description="Revision identifier of manager_config.",
    )
    manager_config: ManagerConfigSnapshot = Field(
        title="Manager Config",
        description="Frozen MANAGER configuration for this execution.",
    )
    registry_revision: NonEmptyStr = Field(
        title="Registry Revision",
        description="Immutable node registry snapshot revision.",
    )
    implementation_digests: tuple[ImplementationDigestRef, ...] = Field(
        default=(),
        title="Implementation Digests",
        description="Pinned node implementation digests for reproducibility.",
    )
    cluster_profile_refs: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Cluster Profile Refs",
        description="Referenced cluster profile names without credentials.",
    )
    created_at: UtcDatetime = Field(
        title="Created At",
        description="UTC creation timestamp.",
    )


class ExecutionSpecDispatchRef(VersionedContractModel):
    """Ссылочное сообщение в поток WORK вместо передачи тела ExecutionSpec."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Reference message published to WORK stream instead of ExecutionSpec."
            )
        }
    )

    job_id: UuidStr = Field(
        title="Job ID",
        description="Target job identifier.",
    )
    attempt: int = Field(
        ge=1,
        title="Attempt",
        description="Target attempt number.",
    )
    spec_digest: Sha256Hex = Field(
        title="Spec Digest",
        description="SHA-256 digest of the canonical ExecutionSpec body.",
    )
    service_class: ServiceClass = Field(
        title="Service Class",
        description="Queue priority class: high or medium.",
    )
    job_class: JobClass = Field(
        default=JobClass.RUN,
        title="Job Class",
        description="Execution class: RUN or PREVIEW.",
    )


class NodeOutputRef(ContractModel):
    """Ссылка на материализованный выходной набор данных ноды."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Reference to a materialized output dataset of a node."
        }
    )

    output_port: NonEmptyStr = Field(
        title="Output Port",
        description="Output port identifier.",
    )
    dataset_ref: DatasetRef = Field(
        title="Dataset Ref",
        description="Pinned DatasetRef committed to Icechunk.",
    )


class NodeTimings(ContractModel):
    """Временные метки этапов исполнения листовой ноды."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Lifecycle execution timestamps of a leaf node."
        }
    )

    queued: UtcDatetime | None = Field(
        default=None,
        title="Queued At",
        description="UTC timestamp when the node entered queue.",
    )
    started: UtcDatetime | None = Field(
        default=None,
        title="Started At",
        description="UTC timestamp when execution started.",
    )
    finished: UtcDatetime | None = Field(
        default=None,
        title="Finished At",
        description="UTC timestamp when execution reached terminal status.",
    )


class NodeResult(VersionedContractModel):
    """Идемпотентный результат исполнения листовой ноды (ключ: job, node, attempt)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Idempotent leaf node execution result keyed by (job, node, attempt)."
            )
        }
    )

    message_id: UuidStr = Field(
        title="Message ID",
        description="Unique UUIDv7 message identifier (Nats-Msg-Id).",
    )
    job_id: UuidStr = Field(
        title="Job ID",
        description="Owning job identifier.",
    )
    node_id: UuidStr = Field(
        title="Node ID",
        description="Leaf node identifier.",
    )
    attempt: int = Field(
        ge=1,
        title="Attempt",
        description="Attempt number assigned by CORE.",
    )
    segment_id: NonEmptyStr = Field(
        title="Segment ID",
        description="Deterministic identifier of the compiled execution segment.",
    )
    node_hash: Sha256Hex = Field(
        title="Node Hash",
        description="Canonical semantic hash computed for this node.",
    )
    status: NodeExecutionStatus = Field(
        title="Status",
        description="Terminal execution status of the node.",
    )
    actual_device: Literal["cpu", "gpu"] | None = Field(
        default=None,
        title="Actual Device",
        description="Actual device where computation ran (cpu or gpu).",
    )
    device_fallback: bool = Field(
        default=False,
        title="Device Fallback",
        description="True when GPU was requested and execution fell back to CPU.",
    )
    outputs: tuple[NodeOutputRef, ...] = Field(
        default=(),
        title="Outputs",
        description="Materialized output dataset references (empty for lazy nodes).",
    )
    stats: ScalarMap = Field(
        default_factory=dict,
        title="Statistics",
        description="Small scalar summary statistics (no arrays).",
    )
    timings: NodeTimings = Field(
        default_factory=NodeTimings,
        title="Timings",
        description="Execution lifecycle timestamps.",
    )
    error: ErrorPayload | None = Field(
        default=None,
        title="Error",
        description="Structured error payload when status is FAILED.",
    )

    @model_validator(mode="after")
    def _validate_status_invariants(self) -> NodeResult:
        """Проверяет согласованность status, error и device_fallback."""
        if self.status is NodeExecutionStatus.FAILED and self.error is None:
            raise ValueError("При статусе FAILED поле error обязательно")
        if self.device_fallback and self.actual_device == "gpu":
            raise ValueError(
                "При device_fallback фактическое устройство не может быть gpu"
            )
        return self


class MetricPoint(ContractModel):
    """Одна скалярная точка метрики ноды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Single scalar node metric data point."}
    )

    name: MetricNameStr = Field(
        title="Metric Name",
        description="Allowlisted node metric name without high-cardinality tokens.",
    )
    value: float = Field(
        title="Value",
        description="Finite scalar metric value.",
    )
    step: int = Field(
        ge=0,
        title="Step",
        description="Monotonic step number within the attempt.",
    )
    timestamp: UtcDatetime = Field(
        title="Timestamp",
        description="UTC observation timestamp.",
    )


class NodeMetricBatch(VersionedContractModel):
    """Ограниченный пакет метрик ноды, передаваемый из MANAGER в CORE."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Bounded batch of node metrics reported from MANAGER to CORE."
            )
        }
    )

    message_id: UuidStr = Field(
        title="Message ID",
        description="Unique UUIDv7 message identifier.",
    )
    batch_id: UuidStr = Field(
        title="Batch ID",
        description="Stable idempotency identifier preserved across publish retries.",
    )
    job_id: UuidStr = Field(
        title="Job ID",
        description="Owning job identifier.",
    )
    node_id: UuidStr = Field(
        title="Node ID",
        description="Leaf node identifier.",
    )
    attempt: int = Field(
        ge=1,
        title="Attempt",
        description="Attempt number assigned by CORE.",
    )
    metrics: tuple[MetricPoint, ...] = Field(
        max_length=MAX_METRICS_PER_BATCH,
        title="Metrics",
        description="Bounded sequence of node-level metric points.",
    )
    dropped_count: int = Field(
        default=0,
        ge=0,
        title="Dropped Count",
        description=(
            "Number of metric samples coalesced/dropped on worker buffer overflow."
        ),
    )

    @model_validator(mode="after")
    def _validate_batch_size(self) -> NodeMetricBatch:
        """Проверяет ограничение на суммарный размер пакета в байтах."""
        encoded_len = len(self.model_dump_json().encode("utf-8"))
        if encoded_len > MAX_METRIC_BATCH_BYTES:
            raise ValueError(
                f"Размер NodeMetricBatch ({encoded_len} Б) превышает лимит "
                f"{MAX_METRIC_BATCH_BYTES} Б"
            )
        return self
