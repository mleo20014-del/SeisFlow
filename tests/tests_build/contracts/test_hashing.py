"""Контрактные и модульные тесты node_hash, graph_hash и раскрытия групп."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.contracts.dataset import DatasetRef
from core.contracts.execution import (
    ExecutionSpec,
    ManagerConfigSnapshot,
    ManagerLimits,
    ManagerParallelism,
    ServiceClass,
)
from core.contracts.graph import (
    Edge,
    Endpoint,
    GroupInputExposure,
    GroupOutputExposure,
    GroupSpec,
    NodeInstance,
    PlacementHint,
    SubGraph,
    WorkGraph,
)
from core.contracts.hashing import (
    HASH_ALGORITHM,
    ExternalInputBinding,
    GraphCycleError,
    NodeHashInput,
    UpstreamInputBinding,
    collect_transitive_module_files,
    compute_graph_hash,
    compute_implementation_digest,
    compute_node_hash,
    compute_spec_digest,
    expand_work_graph,
    read_lock_package_versions,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "hash_vectors.json"

IMPL_IN = "1" * 64
IMPL_BP = "2" * 64
IMPL_OUT = "3" * 64

NID_IN = "01940000-0000-7000-8000-000000000001"
NID_BP = "01940000-0000-7000-8000-000000000002"
NID_OUT = "01940000-0000-7000-8000-000000000003"
GID_1 = "01940000-0000-7000-8000-000000000010"
GID_2 = "01940000-0000-7000-8000-000000000020"


def _load_golden() -> dict[str, dict[str, str]]:
    """Загружает эталонные хеши node_hash и graph_hash."""
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def _golden_node_inputs() -> tuple[
    NodeHashInput, NodeHashInput, NodeHashInput, NodeHashInput
]:
    """Строит эталонные NodeHashInput, соответствующие hash_vectors.json."""
    in_input = NodeHashInput(
        node_type="IN",
        node_schema_version="0.1",
        params={"dataset_id": "ds-synth-01"},
        implementation_version="0.1.0",
        implementation_digest=IMPL_IN,
        resource_estimator_version="0.1",
        execution_env={},
        inputs=(
            ExternalInputBinding(
                input_port_id="source",
                snapshot_id="snap-golden-001",
                group_path="/main/ds-synth-01/job-0/out",
                variable="amplitude",
            ),
        ),
        deterministic=True,
        output_signature={"variable": "amplitude", "dtype": "float32"},
    )
    h_in = compute_node_hash(in_input)

    bp_cpu = NodeHashInput(
        node_type="BPFILTER",
        node_schema_version="0.1",
        params={"f_high": 60.0, "f_low": 10.0, "order": 4},
        implementation_version="0.1.0",
        implementation_digest=IMPL_BP,
        resource_estimator_version="0.1",
        execution_env={},
        inputs=(
            UpstreamInputBinding(
                input_port_id="in",
                source_output_port="out",
                source_node_hash=h_in,
            ),
        ),
        deterministic=True,
        output_signature={"preserves_geometry": True},
    )
    bp_gpu = bp_cpu.model_copy(update={"execution_env": {"device": "gpu"}})

    h_bp = compute_node_hash(bp_cpu)
    out_input = NodeHashInput(
        node_type="OUT",
        node_schema_version="0.1",
        params={"name": "filtered"},
        implementation_version="0.1.0",
        implementation_digest=IMPL_OUT,
        resource_estimator_version="0.1",
        execution_env={},
        inputs=(
            UpstreamInputBinding(
                input_port_id="in",
                source_output_port="out",
                source_node_hash=h_bp,
            ),
        ),
        deterministic=True,
        output_signature={"materialized": True},
    )
    return in_input, bp_cpu, bp_gpu, out_input


def _golden_graphs() -> tuple[WorkGraph, WorkGraph]:
    """Строит эталонные плоский и групповой графы из hash_vectors.json."""
    flat = WorkGraph(
        branch_id="main",
        graph_id="g-flat",
        nodes=(
            NodeInstance(
                node_id=NID_IN,
                node_type="IN",
                node_schema_version="0.1",
                params={"dataset_id": "ds-synth-01"},
                title="Input",
            ),
            NodeInstance(
                node_id=NID_BP,
                node_type="BPFILTER",
                node_schema_version="0.1",
                params={"f_low": 10.0, "f_high": 60.0},
                placement=PlacementHint(cluster="local", device="cpu"),
                title="Filter",
            ),
            NodeInstance(
                node_id=NID_OUT,
                node_type="OUT",
                node_schema_version="0.1",
                params={"name": "filtered"},
                title="Output",
            ),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=NID_IN, port_id="out"),
                target=Endpoint(node_id=NID_BP, port_id="in"),
            ),
            Edge(
                source=Endpoint(node_id=NID_BP, port_id="out"),
                target=Endpoint(node_id=NID_OUT, port_id="in"),
            ),
        ),
    )

    grouped = WorkGraph(
        branch_id="main",
        graph_id="g-grouped",
        nodes=(
            NodeInstance(
                node_id=NID_IN,
                node_type="IN",
                node_schema_version="0.1",
                params={"dataset_id": "ds-synth-01"},
            ),
        ),
        groups=(
            GroupSpec(
                group_id=GID_1,
                title="Processing",
                subgraph=SubGraph(
                    nodes=(
                        NodeInstance(
                            node_id=NID_BP,
                            node_type="BPFILTER",
                            node_schema_version="0.1",
                            params={"f_low": 10.0, "f_high": 60.0},
                            placement=PlacementHint(cluster="local", device="cpu"),
                        ),
                        NodeInstance(
                            node_id=NID_OUT,
                            node_type="OUT",
                            node_schema_version="0.1",
                            params={"name": "filtered"},
                        ),
                    ),
                    edges=(
                        Edge(
                            source=Endpoint(node_id=NID_BP, port_id="out"),
                            target=Endpoint(node_id=NID_OUT, port_id="in"),
                        ),
                    ),
                ),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(
                            Endpoint(node_id=NID_BP, port_id="in"),
                            Endpoint(node_id=NID_OUT, port_id="aux"),
                        ),
                    ),
                ),
                outputs=(
                    GroupOutputExposure(
                        group_port_id="g_out",
                        source=Endpoint(node_id=NID_OUT, port_id="out"),
                    ),
                ),
            ),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=NID_IN, port_id="out"),
                target=Endpoint(node_id=GID_1, port_id="g_in"),
            ),
        ),
    )
    return flat, grouped


@pytest.mark.contract
def test_golden_node_and_graph_hashes_match() -> None:
    """node_hash и graph_hash побайтно совпадают с golden vectors на всех ОС."""
    golden = _load_golden()
    assert golden["hash_algorithm"] == HASH_ALGORITHM
    in_in, bp_cpu, bp_gpu, out_in = _golden_node_inputs()

    h_in = compute_node_hash(in_in)
    h_bp_cpu = compute_node_hash(bp_cpu)
    h_bp_gpu = compute_node_hash(bp_gpu)
    h_out = compute_node_hash(out_in)

    assert h_in == golden["node_hashes"]["in_external"]
    assert h_bp_cpu == golden["node_hashes"]["bpfilter_device_insensitive"]
    assert h_bp_gpu == golden["node_hashes"]["bpfilter_device_sensitive_gpu"]
    assert h_out == golden["node_hashes"]["out_downstream"]
    assert h_bp_cpu != h_bp_gpu

    flat, grouped = _golden_graphs()
    node_hashes = {NID_IN: h_in, NID_BP: h_bp_cpu, NID_OUT: h_out}
    assert (
        compute_graph_hash(flat, node_hashes) == golden["graph_hashes"]["flat_pipeline"]
    )
    assert (
        compute_graph_hash(grouped, node_hashes)
        == golden["graph_hashes"]["grouped_fanout_pipeline"]
    )


@pytest.mark.contract
def test_graph_hash_invariant_to_order_title_and_branch() -> None:
    """Перестановка узлов/рёбер/targets, title и branch_id не меняют graph_hash."""
    in_in, bp_cpu, _, out_in = _golden_node_inputs()
    node_hashes = {
        NID_IN: compute_node_hash(in_in),
        NID_BP: compute_node_hash(bp_cpu),
        NID_OUT: compute_node_hash(out_in),
    }
    _, grouped = _golden_graphs()
    original = compute_graph_hash(grouped, node_hashes)

    grp = grouped.groups[0]
    reordered = WorkGraph(
        branch_id="user-experiment",
        graph_id="different-graph-id",
        nodes=grouped.nodes,
        groups=(
            GroupSpec(
                group_id=grp.group_id,
                title="Новое название группы",
                subgraph=SubGraph(
                    nodes=tuple(
                        n.model_copy(update={"title": "Другая подпись"})
                        for n in reversed(grp.subgraph.nodes)
                    ),
                    edges=grp.subgraph.edges,
                ),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=tuple(reversed(grp.inputs[0].targets)),
                    ),
                ),
                outputs=grp.outputs,
            ),
        ),
        edges=grouped.edges,
    )
    assert compute_graph_hash(reordered, node_hashes) == original

    # Перестановка множественных корневых нод, групп, корневых и внутренних рёбер.
    nid_4 = "01940000-0000-7000-8000-000000000004"
    nid_5 = "01940000-0000-7000-8000-000000000005"
    multi_hashes = {
        NID_IN: node_hashes[NID_IN],
        NID_BP: node_hashes[NID_BP],
        NID_OUT: node_hashes[NID_OUT],
        nid_4: node_hashes[NID_IN],
        nid_5: node_hashes[NID_OUT],
    }
    n_root_1 = NodeInstance(node_id=NID_IN, node_type="IN", node_schema_version="0.1")
    n_root_2 = NodeInstance(node_id=nid_4, node_type="IN", node_schema_version="0.1")
    g_a = GroupSpec(
        group_id=GID_1,
        subgraph=SubGraph(
            nodes=(
                NodeInstance(
                    node_id=NID_BP, node_type="BPFILTER", node_schema_version="0.1"
                ),
                NodeInstance(
                    node_id=NID_OUT, node_type="OUT", node_schema_version="0.1"
                ),
            ),
            edges=(
                Edge(
                    source=Endpoint(node_id=NID_BP, port_id="out"),
                    target=Endpoint(node_id=NID_OUT, port_id="in"),
                ),
                Edge(
                    source=Endpoint(node_id=NID_BP, port_id="aux"),
                    target=Endpoint(node_id=NID_OUT, port_id="aux"),
                ),
            ),
        ),
        inputs=(
            GroupInputExposure(
                group_port_id="in",
                targets=(Endpoint(node_id=NID_BP, port_id="in"),),
            ),
        ),
    )
    g_b = GroupSpec(
        group_id=GID_2,
        subgraph=SubGraph(
            nodes=(
                NodeInstance(node_id=nid_5, node_type="OUT", node_schema_version="0.1"),
            ),
        ),
        inputs=(
            GroupInputExposure(
                group_port_id="in",
                targets=(Endpoint(node_id=nid_5, port_id="in"),),
            ),
        ),
    )
    e_1 = Edge(
        source=Endpoint(node_id=NID_IN, port_id="out"),
        target=Endpoint(node_id=GID_1, port_id="in"),
    )
    e_2 = Edge(
        source=Endpoint(node_id=nid_4, port_id="out"),
        target=Endpoint(node_id=GID_2, port_id="in"),
    )
    multi_a = WorkGraph(
        branch_id="main",
        graph_id="g-multi",
        nodes=(n_root_1, n_root_2),
        groups=(g_a, g_b),
        edges=(e_1, e_2),
    )
    g_a_rev = g_a.model_copy(
        update={
            "subgraph": SubGraph(
                nodes=tuple(reversed(g_a.subgraph.nodes)),
                edges=tuple(reversed(g_a.subgraph.edges)),
            )
        }
    )
    multi_b = WorkGraph(
        branch_id="main",
        graph_id="g-multi",
        nodes=(n_root_2, n_root_1),
        groups=(g_b, g_a_rev),
        edges=(e_2, e_1),
    )
    h_multi = compute_graph_hash(multi_a, multi_hashes)
    assert compute_graph_hash(multi_b, multi_hashes) == h_multi

    # Изменение placement или удаление ребра меняет graph_hash.
    n_root_1_gpu = n_root_1.model_copy(
        update={"placement": PlacementHint(cluster="local", device="gpu")}
    )
    assert (
        compute_graph_hash(
            multi_a.model_copy(update={"nodes": (n_root_1_gpu, n_root_2)}), multi_hashes
        )
        != h_multi
    )
    assert (
        compute_graph_hash(multi_a.model_copy(update={"edges": (e_1,)}), multi_hashes)
        != h_multi
    )


@pytest.mark.contract
def test_node_hash_sensitivity_and_algorithm_guard() -> None:
    """node_hash меняется от params, digest, worker_image; алгоритм валидируется."""
    _, bp_cpu, _, _ = _golden_node_inputs()
    base_hash = compute_node_hash(bp_cpu)

    # Перестановка ключей params не меняет хеш.
    reordered_params = bp_cpu.model_copy(
        update={"params": {"order": 4, "f_low": 10.0, "f_high": 60.0}}
    )
    assert compute_node_hash(reordered_params) == base_hash

    # Изменение params, implementation_digest или worker_image_digest меняет хеш.
    assert (
        compute_node_hash(
            bp_cpu.model_copy(
                update={"params": {"f_low": 12.0, "f_high": 60.0, "order": 4}}
            )
        )
        != base_hash
    )
    assert (
        compute_node_hash(bp_cpu.model_copy(update={"implementation_digest": "f" * 64}))
        != base_hash
    )
    assert (
        compute_node_hash(bp_cpu.model_copy(update={"worker_image_digest": "e" * 64}))
        != base_hash
    )

    # Несовпадение hash_algorithm отклоняется.
    with pytest.raises(ValidationError):
        NodeHashInput.model_validate(
            {**bp_cpu.model_dump(), "hash_algorithm": "sha256+rfc8785+v2"}
        )

    # Дубликат input_port_id отклоняется.
    dup = bp_cpu.inputs[0]
    with pytest.raises(ValidationError):
        NodeHashInput.model_validate({**bp_cpu.model_dump(), "inputs": [dup, dup]})

    assert HASH_ALGORITHM == "sha256+rfc8785+v1"


@pytest.mark.contract
def test_compute_spec_digest_is_deterministic() -> None:
    """compute_spec_digest стабилен и чувствителен к полям ExecutionSpec."""
    flat, _ = _golden_graphs()
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)
    spec = ExecutionSpec(
        job_id="01940000-0000-7000-8000-000000000100",
        attempt=1,
        command_id="01940000-0000-7000-8000-000000000101",
        correlation_id="corr-1",
        project_id="proj-1",
        branch_id="main",
        graph_id="g-flat",
        graph_revision=1,
        graph_hash="a" * 64,
        graph=flat,
        selected_outputs=(Endpoint(node_id=NID_OUT, port_id="out"),),
        pinned_inputs=(
            DatasetRef(
                dataset_id="ds-1",
                location="local",
                repo_uri="file:///data/demo.icechunk",
                snapshot_id="snap-1",
                group_path="/main/ds-1/j0/out",
                mdio_template="seismic_3d",
                variable="amplitude",
                shape=(10, 10, 100),
                chunks=(10, 10, 100),
                dtype="float32",
            ),
        ),
        manager_config_revision="m1",
        manager_config=ManagerConfigSnapshot(
            service_class=ServiceClass.HIGH,
            limits=ManagerLimits(memory_per_worker_bytes=1024**3, n_workers=2),
            parallelism=ManagerParallelism(
                max_concurrent_segments=1, max_concurrent_jobs=1
            ),
        ),
        registry_revision="r1",
        created_at=now,
    )
    digest1 = compute_spec_digest(spec)
    digest2 = compute_spec_digest(
        ExecutionSpec.model_validate_json(spec.model_dump_json())
    )
    assert digest1 == digest2
    assert len(digest1) == 64
    assert compute_spec_digest(spec.model_copy(update={"attempt": 2})) != digest1


@pytest.mark.unit
def test_expand_work_graph_fanout_and_cross_group_cycle() -> None:
    """expand_work_graph раскрывает fan-out групп и ловит кросс-групповой цикл."""
    _, grouped = _golden_graphs()
    expanded = expand_work_graph(grouped)
    assert expanded.topological_order == (NID_IN, NID_BP, NID_OUT)
    assert expanded.leaves[NID_BP].node_path == f"{GID_1}/{NID_BP}"
    assert len(expanded.edges) == 3

    # Кросс-групповой цикл: G1.g_out -> G2.g_in -> G2.g_out -> G1.g_in.
    cyclic = WorkGraph(
        branch_id="main",
        graph_id="g-cycle",
        groups=(
            GroupSpec(
                group_id=GID_1,
                subgraph=SubGraph(
                    nodes=(
                        NodeInstance(
                            node_id=NID_IN,
                            node_type="BPFILTER",
                            node_schema_version="0.1",
                        ),
                    ),
                ),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=NID_IN, port_id="in"),),
                    ),
                ),
                outputs=(
                    GroupOutputExposure(
                        group_port_id="g_out",
                        source=Endpoint(node_id=NID_IN, port_id="out"),
                    ),
                ),
            ),
            GroupSpec(
                group_id=GID_2,
                subgraph=SubGraph(
                    nodes=(
                        NodeInstance(
                            node_id=NID_BP,
                            node_type="BPFILTER",
                            node_schema_version="0.1",
                        ),
                    ),
                ),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=NID_BP, port_id="in"),),
                    ),
                ),
                outputs=(
                    GroupOutputExposure(
                        group_port_id="g_out",
                        source=Endpoint(node_id=NID_BP, port_id="out"),
                    ),
                ),
            ),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=GID_1, port_id="g_out"),
                target=Endpoint(node_id=GID_2, port_id="g_in"),
            ),
            Edge(
                source=Endpoint(node_id=GID_2, port_id="g_out"),
                target=Endpoint(node_id=GID_1, port_id="g_in"),
            ),
        ),
    )
    with pytest.raises(GraphCycleError) as exc_info:
        expand_work_graph(cyclic)
    assert exc_info.value.error_code == "GRAPH_CYCLE"
    assert set(exc_info.value.node_ids) == {NID_IN, NID_BP}

    # Прямой цикл на корневом уровне и самопетля.
    direct_cycle = WorkGraph(
        branch_id="main",
        graph_id="g-direct-cycle",
        nodes=(
            NodeInstance(node_id=NID_IN, node_type="MATH", node_schema_version="0.1"),
            NodeInstance(node_id=NID_BP, node_type="MATH", node_schema_version="0.1"),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=NID_IN, port_id="out"),
                target=Endpoint(node_id=NID_BP, port_id="in"),
            ),
            Edge(
                source=Endpoint(node_id=NID_BP, port_id="out"),
                target=Endpoint(node_id=NID_IN, port_id="in"),
            ),
        ),
    )
    with pytest.raises(GraphCycleError) as direct_exc:
        expand_work_graph(direct_cycle)
    assert direct_exc.value.error_code == "GRAPH_CYCLE"

    self_loop = WorkGraph(
        branch_id="main",
        graph_id="g-self-loop",
        nodes=(
            NodeInstance(node_id=NID_IN, node_type="MATH", node_schema_version="0.1"),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=NID_IN, port_id="out"),
                target=Endpoint(node_id=NID_IN, port_id="in"),
            ),
        ),
    )
    with pytest.raises(GraphCycleError):
        expand_work_graph(self_loop)


@pytest.mark.unit
def test_expand_work_graph_rejects_duplicates_and_group_boundary_violations() -> None:
    """expand_work_graph отклоняет дубли ID/портов и cross-level рёбра групп."""
    leaf = NodeInstance(node_id=NID_BP, node_type="BPFILTER", node_schema_version="0.1")
    root = NodeInstance(node_id=NID_IN, node_type="IN", node_schema_version="0.1")

    # Дубликат node_id между корнем и группой.
    dup_node_graph = WorkGraph(
        branch_id="main",
        graph_id="g-dup",
        nodes=(leaf,),
        groups=(GroupSpec(group_id=GID_1, subgraph=SubGraph(nodes=(leaf,))),),
    )
    with pytest.raises(ValueError):
        expand_work_graph(dup_node_graph)

    # Прямое ребро с корня на внутреннюю ноду группы в обход exposure.
    cross_level = WorkGraph(
        branch_id="main",
        graph_id="g-cross",
        nodes=(root,),
        groups=(GroupSpec(group_id=GID_1, subgraph=SubGraph(nodes=(leaf,))),),
        edges=(
            Edge(
                source=Endpoint(node_id=NID_IN, port_id="out"),
                target=Endpoint(node_id=NID_BP, port_id="in"),
            ),
        ),
    )
    with pytest.raises(ValueError):
        expand_work_graph(cross_level)

    # Внутреннее ребро группы, выходящее в корень.
    escaping_internal = WorkGraph(
        branch_id="main",
        graph_id="g-escape",
        nodes=(root,),
        groups=(
            GroupSpec(
                group_id=GID_1,
                subgraph=SubGraph(
                    nodes=(leaf,),
                    edges=(
                        Edge(
                            source=Endpoint(node_id=NID_BP, port_id="out"),
                            target=Endpoint(node_id=NID_IN, port_id="in"),
                        ),
                    ),
                ),
            ),
        ),
    )
    with pytest.raises(ValueError):
        expand_work_graph(escaping_internal)

    # Exposure, ссылающийся на внешнюю ноду, и дублирующийся group_port_id.
    bad_exposure = WorkGraph(
        branch_id="main",
        graph_id="g-bad-exp",
        nodes=(root,),
        groups=(
            GroupSpec(
                group_id=GID_1,
                subgraph=SubGraph(nodes=(leaf,)),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=NID_IN, port_id="in"),),
                    ),
                ),
            ),
        ),
    )
    with pytest.raises(ValueError):
        expand_work_graph(bad_exposure)

    dup_port = WorkGraph(
        branch_id="main",
        graph_id="g-dup-port",
        groups=(
            GroupSpec(
                group_id=GID_1,
                subgraph=SubGraph(nodes=(leaf,)),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=NID_BP, port_id="in"),),
                    ),
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=NID_BP, port_id="in"),),
                    ),
                ),
            ),
        ),
    )
    with pytest.raises(ValueError):
        expand_work_graph(dup_port)


@pytest.mark.unit
def test_implementation_digest_crlf_normalization_and_transitive_imports(
    tmp_path: Path,
) -> None:
    """implementation_digest нормализует CRLF/LF и учитывает транзитивные импорты."""
    proc_dir = tmp_path / "proc" / "bpfilter"
    work_dir = tmp_path / "work" / "runtime"
    proc_dir.mkdir(parents=True)
    work_dir.mkdir(parents=True)

    helper = work_dir / "helpers.py"
    helper.write_bytes(b"def scale(x):\n    return x * 2\n")
    common = proc_dir / "common.py"
    common.write_bytes(b"FACTOR = 3\n")
    entry = proc_dir / "cpu.py"
    entry.write_bytes(
        b"import math\nfrom work.runtime import helpers\nfrom . import common\n\n"
        b"def run(x):\n    return helpers.scale(x) * common.FACTOR\n"
    )

    files = collect_transitive_module_files(entry, tmp_path)
    assert files == (common.resolve(), entry.resolve(), helper.resolve())

    # Несуществующий entry_file не возвращает пустой список молча.
    with pytest.raises(FileNotFoundError):
        collect_transitive_module_files(proc_dir / "missing.py", tmp_path)

    d_lf = compute_implementation_digest(
        files, {"numpy": "2.2.0", "scipy": "1.15.0"}, repo_root=tmp_path
    )
    # Переписываем с Windows CRLF — digest обязан совпасть.
    helper.write_bytes(b"def scale(x):\r\n    return x * 2\r\n")
    d_crlf = compute_implementation_digest(
        files, {"scipy": "1.15.0", "numpy": "2.2.0"}, repo_root=tmp_path
    )
    assert d_lf == d_crlf

    # Изменение версии numeric_deps меняет digest.
    d_dep = compute_implementation_digest(
        files, {"numpy": "2.3.0", "scipy": "1.15.0"}, repo_root=tmp_path
    )
    assert d_dep != d_lf

    # Чтение реального uv.lock: PEP 503 нормализация и агрегация multi-entry torch.
    versions = read_lock_package_versions(
        REPO_ROOT / "uv.lock", ["pydantic", "typing_extensions", "torch"]
    )
    assert "pydantic" in versions and versions["pydantic"]
    assert "typing-extensions" in versions
    assert "," in versions["torch"]
    with pytest.raises(KeyError):
        read_lock_package_versions(REPO_ROOT / "uv.lock", ["nonexistent-pkg-xyz"])
