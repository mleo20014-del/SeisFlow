"""Графовые контракты: WorkGraph, GroupSpec, GraphPatch, Layout и WorkGraphView."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from core.contracts.base import (
    ContractModel,
    JsonObject,
    NonEmptyStr,
    ScalarMap,
    SchemaVersionStr,
    Sha256Hex,
    UtcDatetime,
    UuidStr,
    VersionedContractModel,
)
from core.contracts.descriptor import NodeTypeDescriptor
from core.contracts.envelope import Actor
from core.contracts.errors import ErrorCode


class PlacementHint(ContractModel):
    """Указание на размещение вычислений ноды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Compute placement hint for a node."}
    )

    cluster: NonEmptyStr | None = Field(
        default=None,
        title="Cluster",
        description="Target cluster profile identifier (e.g., local, cloud:<name>).",
    )
    location: NonEmptyStr | None = Field(
        default=None,
        title="Location",
        description="Target storage location profile.",
    )
    device: Literal["cpu", "gpu", "auto"] | None = Field(
        default=None,
        title="Device",
        description="Requested compute device: cpu, gpu, or auto.",
    )
    strict_device: bool = Field(
        default=False,
        title="Strict Device",
        description="Fail with DEVICE_UNAVAILABLE instead of falling back to CPU.",
    )


class Endpoint(ContractModel):
    """Конечная точка ребра графа (нода/группа и порт)."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Graph edge endpoint (node/group and port)."}
    )

    node_id: UuidStr = Field(
        title="Node ID",
        description="Stable UUID of the node or group.",
    )
    port_id: NonEmptyStr = Field(
        title="Port ID",
        description="Stable port identifier.",
    )


class Edge(ContractModel):
    """Направленное ребро между выходным и входным портами одного уровня."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Directed edge between same-level output and input ports."
        }
    )

    source: Endpoint = Field(
        title="Source",
        description="Output endpoint.",
    )
    target: Endpoint = Field(
        title="Target",
        description="Input endpoint.",
    )


class NodeInstance(ContractModel):
    """Экземпляр листовой ноды в графе или подграфе."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Leaf node instance inside a graph or subgraph."
        }
    )

    node_id: UuidStr = Field(
        title="Node ID",
        description="Stable UUID unique across the entire WorkGraph.",
    )
    node_type: NonEmptyStr = Field(
        title="Node Type",
        description="Registered leaf node type identifier.",
    )
    node_schema_version: SchemaVersionStr = Field(
        title="Node Schema Version",
        description="Parameter schema version in MAJOR.MINOR format.",
    )
    params: JsonObject = Field(
        default_factory=dict,
        title="Parameters",
        description="JSON parameter values matching the node schema.",
    )
    placement: PlacementHint | None = Field(
        default=None,
        title="Placement",
        description="Optional compute placement hint.",
    )
    title: str = Field(
        default="",
        title="Title",
        description="Semantic display label stored in revision, excluded from hashes.",
    )


class GroupInputExposure(ContractModel):
    """Проброс входного порта группы на внутренние входные порты (fan-out)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Group input port exposure mapped to internal input ports (fan-out)."
            )
        }
    )

    group_port_id: NonEmptyStr = Field(
        title="Group Port ID",
        description="Exposed input port identifier on the group boundary.",
    )
    targets: tuple[Endpoint, ...] = Field(
        min_length=1,
        title="Targets",
        description="Internal leaf input endpoints receiving data from this port.",
    )


class GroupOutputExposure(ContractModel):
    """Проброс одного внутреннего выходного порта наружу на границу группы."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Group output port exposure mapped from one internal output port."
            )
        }
    )

    group_port_id: NonEmptyStr = Field(
        title="Group Port ID",
        description="Exposed output port identifier on the group boundary.",
    )
    source: Endpoint = Field(
        title="Source",
        description="Single internal leaf output endpoint.",
    )


class SubGraph(ContractModel):
    """Внутренний граф группы; содержит только листовые ноды (без рекурсии)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Internal graph of a group containing leaf nodes only (no recursion)."
            )
        }
    )

    nodes: tuple[NodeInstance, ...] = Field(
        default=(),
        title="Nodes",
        description="Leaf node instances inside the group.",
    )
    edges: tuple[Edge, ...] = Field(
        default=(),
        title="Edges",
        description="Internal edges between leaf nodes of the group.",
    )


class GroupSpec(ContractModel):
    """Спецификация группы одного уровня вложенности."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Single-level nested group specification."}
    )

    group_id: UuidStr = Field(
        title="Group ID",
        description="Stable UUID of the group.",
    )
    title: str = Field(
        default="",
        title="Title",
        description="Semantic group label stored in revision, excluded from hashes.",
    )
    subgraph: SubGraph = Field(
        default_factory=SubGraph,
        title="SubGraph",
        description="Leaf-only subgraph encapsulated by this group.",
    )
    inputs: tuple[GroupInputExposure, ...] = Field(
        default=(),
        title="Input Exposures",
        description="Group input ports mapped to internal leaf input endpoints.",
    )
    outputs: tuple[GroupOutputExposure, ...] = Field(
        default=(),
        title="Output Exposures",
        description="Group output ports mapped from internal leaf output endpoints.",
    )


class WorkGraph(VersionedContractModel):
    """Доменный граф обработки ветки (без визуального оформления Layout)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Domain processing graph of a branch without visual Layout."
        }
    )

    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Owning branch identifier.",
    )
    graph_id: NonEmptyStr = Field(
        title="Graph ID",
        description="Unique graph identifier within the branch.",
    )
    nodes: tuple[NodeInstance, ...] = Field(
        default=(),
        title="Root Nodes",
        description="Root-level leaf nodes.",
    )
    groups: tuple[GroupSpec, ...] = Field(
        default=(),
        title="Groups",
        description="Root-level groups (one nesting level).",
    )
    edges: tuple[Edge, ...] = Field(
        default=(),
        title="Root Edges",
        description="Root-level edges connecting root nodes and group ports.",
    )


class WorkGraphRevision(VersionedContractModel):
    """Неизменяемая доменная ревизия графа."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Immutable domain revision of a WorkGraph."}
    )

    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Owning branch identifier.",
    )
    graph_id: NonEmptyStr = Field(
        title="Graph ID",
        description="Graph identifier.",
    )
    revision: int = Field(
        ge=0,
        title="Revision",
        description="Monotonic revision number within (branch_id, graph_id).",
    )
    graph: WorkGraph = Field(
        title="Graph",
        description="Immutable WorkGraph snapshot at this revision.",
    )
    graph_hash: Sha256Hex = Field(
        title="Graph Hash",
        description="Canonical semantic hash of the graph.",
    )
    hash_algorithm: NonEmptyStr = Field(
        title="Hash Algorithm",
        description="Versioned canonical hashing algorithm identifier.",
    )
    command_id: UuidStr = Field(
        title="Command ID",
        description="Idempotency key of the command that created this revision.",
    )
    actor: Actor = Field(
        title="Actor",
        description="Actor who authored this revision.",
    )
    created_at: UtcDatetime = Field(
        title="Created At",
        description="UTC creation timestamp.",
    )


class ValidationIssue(ContractModel):
    """Типизированная проблема семантической валидации графа."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Typed semantic validation issue of a WorkGraph."
        }
    )

    error_code: ErrorCode = Field(
        title="Error Code",
        description="Registered machine-readable validation error code.",
    )
    params: ScalarMap = Field(
        default_factory=dict,
        title="Parameters",
        description="Safe scalar formatting parameters.",
    )
    node_path: NonEmptyStr | None = Field(
        default=None,
        title="Node Path",
        description="Node path (group_id/node_id or node_id) when applicable.",
    )
    port_id: NonEmptyStr | None = Field(
        default=None,
        title="Port ID",
        description="Port identifier when applicable.",
    )
    operation_index: int | None = Field(
        default=None,
        ge=0,
        title="Operation Index",
        description="Zero-based index of the operation in GraphPatch.",
    )


class WorkGraphView(VersionedContractModel):
    """Read-only снимок графа для UI, консоли и AI (snapshot + cursor)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Read-only graph snapshot with cursor for UI, console, and AI clients."
            )
        }
    )

    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Owning project identifier.",
    )
    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Owning branch identifier.",
    )
    graph_id: NonEmptyStr = Field(
        title="Graph ID",
        description="Graph identifier.",
    )
    revision: int = Field(
        ge=0,
        title="Revision",
        description="Current head revision of the graph.",
    )
    graph_hash: Sha256Hex = Field(
        title="Graph Hash",
        description="Semantic hash of the graph at this revision.",
    )
    graph: WorkGraph = Field(
        title="Graph",
        description="Domain WorkGraph snapshot.",
    )
    registry: tuple[NodeTypeDescriptor, ...] = Field(
        default=(),
        title="Registry Descriptors",
        description="Portable node type descriptors valid for this view.",
    )
    validation: tuple[ValidationIssue, ...] = Field(
        default=(),
        title="Validation Issues",
        description="Current semantic validation issues of the graph.",
    )
    cursor: NonEmptyStr = Field(
        title="Cursor",
        description="Event stream cursor for snapshot+cursor catch-up.",
    )


# --- 12 операций атомарного GraphPatch ----------------------------------------


class AddGroupOp(ContractModel):
    """Операция добавления группы на корневой уровень графа."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Operation adding a group to the root level of a graph."
        }
    )

    op: Literal["AddGroup"] = Field(default="AddGroup", title="Operation")
    group: GroupSpec = Field(title="Group", description="New group specification.")


class RemoveGroupOp(ContractModel):
    """Операция удаления группы с корневого уровня графа."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Operation removing a group from the root level of a graph."
        }
    )

    op: Literal["RemoveGroup"] = Field(default="RemoveGroup", title="Operation")
    group_id: UuidStr = Field(title="Group ID", description="Target group UUID.")


class AddNodeOp(ContractModel):
    """Операция добавления листовой ноды в корень или указанную группу."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Operation adding a leaf node to the root level or a target group."
            )
        }
    )

    op: Literal["AddNode"] = Field(default="AddNode", title="Operation")
    node: NodeInstance = Field(title="Node", description="New leaf node instance.")
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Target group UUID, or null for root level.",
    )


class RemoveNodeOp(ContractModel):
    """Операция удаления листовой ноды из корня или группы."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Operation removing a leaf node from the root level or a group."
            )
        }
    )

    op: Literal["RemoveNode"] = Field(default="RemoveNode", title="Operation")
    node_id: UuidStr = Field(title="Node ID", description="Target leaf node UUID.")
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Owning group UUID, or null for root level.",
    )


class ConnectPortsOp(ContractModel):
    """Операция соединения портов одного уровня."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Operation connecting two same-level ports."}
    )

    op: Literal["ConnectPorts"] = Field(default="ConnectPorts", title="Operation")
    edge: Edge = Field(title="Edge", description="Directed edge to add.")
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Owning group UUID for internal edge, or null for root level.",
    )


class DisconnectPortsOp(ContractModel):
    """Операция разрыва ребра между портами одного уровня."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Operation disconnecting an edge between same-level ports."
        }
    )

    op: Literal["DisconnectPorts"] = Field(default="DisconnectPorts", title="Operation")
    edge: Edge = Field(title="Edge", description="Directed edge to remove.")
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Owning group UUID for internal edge, or null for root level.",
    )


class SetNodeParamsOp(ContractModel):
    """Операция обновления параметров листовой ноды."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Operation updating leaf node parameters."}
    )

    op: Literal["SetNodeParams"] = Field(default="SetNodeParams", title="Operation")
    node_id: UuidStr = Field(title="Node ID", description="Target leaf node UUID.")
    params: JsonObject = Field(
        title="Parameters",
        description="Updated parameter dictionary.",
    )
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Owning group UUID, or null for root level.",
    )


class SetTitleOp(ContractModel):
    """Операция изменения смысловой подписи ноды или группы (вне хешей)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Operation updating the semantic title of a node or group (off-hash)."
            )
        }
    )

    op: Literal["SetTitle"] = Field(default="SetTitle", title="Operation")
    target_id: UuidStr = Field(
        title="Target ID",
        description="UUID of the node or group.",
    )
    target_kind: Literal["node", "group"] = Field(
        title="Target Kind",
        description="Whether target_id refers to a node or a group.",
    )
    title: str = Field(
        title="Title",
        description="New semantic title.",
    )


class ExposeGroupInputOp(ContractModel):
    """Операция публикации входного порта группы."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Operation exposing a group input port."}
    )

    op: Literal["ExposeGroupInput"] = Field(
        default="ExposeGroupInput", title="Operation"
    )
    group_id: UuidStr = Field(title="Group ID", description="Target group UUID.")
    exposure: GroupInputExposure = Field(
        title="Input Exposure",
        description="Group input exposure definition.",
    )


class ExposeGroupOutputOp(ContractModel):
    """Операция публикации выходного порта группы."""

    model_config = ConfigDict(
        json_schema_extra={"description": "Operation exposing a group output port."}
    )

    op: Literal["ExposeGroupOutput"] = Field(
        default="ExposeGroupOutput", title="Operation"
    )
    group_id: UuidStr = Field(title="Group ID", description="Target group UUID.")
    exposure: GroupOutputExposure = Field(
        title="Output Exposure",
        description="Group output exposure definition.",
    )


class UnexposeGroupPortOp(ContractModel):
    """Операция снятия публикации входного или выходного порта группы."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Operation removing an exposed input or output group port."
        }
    )

    op: Literal["UnexposeGroupPort"] = Field(
        default="UnexposeGroupPort", title="Operation"
    )
    group_id: UuidStr = Field(title="Group ID", description="Target group UUID.")
    group_port_id: NonEmptyStr = Field(
        title="Group Port ID",
        description="Exposed port identifier to remove.",
    )
    direction: Literal["input", "output"] = Field(
        title="Direction",
        description="Exposed port direction: input or output.",
    )


class SetPlacementOp(ContractModel):
    """Операция задания или сброса placement hint листовой ноды."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Operation setting or clearing a leaf node placement hint."
        }
    )

    op: Literal["SetPlacement"] = Field(default="SetPlacement", title="Operation")
    node_id: UuidStr = Field(title="Node ID", description="Target leaf node UUID.")
    placement: PlacementHint | None = Field(
        default=None,
        title="Placement",
        description="New placement hint, or null to clear.",
    )
    group_id: UuidStr | None = Field(
        default=None,
        title="Group ID",
        description="Owning group UUID, or null for root level.",
    )


GraphPatchOp = Annotated[
    AddGroupOp
    | RemoveGroupOp
    | AddNodeOp
    | RemoveNodeOp
    | ConnectPortsOp
    | DisconnectPortsOp
    | SetNodeParamsOp
    | SetTitleOp
    | ExposeGroupInputOp
    | ExposeGroupOutputOp
    | UnexposeGroupPortOp
    | SetPlacementOp,
    Field(discriminator="op"),
]


class GraphPatch(VersionedContractModel):
    """Атомарный патч доменного графа с CAS по expected_revision."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Atomic domain graph patch guarded by expected_revision CAS."
            )
        }
    )

    command_id: UuidStr = Field(
        title="Command ID",
        description="Idempotency key (UUIDv7).",
    )
    project_id: NonEmptyStr = Field(
        title="Project ID",
        description="Target project identifier.",
    )
    branch_id: NonEmptyStr = Field(
        title="Branch ID",
        description="Target branch identifier.",
    )
    graph_id: NonEmptyStr = Field(
        title="Graph ID",
        description="Target graph identifier.",
    )
    expected_revision: int = Field(
        ge=0,
        title="Expected Revision",
        description="Expected head revision for CAS validation.",
    )
    operations: tuple[GraphPatchOp, ...] = Field(
        min_length=1,
        title="Operations",
        description="Ordered atomic sequence of graph operations.",
    )


# --- Визуальное оформление Layout (вне ревизий и хешей) -----------------------


class Position2D(ContractModel):
    """Координаты узла или группы на холсте редактора."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "2D coordinates of a node or group on the editor canvas."
        }
    )

    x: float = Field(title="X", description="Horizontal canvas coordinate.")
    y: float = Field(title="Y", description="Vertical canvas coordinate.")


class NodeLayout(ContractModel):
    """Оформление одной ноды в редакторе графа."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Visual layout settings for a single node in the editor."
        }
    )

    position: Position2D = Field(
        title="Position",
        description="2D canvas position.",
    )
    color: NonEmptyStr | None = Field(
        default=None,
        title="Color",
        description="Optional color token or hex string.",
    )
    label: str | None = Field(
        default=None,
        title="Label",
        description="Optional non-canonical visual label.",
    )


class GroupLayout(ContractModel):
    """Оформление группы в редакторе графа."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Visual layout settings for a group in the editor."
        }
    )

    position: Position2D = Field(
        title="Position",
        description="2D canvas position.",
    )
    collapsed: bool = Field(
        default=False,
        title="Collapsed",
        description="Whether the group is collapsed on the canvas.",
    )
    color: NonEmptyStr | None = Field(
        default=None,
        title="Color",
        description="Optional color token or hex string.",
    )
    label: str | None = Field(
        default=None,
        title="Label",
        description="Optional non-canonical visual label.",
    )


class Layout(VersionedContractModel):
    """Визуальное оформление графа пользователя (last-writer-wins, вне ревизий)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Per-user visual graph layout (last-writer-wins, outside revisions)."
            )
        }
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
    user_id: NonEmptyStr = Field(
        default="__default__",
        title="User ID",
        description="User identifier or '__default__' for branch template layout.",
    )
    nodes: dict[UuidStr, NodeLayout] = Field(
        default_factory=dict,
        title="Node Layouts",
        description="Per-node visual layout indexed by node_id.",
    )
    groups: dict[UuidStr, GroupLayout] = Field(
        default_factory=dict,
        title="Group Layouts",
        description="Per-group visual layout indexed by group_id.",
    )
    viewport: dict[str, float] | None = Field(
        default=None,
        title="Viewport",
        description="Optional canvas viewport state (e.g., zoom, center_x, center_y).",
    )
