"""Контрактные тесты моделей v0.1, секретов, лимитов и RFC 8785."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from core.contracts.branch import Branch, BranchKind
from core.contracts.canonical import CanonicalizationError, canonical_json
from core.contracts.dataset import DatasetRef, TableInputRef
from core.contracts.descriptor import (
    NodeTypeDescriptor,
    PortDirection,
    PortSpec,
    ResourceConstraints,
)
from core.contracts.envelope import (
    Actor,
    ActorKind,
    AggregateKind,
    CommandAccepted,
    CommandPendingApproval,
    CommandRejected,
    Envelope,
    ErrorPayload,
    MessageKind,
    MessageSource,
)
from core.contracts.errors import ErrorCode
from core.contracts.execution import (
    ExecutionSpec,
    ExecutionSpecDispatchRef,
    JobClass,
    ManagerConfigSnapshot,
    ManagerLimits,
    ManagerParallelism,
    MetricPoint,
    NodeExecutionStatus,
    NodeMetricBatch,
    NodeOutputRef,
    NodeResult,
    ServiceClass,
)
from core.contracts.graph import (
    AddGroupOp,
    AddNodeOp,
    ConnectPortsOp,
    DisconnectPortsOp,
    Edge,
    Endpoint,
    ExposeGroupInputOp,
    ExposeGroupOutputOp,
    GraphPatch,
    GroupInputExposure,
    GroupOutputExposure,
    GroupSpec,
    Layout,
    NodeInstance,
    PlacementHint,
    Position2D,
    RemoveGroupOp,
    RemoveNodeOp,
    SetNodeParamsOp,
    SetPlacementOp,
    SetTitleOp,
    SubGraph,
    UnexposeGroupPortOp,
    WorkGraph,
)
from core.contracts.mandate import ViewerMandate

pytestmark = pytest.mark.contract

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SHA = "a" * 64
U1 = "01940000-0000-7000-8000-000000000001"
U2 = "01940000-0000-7000-8000-000000000002"
U3 = "01940000-0000-7000-8000-000000000003"


def _rt[T: BaseModel](model: T) -> T:
    """Round-trip модели через JSON."""
    return type(model).model_validate_json(model.model_dump_json())


def _sample_dataset() -> DatasetRef:
    """Эталонный DatasetRef."""
    return DatasetRef(
        dataset_id="ds-1",
        location="local",
        repo_uri="file:///data/demo.icechunk",
        snapshot_id="snap-001",
        group_path="/main/ds-1/j1/out",
        mdio_template="seismic_3d",
        variable="amplitude",
        shape=(10, 20, 100),
        chunks=(10, 20, 100),
        dtype="float32",
    )


def test_core_models_round_trip_and_strictness() -> None:
    """Ключевые контракты проходят JSON round-trip, frozen и extra=forbid."""
    actor = Actor(id="matvey", kind=ActorKind.HUMAN)
    branch = Branch(
        branch_id="main", project_id="p1", kind=BranchKind.MAIN, owner_actor=actor
    )
    assert _rt(branch) == branch
    with pytest.raises(ValidationError):
        Branch.model_validate({**branch.model_dump(), "unknown_field": 1})

    node = NodeInstance(
        node_id=U1,
        node_type="BPFILTER",
        node_schema_version="0.1",
        params={"f_low": 10.0, "f_high": 60.0},
    )
    group = GroupSpec(
        group_id=U2,
        subgraph=SubGraph(nodes=(node,)),
        inputs=(
            GroupInputExposure(
                group_port_id="in", targets=(Endpoint(node_id=U1, port_id="in"),)
            ),
        ),
        outputs=(
            GroupOutputExposure(
                group_port_id="out", source=Endpoint(node_id=U1, port_id="out")
            ),
        ),
    )
    graph = WorkGraph(branch_id="main", graph_id="g1", groups=(group,))
    edge = Edge(
        source=Endpoint(node_id=U1, port_id="out"),
        target=Endpoint(node_id=U2, port_id="in"),
    )
    patch = GraphPatch(
        command_id=U1,
        project_id="p1",
        branch_id="main",
        graph_id="g1",
        expected_revision=0,
        operations=(
            AddGroupOp(group=group),
            AddNodeOp(node=node),
            ConnectPortsOp(edge=edge),
            DisconnectPortsOp(edge=edge),
            SetNodeParamsOp(node_id=U1, params={"order": 4}),
            SetTitleOp(target_id=U1, target_kind="node", title="Filter"),
            ExposeGroupInputOp(group_id=U2, exposure=group.inputs[0]),
            ExposeGroupOutputOp(group_id=U2, exposure=group.outputs[0]),
            UnexposeGroupPortOp(group_id=U2, group_port_id="in", direction="input"),
            SetPlacementOp(node_id=U1, placement=PlacementHint(device="gpu")),
            RemoveNodeOp(node_id=U1),
            RemoveGroupOp(group_id=U2),
        ),
    )
    mcfg = ManagerConfigSnapshot(
        limits=ManagerLimits(memory_per_worker_bytes=1024**3, n_workers=2),
        parallelism=ManagerParallelism(
            max_concurrent_segments=1, max_concurrent_jobs=1
        ),
    )
    assert mcfg.service_class is ServiceClass.MEDIUM

    spec = ExecutionSpec(
        job_id=U1,
        attempt=1,
        command_id=U2,
        correlation_id="corr-1",
        project_id="p1",
        branch_id="main",
        graph_id="g1",
        graph_revision=1,
        graph_hash=SHA,
        graph=graph,
        selected_outputs=(Endpoint(node_id=U2, port_id="out"),),
        pinned_inputs=(_sample_dataset(),),
        pinned_tables=(TableInputRef(object_id="vel-1", revision=1),),
        manager_config_revision="m1",
        manager_config=mcfg,
        registry_revision="r1",
        created_at=NOW,
    )
    dispatch = ExecutionSpecDispatchRef(
        job_id=U1,
        attempt=1,
        spec_digest=SHA,
        service_class=ServiceClass.MEDIUM,
        job_class=JobClass.RUN,
    )
    mandate = ViewerMandate(
        mandate_id=U3,
        project_id="p1",
        dataset_ref=_sample_dataset(),
        credentials_ref="s3/viewer-ro",
        expires_at=NOW,
    )
    desc = NodeTypeDescriptor(
        node_type="BPFILTER",
        node_schema_version="0.1",
        params_schema={"type": "object"},
        ports=(
            PortSpec(
                port_id="in", direction=PortDirection.INPUT, data_type="seismic_cube"
            ),
        ),
        deterministic=True,
        resource_constraints=ResourceConstraints(supports_gpu=True, gpu_backend="cupy"),
        resource_estimator_version="0.1",
        implementation_version="0.1.0",
        implementation_digest=SHA,
    )
    layout = Layout(project_id="p1", branch_id="main", graph_id="g1")
    for obj in (
        graph,
        patch,
        spec,
        dispatch,
        mandate,
        desc,
        layout,
        Position2D(x=1.0, y=2.0),
        CommandAccepted(revision=1),
        CommandPendingApproval(proposal_id=U1),
        CommandRejected(error=ErrorPayload(error_code=ErrorCode.GRAPH_CYCLE)),
    ):
        assert _rt(obj) == obj


def test_secret_and_signed_url_rejection() -> None:
    """Контракты отклоняют секреты, PEM, Bearer и signed URL, пропуская *_ref."""
    with pytest.raises(ValidationError):
        DatasetRef.model_validate(
            {
                **_sample_dataset().model_dump(),
                "repo_uri": "https://user:pass@s3.example/bucket",
            }
        )
    with pytest.raises(ValidationError):
        DatasetRef.model_validate(
            {
                **_sample_dataset().model_dump(),
                "repo_uri": "https://s3.example/b?X-Amz-Signature=abc",
            }
        )
    with pytest.raises(ValidationError):
        NodeInstance(
            node_id=U1,
            node_type="IN",
            node_schema_version="0.1",
            params={"api_key": "secret"},
        )
    with pytest.raises(ValidationError):
        NodeInstance(
            node_id=U1,
            node_type="IN",
            node_schema_version="0.1",
            params={"header": "Bearer super-secret-token"},
        )
    with pytest.raises(ValidationError):
        ViewerMandate(
            mandate_id=U3,
            project_id="p1",
            dataset_ref=_sample_dataset(),
            credentials_ref="https://secret.local/token",
            expires_at=NOW,
        )
    safe = NodeInstance(
        node_id=U1,
        node_type="IN",
        node_schema_version="0.1",
        params={"credentials_ref": "vault/s3-main"},
    )
    assert safe.params["credentials_ref"] == "vault/s3-main"


def test_domain_invariants_and_limits() -> None:
    """Проверяются инварианты Envelope (AI reason), DatasetRef, NodeResult, метрик."""
    with pytest.raises(ValidationError):
        Envelope(
            message_id=U1,
            command_id=U2,
            kind=MessageKind.PROPOSAL,
            project_id="p1",
            aggregate=AggregateKind.GRAPH,
            aggregate_id="g1",
            actor=Actor(id="ai-1", kind=ActorKind.AGENT),
            source=MessageSource.AI,
            correlation_id="c1",
            created_at=NOW,
            payload_type="GraphPatch",
            payload={},
        )
    with pytest.raises(ValidationError):
        DatasetRef.model_validate({**_sample_dataset().model_dump(), "chunks": (10,)})
    with pytest.raises(ValidationError):
        NodeResult(
            message_id=U1,
            job_id=U2,
            node_id=U3,
            attempt=1,
            segment_id="s1",
            node_hash=SHA,
            status=NodeExecutionStatus.FAILED,
        )
    with pytest.raises(ValidationError):
        NodeResult(
            message_id=U1,
            job_id=U2,
            node_id=U3,
            attempt=1,
            segment_id="s1",
            node_hash=SHA,
            status=NodeExecutionStatus.SUCCEEDED,
            actual_device="gpu",
            device_fallback=True,
            outputs=(NodeOutputRef(output_port="out", dataset_ref=_sample_dataset()),),
        )
    big_metrics = tuple(
        MetricPoint(name=f"m_{i}", value=float(i), step=i, timestamp=NOW)
        for i in range(257)
    )
    with pytest.raises(ValidationError):
        NodeMetricBatch(
            message_id=U1,
            batch_id=U2,
            job_id=U3,
            node_id=U1,
            attempt=1,
            metrics=big_metrics,
        )


RFC8785_VECTORS_PATH = (
    Path(__file__).resolve().parent / "golden" / "rfc8785_vectors.json"
)


def test_canonical_json_rfc8785_vectors() -> None:
    """RFC 8785: все официальные golden-векторы и запрет NaN/Inf."""
    vectors = json.loads(RFC8785_VECTORS_PATH.read_text(encoding="utf-8"))
    assert len(vectors) >= 7
    for vector in vectors:
        value = json.loads(vector["input_json"])
        assert canonical_json(value) == vector["expected"].encode("utf-8"), vector[
            "name"
        ]
    with pytest.raises(CanonicalizationError) as exc_info:
        canonical_json({"x": float("nan")})
    assert exc_info.value.error_code is ErrorCode.CANONICALIZATION_FAILED
    with pytest.raises(CanonicalizationError) as exc_info:
        canonical_json({"x": float("inf")})
    assert exc_info.value.error_code is ErrorCode.CANONICALIZATION_FAILED
