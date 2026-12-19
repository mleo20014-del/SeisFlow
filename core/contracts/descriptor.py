"""Контракт переносимого дескриптора типа ноды NodeTypeDescriptor."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field

from core.contracts.base import (
    ContractEnum,
    ContractModel,
    JsonObject,
    NonEmptyStr,
    SchemaVersionStr,
    Sha256Hex,
    VersionedContractModel,
)


class PortDirection(ContractEnum):
    """Направление порта ноды."""

    __schema_description__ = "Node port direction."

    INPUT = "input"
    OUTPUT = "output"


class PortSpec(ContractModel):
    """Описание входного или выходного порта ноды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Node input or output port specification."}
    )

    port_id: NonEmptyStr = Field(
        title="Port ID",
        description="Stable machine-readable port identifier.",
    )
    direction: PortDirection = Field(
        title="Direction",
        description="Port direction: input or output.",
    )
    data_type: NonEmptyStr = Field(
        title="Data Type",
        description="Domain port data type (e.g., seismic_cube, table, segy_path).",
    )
    required: bool = Field(
        default=True,
        title="Required",
        description="Whether an input port must be connected.",
    )
    units: NonEmptyStr | None = Field(
        default=None,
        title="Units",
        description="Expected physical units when applicable.",
    )
    dtypes: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Allowed Dtypes",
        description="Allowed NumPy/Zarr dtypes; empty means unconstrained.",
    )


class ResourceConstraints(ContractModel):
    """Декларативные требования и возможности ноды по устройствам и памяти."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Declarative device and memory requirements and capabilities of a node."
            )
        }
    )

    supports_cpu: bool = Field(
        default=True,
        title="Supports CPU",
        description="Whether the node has a CPU implementation.",
    )
    supports_gpu: bool = Field(
        default=False,
        title="Supports GPU",
        description="Whether the node has a GPU implementation.",
    )
    gpu_backend: Literal["none", "cupy", "torch"] = Field(
        default="none",
        title="GPU Backend",
        description="GPU compute backend used by the node.",
    )
    min_memory_bytes: int | None = Field(
        default=None,
        ge=0,
        title="Minimum Memory Bytes",
        description="Optional minimum worker memory requirement in bytes.",
    )
    requires_full_axis: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Requires Full Axis",
        description="Axes that must not be chunked across workers (e.g., time).",
    )


class NodeTypeDescriptor(VersionedContractModel):
    """Переносимое описание зарегистрированного типа ноды без Python-классов."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Portable descriptor of a registered node type without Python classes."
            )
        }
    )

    node_type: NonEmptyStr = Field(
        title="Node Type",
        description="Unique registered leaf node type identifier.",
    )
    node_schema_version: SchemaVersionStr = Field(
        title="Node Schema Version",
        description="Parameter schema version in MAJOR.MINOR format.",
    )
    params_schema: JsonObject = Field(
        title="Parameters JSON Schema",
        description="JSON Schema describing node parameters.",
    )
    defaults: JsonObject = Field(
        default_factory=dict,
        title="Default Parameters",
        description="Normalized default parameter values.",
    )
    ports: tuple[PortSpec, ...] = Field(
        title="Ports",
        description="Input and output port specifications.",
    )
    semantic_signature: JsonObject = Field(
        default_factory=dict,
        title="Semantic Signature",
        description="Output semantic signature used for validation and hashing.",
    )
    deterministic: bool = Field(
        title="Deterministic",
        description=(
            "Whether identical inputs produce deterministic outputs (required)."
        ),
    )
    device_sensitive: bool = Field(
        default=False,
        title="Device Sensitive",
        description="Whether actual compute device enters node_hash.",
    )
    materialize: bool = Field(
        default=False,
        title="Materialize",
        description="Whether MANAGER must materialize this node output to Icechunk.",
    )
    resource_constraints: ResourceConstraints = Field(
        default_factory=ResourceConstraints,
        title="Resource Constraints",
        description="Declarative device and memory constraints.",
    )
    resource_estimator_version: NonEmptyStr = Field(
        title="Resource Estimator Version",
        description="Version identifier of the node resource estimator.",
    )
    metric_names: tuple[NonEmptyStr, ...] = Field(
        default=(),
        title="Allowed Metric Names",
        description="Allowlist of node-level metric names reported during execution.",
    )
    implementation_version: NonEmptyStr = Field(
        title="Implementation Version",
        description="Semantic version of the node implementation.",
    )
    implementation_digest: Sha256Hex = Field(
        title="Implementation Digest",
        description="SHA-256 digest of node source files and numeric_deps versions.",
    )
