"""Контрактные тесты семантических хешей node_hash, graph_hash и digest кода."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.contracts.errors import ErrorCode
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
    read_lock_package_versions,
)

pytestmark = pytest.mark.contract

REPO = Path(__file__).resolve().parents[2]
GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "hash_vectors.json"

IMPL_IN, IMPL_BP, IMPL_OUT = "1" * 64, "2" * 64, "3" * 64
NID_IN = "01940000-0000-7000-8000-000000000001"
NID_BP = "01940000-0000-7000-8000-000000000002"
NID_OUT = "01940000-0000-7000-8000-000000000003"
GID_1 = "01940000-0000-7000-8000-000000000010"


def _golden_nodes() -> tuple[
    NodeHashInput, NodeHashInput, NodeHashInput, NodeHashInput
]:
    """Эталонные NodeHashInput для golden/hash_vectors.json."""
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
                input_port_id="in", source_output_port="out", source_node_hash=h_in
            ),
        ),
        deterministic=True,
        output_signature={"preserves_geometry": True},
    )
    bp_gpu = bp_cpu.model_copy(update={"execution_env": {"device": "gpu"}})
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
                source_node_hash=compute_node_hash(bp_cpu),
            ),
        ),
        deterministic=True,
        output_signature={"materialized": True},
    )
    return in_input, bp_cpu, bp_gpu, out_input


def _golden_graphs() -> tuple[WorkGraph, WorkGraph]:
    """Эталонные плоский и групповой графы для golden/hash_vectors.json."""
    n_in = NodeInstance(
        node_id=NID_IN,
        node_type="IN",
        node_schema_version="0.1",
        params={"dataset_id": "ds-synth-01"},
        title="Input",
    )
    n_bp = NodeInstance(
        node_id=NID_BP,
        node_type="BPFILTER",
        node_schema_version="0.1",
        params={"f_low": 10.0, "f_high": 60.0},
        placement=PlacementHint(cluster="local", device="cpu"),
        title="Filter",
    )
    n_out = NodeInstance(
        node_id=NID_OUT,
        node_type="OUT",
        node_schema_version="0.1",
        params={"name": "filtered"},
        title="Output",
    )
    flat = WorkGraph(
        branch_id="main",
        graph_id="g-flat",
        nodes=(n_in, n_bp, n_out),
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
        nodes=(n_in.model_copy(update={"title": ""}),),
        groups=(
            GroupSpec(
                group_id=GID_1,
                title="Processing",
                subgraph=SubGraph(
                    nodes=(
                        n_bp.model_copy(update={"title": ""}),
                        n_out.model_copy(update={"title": ""}),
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


def test_golden_node_and_graph_hashes() -> None:
    """node_hash и graph_hash побайтно совпадают с golden/hash_vectors.json."""
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    assert golden["hash_algorithm"] == HASH_ALGORITHM

    in_in, bp_cpu, bp_gpu, out_in = _golden_nodes()
    h_in, h_bp = compute_node_hash(in_in), compute_node_hash(bp_cpu)
    h_bp_gpu, h_out = compute_node_hash(bp_gpu), compute_node_hash(out_in)
    assert h_in == golden["node_hashes"]["in_external"]
    assert h_bp == golden["node_hashes"]["bpfilter_device_insensitive"]
    assert h_bp_gpu == golden["node_hashes"]["bpfilter_device_sensitive_gpu"]
    assert h_out == golden["node_hashes"]["out_downstream"]

    flat, grouped = _golden_graphs()
    node_hashes = {NID_IN: h_in, NID_BP: h_bp, NID_OUT: h_out}
    assert (
        compute_graph_hash(flat, node_hashes) == golden["graph_hashes"]["flat_pipeline"]
    )
    assert (
        compute_graph_hash(grouped, node_hashes)
        == golden["graph_hashes"]["grouped_fanout_pipeline"]
    )


def test_hash_invariance_and_cycle_detection() -> None:
    """title и порядок нод не меняют graph_hash; цикл даёт GRAPH_CYCLE."""
    in_in, bp_cpu, _, out_in = _golden_nodes()
    hashes = {
        NID_IN: compute_node_hash(in_in),
        NID_BP: compute_node_hash(bp_cpu),
        NID_OUT: compute_node_hash(out_in),
    }
    flat, _ = _golden_graphs()
    reordered = flat.model_copy(
        update={
            "nodes": tuple(
                n.model_copy(update={"title": "Renamed"}) for n in reversed(flat.nodes)
            ),
            "edges": tuple(reversed(flat.edges)),
        }
    )
    assert compute_graph_hash(flat, hashes) == compute_graph_hash(reordered, hashes)

    cyclic = flat.model_copy(
        update={
            "edges": flat.edges
            + (
                Edge(
                    source=Endpoint(node_id=NID_OUT, port_id="out"),
                    target=Endpoint(node_id=NID_IN, port_id="in"),
                ),
            )
        }
    )
    with pytest.raises(GraphCycleError) as exc_info:
        compute_graph_hash(cyclic, hashes)
    assert exc_info.value.error_code is ErrorCode.GRAPH_CYCLE


def test_implementation_digest_tracks_sources_and_lock(tmp_path: Path) -> None:
    """implementation_digest нормализует CRLF→LF и учитывает транзитивные импорты."""
    proc_dir = tmp_path / "proc" / "demo"
    work_dir = tmp_path / "work"
    proc_dir.mkdir(parents=True)
    work_dir.mkdir(parents=True)

    helper = work_dir / "helper.py"
    entry = proc_dir / "cpu.py"
    helper.write_bytes(b"def f(x: int) -> int:\r\n    return x + 1\r\n")
    entry.write_bytes(b"from work.helper import f\r\nVAL = f(1)\r\n")

    files = collect_transitive_module_files(entry, tmp_path)
    assert files == (entry.resolve(), helper.resolve())

    versions = read_lock_package_versions(REPO / "uv.lock", ["numpy", "pylops"])
    assert "numpy" in versions and "pylops" in versions

    d_crlf = compute_implementation_digest(files, versions, repo_root=tmp_path)
    helper.write_bytes(helper.read_bytes().replace(b"\r\n", b"\n"))
    d_lf = compute_implementation_digest(files, versions, repo_root=tmp_path)
    assert d_crlf == d_lf

    helper.write_bytes(b"def f(x: int) -> int:\n    return x + 2\n")
    assert compute_implementation_digest(files, versions, repo_root=tmp_path) != d_lf
