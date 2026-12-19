"""Канонические семантические хеши node_hash, graph_hash, spec_digest и digest кода.

Строгая зона (ARCHITECT.md §3): только stdlib, pydantic и core.contracts.*.
"""

from __future__ import annotations

import ast
import hashlib
import heapq
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, field_validator

from core.contracts.base import (
    ContractModel,
    JsonObject,
    NonEmptyStr,
    ScalarMap,
    SchemaVersionStr,
    Sha256Hex,
    UuidStr,
)
from core.contracts.canonical import canonical_json
from core.contracts.errors import ErrorCode
from core.contracts.execution import ExecutionSpec
from core.contracts.graph import (
    Edge,
    Endpoint,
    GroupInputExposure,
    GroupOutputExposure,
    GroupSpec,
    NodeInstance,
    PlacementHint,
    WorkGraph,
)

HASH_ALGORITHM: Literal["sha256+rfc8785+v1"] = "sha256+rfc8785+v1"


class GraphCycleError(ValueError):
    """Исключение при обнаружении цикла в раскрытом листовом DAG."""

    error_code: ErrorCode = ErrorCode.GRAPH_CYCLE

    def __init__(self, message: str, *, node_ids: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.node_ids = node_ids


class UpstreamInputBinding(ContractModel):
    """Привязка входного порта ноды к выходу предшественника."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Node input port binding to an upstream node output."
        }
    )

    input_port_id: NonEmptyStr = Field(
        title="Input Port ID",
        description="Target input port identifier on this node.",
    )
    kind: Literal["upstream"] = Field(
        default="upstream",
        title="Binding Kind",
        description="Upstream node output binding.",
    )
    source_output_port: NonEmptyStr = Field(
        title="Source Output Port",
        description="Output port identifier of the upstream node.",
    )
    source_node_hash: Sha256Hex = Field(
        title="Source Node Hash",
        description="Canonical node_hash of the upstream node.",
    )


class ExternalInputBinding(ContractModel):
    """Привязка входного порта ноды к закреплённому внешнему снапшоту."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": "Node input port binding to a pinned external snapshot."
        }
    )

    input_port_id: NonEmptyStr = Field(
        title="Input Port ID",
        description="Target input port identifier on this node.",
    )
    kind: Literal["external"] = Field(
        default="external",
        title="Binding Kind",
        description="External pinned Icechunk snapshot binding.",
    )
    snapshot_id: NonEmptyStr = Field(
        title="Snapshot ID",
        description="Pinned immutable Icechunk snapshot identifier.",
    )
    group_path: NonEmptyStr = Field(
        title="Group Path",
        description="MDIO group path inside the repository.",
    )
    variable: NonEmptyStr = Field(
        title="Variable",
        description="Primary array variable name.",
    )


NodeInputBinding = Annotated[
    UpstreamInputBinding | ExternalInputBinding,
    Field(discriminator="kind"),
]


class NodeHashInput(ContractModel):
    """Версионированная семантическая проекция ноды для вычисления node_hash."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Versioned semantic node projection used to compute node_hash."
            )
        }
    )

    hash_algorithm: Literal["sha256+rfc8785+v1"] = Field(
        default=HASH_ALGORITHM,
        title="Hash Algorithm",
        description="Versioned canonical hashing algorithm identifier.",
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
        title="Normalized Parameters",
        description="Normalized semantic node parameters with materialized defaults.",
    )
    implementation_version: NonEmptyStr = Field(
        title="Implementation Version",
        description="Semantic version of node implementation.",
    )
    implementation_digest: Sha256Hex = Field(
        title="Implementation Digest",
        description="SHA-256 digest of node source files and numeric_deps versions.",
    )
    worker_image_digest: Sha256Hex | None = Field(
        default=None,
        title="Worker Image Digest",
        description="Optional Podman worker image digest (reproducibility=strict).",
    )
    resource_estimator_version: NonEmptyStr = Field(
        title="Resource Estimator Version",
        description="Version identifier of the resource estimator.",
    )
    execution_env: ScalarMap = Field(
        default_factory=dict,
        title="Semantic Execution Environment",
        description="Device/precision factors included only when numerically relevant.",
    )
    inputs: tuple[NodeInputBinding, ...] = Field(
        default=(),
        title="Input Bindings",
        description="Canonically ordered input bindings sorted by input_port_id.",
    )
    deterministic: bool = Field(
        title="Deterministic",
        description="Whether identical inputs produce deterministic outputs.",
    )
    output_signature: JsonObject = Field(
        default_factory=dict,
        title="Output Semantic Signature",
        description="Declarative semantic signature of node outputs.",
    )

    @field_validator("inputs")
    @classmethod
    def _sort_and_check_unique_inputs(
        cls, value: tuple[NodeInputBinding, ...]
    ) -> tuple[NodeInputBinding, ...]:
        """Сортирует входные привязки по input_port_id и запрещает дубликаты."""
        port_ids = [item.input_port_id for item in value]
        if len(port_ids) != len(set(port_ids)):
            raise ValueError("Дублирующийся input_port_id в NodeHashInput.inputs")
        return tuple(sorted(value, key=lambda item: item.input_port_id))


class GraphHashNodeEntry(ContractModel):
    """Семантическая запись листовой ноды в GraphHashInput (без title и Layout)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Semantic leaf node entry in GraphHashInput without title or Layout."
            )
        }
    )

    node_id: UuidStr = Field(
        title="Node ID",
        description="Stable leaf node UUID.",
    )
    node_hash: Sha256Hex = Field(
        title="Node Hash",
        description="Canonical node_hash of this leaf node.",
    )
    placement: PlacementHint | None = Field(
        default=None,
        title="Placement",
        description="Optional compute placement hint.",
    )


class GraphHashGroupEntry(ContractModel):
    """Семантическая запись группы в GraphHashInput (без title и Layout)."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Semantic group entry in GraphHashInput without title or Layout."
            )
        }
    )

    group_id: UuidStr = Field(
        title="Group ID",
        description="Stable group UUID.",
    )
    nodes: tuple[GraphHashNodeEntry, ...] = Field(
        default=(),
        title="SubGraph Nodes",
        description="Canonically sorted leaf nodes inside the group.",
    )
    edges: tuple[Edge, ...] = Field(
        default=(),
        title="SubGraph Edges",
        description="Canonically sorted internal edges.",
    )
    inputs: tuple[GroupInputExposure, ...] = Field(
        default=(),
        title="Input Exposures",
        description="Canonically sorted group input exposures.",
    )
    outputs: tuple[GroupOutputExposure, ...] = Field(
        default=(),
        title="Output Exposures",
        description="Canonically sorted group output exposures.",
    )


class GraphHashInput(ContractModel):
    """Версионированная семантическая проекция WorkGraph для graph_hash."""

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Versioned semantic WorkGraph projection used to compute graph_hash."
            )
        }
    )

    hash_algorithm: Literal["sha256+rfc8785+v1"] = Field(
        default=HASH_ALGORITHM,
        title="Hash Algorithm",
        description="Versioned canonical hashing algorithm identifier.",
    )
    nodes: tuple[GraphHashNodeEntry, ...] = Field(
        default=(),
        title="Root Nodes",
        description="Canonically sorted root-level leaf nodes.",
    )
    groups: tuple[GraphHashGroupEntry, ...] = Field(
        default=(),
        title="Groups",
        description="Canonically sorted root-level groups.",
    )
    edges: tuple[Edge, ...] = Field(
        default=(),
        title="Root Edges",
        description="Canonically sorted root-level edges.",
    )


@dataclass(frozen=True, slots=True)
class ExpandedLeafNode:
    """Листовая нода после раскрытия групп с путём lineage."""

    node: NodeInstance
    group_id: str | None

    @property
    def node_path(self) -> str:
        """Логический путь ноды (`group_id/node_id` или `node_id`)."""
        if self.group_id is None:
            return self.node.node_id
        return f"{self.group_id}/{self.node.node_id}"


@dataclass(frozen=True, slots=True)
class ExpandedGraph:
    """Раскрытый до листовых нод DAG в детерминированном топологическом порядке."""

    leaves: Mapping[str, ExpandedLeafNode]
    edges: tuple[Edge, ...]
    topological_order: tuple[str, ...]


def _edge_sort_key(edge: Edge) -> tuple[str, str, str, str]:
    """Канонический ключ сортировки ребра графа."""
    return (
        edge.source.node_id,
        edge.source.port_id,
        edge.target.node_id,
        edge.target.port_id,
    )


def _endpoint_sort_key(endpoint: Endpoint) -> tuple[str, str]:
    """Канонический ключ сортировки конечной точки ребра."""
    return (endpoint.node_id, endpoint.port_id)


def _build_group_port_maps(
    group: GroupSpec,
    group_node_ids: set[str],
) -> tuple[dict[str, tuple[Endpoint, ...]], dict[str, Endpoint]]:
    """Проверяет уникальность портов и принадлежность endpoints данной группе."""
    in_map: dict[str, tuple[Endpoint, ...]] = {}
    for inp in group.inputs:
        if inp.group_port_id in in_map:
            raise ValueError(
                f"Дублирующийся входной порт группы {group.group_id}: "
                f"{inp.group_port_id!r}"
            )
        for target in inp.targets:
            if target.node_id not in group_node_ids:
                raise ValueError(
                    f"Exposure {inp.group_port_id!r} ссылается на ноду вне группы "
                    f"{group.group_id}: {target.node_id}"
                )
        in_map[inp.group_port_id] = inp.targets

    out_map: dict[str, Endpoint] = {}
    for out in group.outputs:
        if out.group_port_id in out_map:
            raise ValueError(
                f"Дублирующийся выходной порт группы {group.group_id}: "
                f"{out.group_port_id!r}"
            )
        if out.source.node_id not in group_node_ids:
            raise ValueError(
                f"Exposure {out.group_port_id!r} ссылается на ноду вне группы "
                f"{group.group_id}: {out.source.node_id}"
            )
        out_map[out.group_port_id] = out.source
    return in_map, out_map


def _validate_group_edges(group: GroupSpec, group_node_ids: set[str]) -> None:
    """Проверяет, что внутренние рёбра группы не выходят за её пределы."""
    for edge in group.subgraph.edges:
        if (
            edge.source.node_id not in group_node_ids
            or edge.target.node_id not in group_node_ids
        ):
            raise ValueError(
                f"Внутреннее ребро группы {group.group_id} пересекает её границу: "
                f"{edge.source.node_id} -> {edge.target.node_id}"
            )


def _resolve_root_edge(
    edge: Edge,
    root_node_ids: set[str],
    group_in_maps: Mapping[str, Mapping[str, tuple[Endpoint, ...]]],
    group_out_maps: Mapping[str, Mapping[str, Endpoint]],
) -> list[Edge]:
    """Раскрывает корневое ребро через exposures, запрещая прямые cross-level связи."""
    source_ep = edge.source
    if source_ep.node_id in group_out_maps:
        out_map = group_out_maps[source_ep.node_id]
        if source_ep.port_id not in out_map:
            raise ValueError(
                f"Неизвестный выходной порт группы {source_ep.node_id}: "
                f"{source_ep.port_id!r}"
            )
        source_ep = out_map[source_ep.port_id]
    elif source_ep.node_id not in root_node_ids:
        raise ValueError(
            f"Корневое ребро ссылается на не-корневой источник: {source_ep.node_id}"
        )

    target_ep = edge.target
    if target_ep.node_id in group_in_maps:
        in_map = group_in_maps[target_ep.node_id]
        if target_ep.port_id not in in_map:
            raise ValueError(
                f"Неизвестный входной порт группы {target_ep.node_id}: "
                f"{target_ep.port_id!r}"
            )
        return [Edge(source=source_ep, target=t) for t in in_map[target_ep.port_id]]
    if target_ep.node_id not in root_node_ids:
        raise ValueError(
            f"Корневое ребро ссылается на не-корневую цель: {target_ep.node_id}"
        )

    return [Edge(source=source_ep, target=target_ep)]


def _topological_sort(
    node_ids: Sequence[str],
    edges: Sequence[Edge],
) -> tuple[str, ...]:
    """Детерминированная топологическая сортировка (алгоритм Кана + min-heap)."""
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for edge in edges:
        src = edge.source.node_id
        dst = edge.target.node_id
        if src not in in_degree or dst not in in_degree:
            raise ValueError(f"Ребро ссылается на неизвестную ноду: {src} -> {dst}")
        adj[src].append(dst)
        in_degree[dst] += 1

    ready = [nid for nid, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready)
    order: list[str] = []

    while ready:
        current = heapq.heappop(ready)
        order.append(current)
        for neighbor in adj[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                heapq.heappush(ready, neighbor)

    if len(order) != len(in_degree):
        cycle_nodes = tuple(sorted(nid for nid, deg in in_degree.items() if deg > 0))
        raise GraphCycleError(
            "Обнаружен цикл в раскрытом графе обработки",
            node_ids=cycle_nodes,
        )
    return tuple(order)


def _register_leaf(
    leaves: dict[str, ExpandedLeafNode],
    node: NodeInstance,
    group_id: str | None,
) -> None:
    """Добавляет листовую ноду с проверкой глобальной уникальности node_id."""
    if node.node_id in leaves:
        raise ValueError(f"Дублирующийся node_id в WorkGraph: {node.node_id}")
    leaves[node.node_id] = ExpandedLeafNode(node=node, group_id=group_id)


def expand_work_graph(graph: WorkGraph) -> ExpandedGraph:
    """Раскрывает GroupSpec до листового DAG, проверяя границы, ID и циклы."""
    leaves: dict[str, ExpandedLeafNode] = {}
    root_node_ids: set[str] = set()
    group_in_maps: dict[str, dict[str, tuple[Endpoint, ...]]] = {}
    group_out_maps: dict[str, dict[str, Endpoint]] = {}
    leaf_edges: list[Edge] = []

    for node in graph.nodes:
        _register_leaf(leaves, node, None)
        root_node_ids.add(node.node_id)

    for group in graph.groups:
        if group.group_id in group_in_maps or group.group_id in leaves:
            raise ValueError(f"Коллизия или дубликат group_id: {group.group_id}")
        group_node_ids: set[str] = set()
        for inner in group.subgraph.nodes:
            if inner.node_id == group.group_id:
                raise ValueError(f"Коллизия node_id и group_id: {inner.node_id}")
            _register_leaf(leaves, inner, group.group_id)
            group_node_ids.add(inner.node_id)
        _validate_group_edges(group, group_node_ids)
        in_map, out_map = _build_group_port_maps(group, group_node_ids)
        group_in_maps[group.group_id] = in_map
        group_out_maps[group.group_id] = out_map
        leaf_edges.extend(group.subgraph.edges)

    for edge in graph.edges:
        leaf_edges.extend(
            _resolve_root_edge(edge, root_node_ids, group_in_maps, group_out_maps)
        )

    sorted_edges = tuple(sorted(leaf_edges, key=_edge_sort_key))
    topo = _topological_sort(list(leaves), sorted_edges)
    return ExpandedGraph(leaves=leaves, edges=sorted_edges, topological_order=topo)


def _sha256_canonical(value: object) -> str:
    """Вычисляет SHA-256 hex digest от RFC 8785 canonical_json."""
    return hashlib.sha256(canonical_json(value)).hexdigest()


def compute_node_hash(hash_input: NodeHashInput) -> str:
    """Вычисляет канонический node_hash по алгоритму sha256+rfc8785+v1."""
    return _sha256_canonical(hash_input)


def _build_group_hash_entry(
    group: GroupSpec,
    node_hashes: Mapping[str, str],
) -> GraphHashGroupEntry:
    """Строит канонически отсортированную семантическую проекцию группы."""
    group_nodes = tuple(
        GraphHashNodeEntry(
            node_id=n.node_id,
            node_hash=node_hashes[n.node_id],
            placement=n.placement,
        )
        for n in sorted(group.subgraph.nodes, key=lambda item: item.node_id)
    )
    group_edges = tuple(sorted(group.subgraph.edges, key=_edge_sort_key))
    group_inputs = tuple(
        GroupInputExposure(
            group_port_id=exp.group_port_id,
            targets=tuple(sorted(exp.targets, key=_endpoint_sort_key)),
        )
        for exp in sorted(group.inputs, key=lambda item: item.group_port_id)
    )
    group_outputs = tuple(sorted(group.outputs, key=lambda item: item.group_port_id))
    return GraphHashGroupEntry(
        group_id=group.group_id,
        nodes=group_nodes,
        edges=group_edges,
        inputs=group_inputs,
        outputs=group_outputs,
    )


def build_graph_hash_input(
    graph: WorkGraph,
    node_hashes: Mapping[str, str],
) -> GraphHashInput:
    """Формирует каноническую проекцию GraphHashInput с проверкой ацикличности."""
    expanded = expand_work_graph(graph)
    missing = sorted(set(expanded.leaves) - set(node_hashes))
    if missing:
        raise KeyError(f"Отсутствуют node_hash для нод: {', '.join(missing)}")

    root_nodes = tuple(
        GraphHashNodeEntry(
            node_id=n.node_id,
            node_hash=node_hashes[n.node_id],
            placement=n.placement,
        )
        for n in sorted(graph.nodes, key=lambda item: item.node_id)
    )
    groups = tuple(
        _build_group_hash_entry(g, node_hashes)
        for g in sorted(graph.groups, key=lambda item: item.group_id)
    )
    root_edges = tuple(sorted(graph.edges, key=_edge_sort_key))
    return GraphHashInput(nodes=root_nodes, groups=groups, edges=root_edges)


def compute_graph_hash(
    graph: WorkGraph,
    node_hashes: Mapping[str, str],
) -> str:
    """Вычисляет канонический graph_hash по алгоритму sha256+rfc8785+v1."""
    return _sha256_canonical(build_graph_hash_input(graph, node_hashes))


def compute_spec_digest(spec: ExecutionSpec) -> str:
    """Вычисляет канонический SHA-256 digest тела ExecutionSpec."""
    return _sha256_canonical(spec)


# --- Расчёт implementation_digest исходников ноды и numeric_deps --------------


_PEP503_SEP_RE = re.compile(r"[-_.]+")


def _normalize_pkg_name(name: str) -> str:
    """Нормализует имя Python-пакета по PEP 503."""
    return _PEP503_SEP_RE.sub("-", name).lower()


def _resolve_import_from(
    node: ast.ImportFrom,
    source_path: Path,
    repo_root: Path,
) -> list[str]:
    """Извлекает кандидаты имён модулей из абсолютного или относительного ImportFrom."""
    if node.level > 0:
        rel_parts = source_path.relative_to(repo_root).parent.parts
        up = node.level - 1
        if up > len(rel_parts):
            return []
        base_parts = rel_parts[: len(rel_parts) - up] if up else rel_parts
        prefix = ".".join(base_parts)
        base = (
            f"{prefix}.{node.module}"
            if prefix and node.module
            else (node.module or prefix)
        )
    else:
        base = node.module or ""

    if not base:
        return []
    candidates = [base]
    for alias in node.names:
        if alias.name != "*":
            candidates.append(f"{base}.{alias.name}")
    return candidates


def _extract_imported_modules(source_path: Path, repo_root: Path) -> list[str]:
    """Извлекает кандидаты импортируемых модулей из Python-файла (PEP 420)."""
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.extend(_resolve_import_from(node, source_path, repo_root))
    return modules


def _resolve_module_file(module_name: str, repo_root: Path) -> Path | None:
    """Находит .py файл модуля строго внутри repo_root (без __init__.py)."""
    candidate = repo_root.joinpath(*module_name.split(".")).with_suffix(".py").resolve()
    if not candidate.is_relative_to(repo_root):
        return None
    return candidate if candidate.is_file() else None


def collect_transitive_module_files(
    entry_file: Path,
    repo_root: Path,
    allowed_roots: tuple[str, ...] = ("proc", "work"),
) -> tuple[Path, ...]:
    """Собирает исходник ноды и транзитивные импорты из /proc и /work."""
    root = repo_root.resolve()
    entry = entry_file.resolve()
    if not entry.is_file():
        raise FileNotFoundError(f"Исходный файл ноды не найден: {entry}")
    if not entry.is_relative_to(root):
        raise ValueError(f"Исходный файл {entry} находится вне корня {root}")

    visited: set[Path] = set()
    queue: list[Path] = [entry]

    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)
        for mod in _extract_imported_modules(current, root):
            top = mod.split(".", 1)[0]
            if top not in allowed_roots:
                continue
            target = _resolve_module_file(mod, root)
            if target is not None and target not in visited:
                queue.append(target)

    return tuple(sorted(visited, key=lambda p: p.relative_to(root).as_posix()))


def read_lock_package_versions(
    lock_path: Path,
    package_names: Sequence[str],
) -> dict[str, str]:
    """Читает точные версии выбранных пакетов numeric_deps из uv.lock (PEP 503)."""
    data = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    wanted = {_normalize_pkg_name(name) for name in package_names}
    found: dict[str, set[str]] = {}
    for pkg in data.get("package", []):
        if not isinstance(pkg, dict):
            continue
        name = _normalize_pkg_name(str(pkg.get("name", "")))
        if name in wanted and "version" in pkg:
            found.setdefault(name, set()).add(str(pkg["version"]))

    missing = sorted(wanted - set(found))
    if missing:
        raise KeyError(f"Пакеты не найдены в uv.lock: {', '.join(missing)}")
    return {k: ",".join(sorted(found[k])) for k in sorted(found)}


def compute_implementation_digest(
    source_files: Sequence[Path],
    numeric_dep_versions: Mapping[str, str],
    *,
    repo_root: Path | None = None,
    worker_image_digest: str | None = None,
) -> str:
    """Вычисляет детерминированный SHA-256 digest реализации ноды (CRLF → LF)."""
    root = repo_root.resolve() if repo_root is not None else None
    file_hashes: dict[str, str] = {}
    for path in source_files:
        resolved = path.resolve()
        key = (
            resolved.relative_to(root).as_posix() if root is not None else resolved.name
        )
        normalized = resolved.read_bytes().replace(b"\r\n", b"\n")
        file_hashes[key] = hashlib.sha256(normalized).hexdigest()

    payload: dict[str, object] = {
        "files": dict(sorted(file_hashes.items())),
        "numeric_deps": dict(sorted(numeric_dep_versions.items())),
    }
    if worker_image_digest is not None:
        payload["worker_image_digest"] = worker_image_digest
    return _sha256_canonical(payload)
