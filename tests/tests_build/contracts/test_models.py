"""Контрактные и модульные тесты переносимых моделей v0.1 (Issue 1.1.1.1)."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from core.contracts.branch import Branch, BranchBase, BranchKind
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
    CommandResult,
    Envelope,
    ErrorPayload,
    MessageKind,
    MessageSource,
)
from core.contracts.errors import ErrorCode
from core.contracts.execution import (
    MAX_METRICS_PER_BATCH,
    ExecutionSpec,
    ExecutionSpecDispatchRef,
    ImplementationDigestRef,
    JobClass,
    JobStatus,
    ManagerConfigSnapshot,
    ManagerLimits,
    ManagerParallelism,
    MetricPoint,
    NodeExecutionStatus,
    NodeMetricBatch,
    NodeOutputRef,
    NodeResult,
    NodeTimings,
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
    GroupLayout,
    GroupOutputExposure,
    GroupSpec,
    Layout,
    NodeInstance,
    NodeLayout,
    PlacementHint,
    Position2D,
    RemoveGroupOp,
    RemoveNodeOp,
    SetNodeParamsOp,
    SetPlacementOp,
    SetTitleOp,
    SubGraph,
    UnexposeGroupPortOp,
    ValidationIssue,
    WorkGraph,
    WorkGraphRevision,
    WorkGraphView,
)
from core.contracts.mandate import ViewerMandate

SAMPLE_SHA = "a" * 64
NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)


def _uid() -> str:
    """Генерирует строковый UUIDv7 для тестовых фикстур."""
    return str(uuid.uuid7())


def _sample_dataset_ref() -> DatasetRef:
    """Создаёт валидную ссылку DatasetRef."""
    return DatasetRef(
        dataset_id="ds-synth-01",
        location="local",
        repo_uri="file:///data/projects/demo/icechunk/demo.icechunk",
        snapshot_id="snap-01J9XYZ",
        branch_hint="main",
        group_path="/main/ds-synth-01/job-1/out",
        mdio_template="seismic_3d",
        variable="amplitude",
        shape=(200, 120, 2000),
        chunks=(32, 120, 2000),
        dtype="float32",
        access_patterns=("fast_inline",),
    )


def _sample_descriptor() -> NodeTypeDescriptor:
    """Создаёт валидный NodeTypeDescriptor."""
    return NodeTypeDescriptor(
        node_type="BPFILTER",
        node_schema_version="0.1",
        params_schema={
            "type": "object",
            "properties": {"f_low": {"type": "number"}, "f_high": {"type": "number"}},
        },
        defaults={"f_low": 10.0, "f_high": 60.0},
        ports=(
            PortSpec(
                port_id="in",
                direction=PortDirection.INPUT,
                data_type="seismic_cube",
                units="seconds",
                dtypes=("float32",),
            ),
            PortSpec(
                port_id="out",
                direction=PortDirection.OUTPUT,
                data_type="seismic_cube",
                units="seconds",
                dtypes=("float32",),
            ),
        ),
        semantic_signature={"preserves_geometry": True},
        deterministic=True,
        device_sensitive=False,
        materialize=False,
        resource_constraints=ResourceConstraints(
            supports_cpu=True,
            supports_gpu=True,
            gpu_backend="cupy",
            requires_full_axis=("time",),
        ),
        resource_estimator_version="0.1",
        metric_names=("rms_amplitude", "elapsed_ms"),
        implementation_version="0.1.0",
        implementation_digest=SAMPLE_SHA,
    )


def _sample_work_graph() -> tuple[WorkGraph, str, str, str]:
    """Создаёт WorkGraph с корневой нодой и группой одного уровня."""
    root_in = _uid()
    leaf_a = _uid()
    leaf_b = _uid()
    group_id = _uid()
    graph = WorkGraph(
        branch_id="main",
        graph_id="graph-main",
        nodes=(
            NodeInstance(
                node_id=root_in,
                node_type="IN",
                node_schema_version="0.1",
                params={"dataset_id": "ds-synth-01"},
                title="Входной набор",
            ),
        ),
        groups=(
            GroupSpec(
                group_id=group_id,
                title="Фильтрация",
                subgraph=SubGraph(
                    nodes=(
                        NodeInstance(
                            node_id=leaf_a,
                            node_type="SORT",
                            node_schema_version="0.1",
                            params={"keys": ["ffid", "channel"]},
                        ),
                        NodeInstance(
                            node_id=leaf_b,
                            node_type="BPFILTER",
                            node_schema_version="0.1",
                            params={"f_low": 10.0, "f_high": 60.0},
                            placement=PlacementHint(cluster="local", device="cpu"),
                        ),
                    ),
                    edges=(
                        Edge(
                            source=Endpoint(node_id=leaf_a, port_id="out"),
                            target=Endpoint(node_id=leaf_b, port_id="in"),
                        ),
                    ),
                ),
                inputs=(
                    GroupInputExposure(
                        group_port_id="g_in",
                        targets=(Endpoint(node_id=leaf_a, port_id="in"),),
                    ),
                ),
                outputs=(
                    GroupOutputExposure(
                        group_port_id="g_out",
                        source=Endpoint(node_id=leaf_b, port_id="out"),
                    ),
                ),
            ),
        ),
        edges=(
            Edge(
                source=Endpoint(node_id=root_in, port_id="out"),
                target=Endpoint(node_id=group_id, port_id="g_in"),
            ),
        ),
    )
    return graph, root_in, group_id, leaf_b


def _round_trip[T: BaseModel](model: T) -> T:
    """Выполняет транспортный JSON round-trip модели."""
    raw = model.model_dump_json()
    return type(model).model_validate_json(raw)


@pytest.mark.contract
def test_envelope_and_command_results_round_trip() -> None:
    """Envelope и все ветки CommandResult проходят JSON round-trip."""
    actor = Actor(id="user-1", kind=ActorKind.HUMAN)
    envelope = Envelope(
        message_id=_uid(),
        command_id=_uid(),
        kind=MessageKind.COMMAND,
        project_id="proj-1",
        aggregate=AggregateKind.GRAPH,
        aggregate_id="graph-main",
        expected_revision=3,
        actor=actor,
        source=MessageSource.UI,
        correlation_id="corr-001",
        created_at=NOW,
        payload_type="GraphPatch",
        payload={"ops": 1, "credentials_ref": "local/default"},
    )
    assert _round_trip(envelope) == envelope

    adapter: TypeAdapter[CommandResult] = TypeAdapter(CommandResult)
    results: list[CommandResult] = [
        CommandAccepted(revision=4, event_ids=(_uid(),)),
        CommandRejected(
            error=ErrorPayload(
                error_code=ErrorCode.REVISION_CONFLICT,
                params={"expected": 3, "actual": 4},
                correlation_id="corr-001",
            ),
            current_revision=4,
        ),
        CommandPendingApproval(proposal_id=_uid()),
    ]
    for item in results:
        restored = adapter.validate_json(adapter.dump_json(item))
        assert restored == item


@pytest.mark.contract
def test_branch_dataset_graph_layout_view_round_trip() -> None:
    """Branch, DatasetRef, WorkGraph, Revision, View и Layout проходят round-trip."""
    actor = Actor(id="user-1", kind=ActorKind.HUMAN)
    branch = Branch(
        branch_id="user-exp",
        project_id="proj-1",
        kind=BranchKind.USER,
        owner_actor=actor,
        base=BranchBase(branch_id="main", revision=2),
    )
    assert _round_trip(branch) == branch

    dataset = _sample_dataset_ref()
    assert _round_trip(dataset) == dataset

    graph, root_in, group_id, _ = _sample_work_graph()
    assert _round_trip(graph) == graph

    revision = WorkGraphRevision(
        branch_id="main",
        graph_id="graph-main",
        revision=1,
        graph=graph,
        graph_hash=SAMPLE_SHA,
        hash_algorithm="sha256+rfc8785+v1",
        command_id=_uid(),
        actor=actor,
        created_at=NOW,
    )
    assert _round_trip(revision) == revision

    view = WorkGraphView(
        project_id="proj-1",
        branch_id="main",
        graph_id="graph-main",
        revision=1,
        graph_hash=SAMPLE_SHA,
        graph=graph,
        registry=(_sample_descriptor(),),
        validation=(
            ValidationIssue(
                error_code=ErrorCode.REQUIRED_INPUT_MISSING,
                params={"port": "in"},
                node_path=f"{group_id}/{root_in}",
                port_id="in",
                operation_index=0,
            ),
        ),
        cursor="evt-seq-42",
    )
    assert _round_trip(view) == view

    layout = Layout(
        project_id="proj-1",
        branch_id="main",
        graph_id="graph-main",
        user_id="user-1",
        nodes={root_in: NodeLayout(position=Position2D(x=10.5, y=20.0), color="#fff")},
        groups={
            group_id: GroupLayout(position=Position2D(x=100.0, y=50.0), collapsed=True)
        },
        viewport={"zoom": 1.25},
    )
    assert _round_trip(layout) == layout


@pytest.mark.contract
def test_graph_patch_all_twelve_operations_round_trip() -> None:
    """GraphPatch со всеми 12 доменными операциями проходит JSON round-trip."""
    node_a = _uid()
    node_b = _uid()
    group_id = _uid()
    edge = Edge(
        source=Endpoint(node_id=node_a, port_id="out"),
        target=Endpoint(node_id=node_b, port_id="in"),
    )
    patch = GraphPatch(
        command_id=_uid(),
        project_id="proj-1",
        branch_id="main",
        graph_id="graph-main",
        expected_revision=0,
        operations=(
            AddGroupOp(group=GroupSpec(group_id=group_id, title="G1")),
            AddNodeOp(
                node=NodeInstance(
                    node_id=node_a,
                    node_type="IN",
                    node_schema_version="0.1",
                ),
                group_id=group_id,
            ),
            AddNodeOp(
                node=NodeInstance(
                    node_id=node_b,
                    node_type="BPFILTER",
                    node_schema_version="0.1",
                ),
                group_id=group_id,
            ),
            ConnectPortsOp(edge=edge, group_id=group_id),
            SetNodeParamsOp(
                node_id=node_b,
                params={"f_low": 8.0, "f_high": 80.0},
                group_id=group_id,
            ),
            SetTitleOp(target_id=node_b, target_kind="node", title="Фильтр 8-80 Гц"),
            SetPlacementOp(
                node_id=node_b,
                placement=PlacementHint(cluster="local", device="gpu"),
                group_id=group_id,
            ),
            ExposeGroupInputOp(
                group_id=group_id,
                exposure=GroupInputExposure(
                    group_port_id="g_in",
                    targets=(Endpoint(node_id=node_a, port_id="in"),),
                ),
            ),
            ExposeGroupOutputOp(
                group_id=group_id,
                exposure=GroupOutputExposure(
                    group_port_id="g_out",
                    source=Endpoint(node_id=node_b, port_id="out"),
                ),
            ),
            UnexposeGroupPortOp(
                group_id=group_id,
                group_port_id="g_in",
                direction="input",
            ),
            DisconnectPortsOp(edge=edge, group_id=group_id),
            RemoveNodeOp(node_id=node_b, group_id=group_id),
            RemoveGroupOp(group_id=group_id),
        ),
    )
    restored = _round_trip(patch)
    assert restored == patch
    assert len({op.op for op in restored.operations}) == 12


@pytest.mark.contract
def test_execution_spec_dispatch_node_result_metrics_mandate_round_trip() -> None:
    """ExecutionSpec, DispatchRef, NodeResult, NodeMetricBatch и ViewerMandate."""
    graph, _, _, leaf_b = _sample_work_graph()
    dataset = _sample_dataset_ref()
    job_id = _uid()

    spec = ExecutionSpec(
        job_id=job_id,
        attempt=1,
        job_class=JobClass.PREVIEW,
        command_id=_uid(),
        correlation_id="corr-run-1",
        project_id="proj-1",
        branch_id="main",
        graph_id="graph-main",
        graph_revision=1,
        graph_hash=SAMPLE_SHA,
        graph=graph,
        selected_outputs=(Endpoint(node_id=leaf_b, port_id="out"),),
        pinned_inputs=(dataset,),
        pinned_tables=(TableInputRef(object_id="tbl-vel-1", revision=2),),
        manager_config_revision="mcfg-1",
        manager_config=ManagerConfigSnapshot(
            placement_default=PlacementHint(cluster="local", location="local"),
            service_class=ServiceClass.HIGH,
            limits=ManagerLimits(
                wall_time_s=3600,
                memory_per_worker_bytes=4 * 1024**3,
                n_workers=4,
                gpu_workers=1,
            ),
            parallelism=ManagerParallelism(
                max_concurrent_segments=2,
                max_concurrent_jobs=2,
            ),
            retries=1,
        ),
        registry_revision="reg-1",
        implementation_digests=(
            ImplementationDigestRef(
                node_type="BPFILTER",
                node_schema_version="0.1",
                implementation_version="0.1.0",
                implementation_digest=SAMPLE_SHA,
            ),
        ),
        cluster_profile_refs=("local",),
        created_at=NOW,
    )
    assert _round_trip(spec) == spec

    dispatch = ExecutionSpecDispatchRef(
        job_id=job_id,
        attempt=1,
        spec_digest=SAMPLE_SHA,
        service_class=ServiceClass.HIGH,
        job_class=JobClass.RUN,
    )
    assert _round_trip(dispatch) == dispatch

    node_result = NodeResult(
        message_id=_uid(),
        job_id=job_id,
        node_id=leaf_b,
        attempt=1,
        segment_id="seg-01",
        node_hash=SAMPLE_SHA,
        status=NodeExecutionStatus.SUCCEEDED,
        actual_device="cpu",
        device_fallback=True,
        outputs=(NodeOutputRef(output_port="out", dataset_ref=dataset),),
        stats={"trace_count": 24000, "rms": 0.42},
        timings=NodeTimings(queued=NOW, started=NOW, finished=NOW),
    )
    assert _round_trip(node_result) == node_result

    metrics = NodeMetricBatch(
        message_id=_uid(),
        batch_id=_uid(),
        job_id=job_id,
        node_id=leaf_b,
        attempt=1,
        metrics=(MetricPoint(name="rms_amplitude", value=0.42, step=0, timestamp=NOW),),
        dropped_count=0,
    )
    assert _round_trip(metrics) == metrics

    mandate = ViewerMandate(
        mandate_id=_uid(),
        project_id="proj-1",
        dataset_ref=dataset,
        credentials_ref="s3/selectel-ro",
        expires_at=NOW + timedelta(minutes=15),
    )
    assert _round_trip(mandate) == mandate
    assert JobStatus.RUNNING.value == "RUNNING"


@pytest.mark.contract
def test_extra_forbid_and_immutability() -> None:
    """Контракты запрещают лишние поля и мутацию после создания."""
    with pytest.raises(ValidationError):
        Actor.model_validate({"id": "u1", "kind": "human", "unexpected": True})

    actor = Actor(id="u1", kind=ActorKind.HUMAN)
    with pytest.raises(ValidationError):
        actor.id = "u2"  # type: ignore[misc]


@pytest.mark.contract
def test_rejects_nan_and_infinity() -> None:
    """NaN и Infinity отклоняются в float-полях и в JSON-словарях."""
    for bad_float in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValidationError):
            Position2D(x=bad_float, y=0.0)
        with pytest.raises(ValidationError):
            NodeInstance(
                node_id=_uid(),
                node_type="BPFILTER",
                node_schema_version="0.1",
                params={"f_low": bad_float},
            )


@pytest.mark.contract
def test_rejects_unknown_enum_and_patch_op() -> None:
    """Неизвестные значения enum и операции GraphPatch отклоняются."""
    with pytest.raises(ValidationError):
        Branch.model_validate(
            {
                "branch_id": "b1",
                "project_id": "p1",
                "kind": "unknown_kind",
                "owner_actor": {"id": "u1", "kind": "human"},
            }
        )

    with pytest.raises(ValidationError):
        GraphPatch.model_validate(
            {
                "command_id": _uid(),
                "project_id": "p1",
                "branch_id": "main",
                "graph_id": "g1",
                "expected_revision": 0,
                "operations": [{"op": "RunGraph"}],
            }
        )


@pytest.mark.contract
def test_envelope_requires_reason_for_ai_and_aware_utc() -> None:
    """Envelope требует reason для AI/agent и aware UTC datetime."""
    base_kwargs: dict[str, Any] = {
        "message_id": _uid(),
        "command_id": _uid(),
        "kind": MessageKind.PROPOSAL,
        "project_id": "proj-1",
        "aggregate": AggregateKind.GRAPH,
        "aggregate_id": "graph-1",
        "actor": Actor(id="ai-1", kind=ActorKind.AGENT),
        "source": MessageSource.AI,
        "correlation_id": "corr-ai",
        "created_at": NOW,
        "payload_type": "GraphPatch",
        "payload": {},
    }
    with pytest.raises(ValidationError):
        Envelope(**base_kwargs)

    # Aware datetime с ненулевым смещением нормализуется к UTC.
    msk = timezone(timedelta(hours=3))
    env = Envelope(
        **{
            **base_kwargs,
            "reason": "Подобрать полосу фильтрации",
            "created_at": datetime(2026, 12, 18, 15, 0, 0, tzinfo=msk),
        }
    )
    assert env.created_at == NOW

    # Naive datetime отклоняется.
    with pytest.raises(ValidationError):
        Envelope(
            **{
                **base_kwargs,
                "reason": "test",
                "created_at": datetime(2026, 12, 18, 12, 0, 0),
            }
        )


@pytest.mark.contract
@pytest.mark.parametrize(
    "bad_uri",
    [
        "https://user:pass@s3.example.com/bucket/repo",
        " https://user:pass@s3.example.com/bucket/repo",
        "https://s3.example.com/bucket/repo?X-Amz-Signature=deadbeef",
        "https://s3.example.com/bucket/repo?Signature=abc&Expires=123",
        "https://s3.example.com/bucket/repo?token=secret123",
        "https://s3.example.com/bucket/repo#token=secret123",
    ],
)
def test_dataset_ref_rejects_credentials_and_signed_urls(bad_uri: str) -> None:
    """DatasetRef отклоняет учётные данные и signed URLs в repo_uri."""
    data = _sample_dataset_ref().model_dump()
    data["repo_uri"] = bad_uri
    with pytest.raises(ValidationError):
        DatasetRef.model_validate(data)


@pytest.mark.contract
def test_dataset_ref_invariants() -> None:
    """DatasetRef требует snapshot_id, location и равный rank shape/chunks."""
    data = _sample_dataset_ref().model_dump()
    with pytest.raises(ValidationError):
        DatasetRef.model_validate({**data, "snapshot_id": "   "})
    with pytest.raises(ValidationError):
        DatasetRef.model_validate({**data, "location": "ftp:bad"})
    with pytest.raises(ValidationError):
        DatasetRef.model_validate({**data, "chunks": (32, 120)})


@pytest.mark.contract
@pytest.mark.parametrize(
    "bad_params",
    [
        {"api_key": "sk-123456"},
        {"minio_api_key": "sk-123456"},
        {"s3_access_key": "AKIAEXAMPLE"},
        {"session_token": "tok-123"},
        {"rsa_private_key": "abc"},
        {"nested": {"aws_secret_access_key": "xyz"}},
        {"auth": "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"},
        {"pem": "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"},
        {"url": "https://s3.example.com/a?X-Amz-Signature=123"},
        {"note": "link: https://s3.example.com/a?X-Amz-Signature=123"},
        {"raw_bytes": b"1234"},
        {"cls": dict},
        {"fn": lambda x: x},
    ],
)
def test_rejects_secrets_and_python_objects_in_wire_payloads(
    bad_params: dict[str, Any],
) -> None:
    """Секреты, signed URLs, bytes, Python-классы и callable отклоняются."""
    with pytest.raises(ValidationError):
        NodeInstance(
            node_id=_uid(),
            node_type="BPFILTER",
            node_schema_version="0.1",
            params=bad_params,
        )


@pytest.mark.contract
@pytest.mark.parametrize(
    "bad_scalars",
    [
        {"raw_bytes": b"1234"},
        {"s3_access_key": "AKIAEXAMPLE"},
        {"session_token": "tok-123"},
        {"note": "see https://user:pass@s3.example.com/repo"},
        {"cls": dict},
    ],
)
def test_scalar_map_rejects_bytes_and_secrets(bad_scalars: dict[str, Any]) -> None:
    """ScalarMap (ErrorPayload.params, NodeResult.stats) отклоняет bytes и секреты."""
    with pytest.raises(ValidationError):
        ErrorPayload(error_code=ErrorCode.INTERNAL_ERROR, params=bad_scalars)
    with pytest.raises(ValidationError):
        NodeResult(
            message_id=_uid(),
            job_id=_uid(),
            node_id=_uid(),
            attempt=1,
            segment_id="seg-1",
            node_hash=SAMPLE_SHA,
            status=NodeExecutionStatus.SUCCEEDED,
            stats=bad_scalars,
        )


@pytest.mark.contract
def test_mandate_descriptor_and_node_result_invariants() -> None:
    """Проверяет инварианты ViewerMandate, NodeTypeDescriptor и NodeResult."""
    dataset = _sample_dataset_ref()
    with pytest.raises(ValidationError):
        ViewerMandate.model_validate(
            {
                "mandate_id": _uid(),
                "project_id": "proj-1",
                "dataset_ref": dataset.model_dump(),
                "mode": "read_write",
                "expires_at": NOW,
            }
        )
    with pytest.raises(ValidationError):
        ViewerMandate(
            mandate_id=_uid(),
            project_id="proj-1",
            dataset_ref=dataset,
            credentials_ref="https://secret.example.com/key",
            expires_at=NOW,
        )

    # deterministic обязателен без значения по умолчанию.
    desc_data = _sample_descriptor().model_dump()
    desc_data.pop("deterministic")
    with pytest.raises(ValidationError):
        NodeTypeDescriptor.model_validate(desc_data)

    # FAILED требует error; device_fallback несовместим с actual_device='gpu'.
    with pytest.raises(ValidationError):
        NodeResult(
            message_id=_uid(),
            job_id=_uid(),
            node_id=_uid(),
            attempt=1,
            segment_id="seg-1",
            node_hash=SAMPLE_SHA,
            status=NodeExecutionStatus.FAILED,
        )
    with pytest.raises(ValidationError):
        NodeResult(
            message_id=_uid(),
            job_id=_uid(),
            node_id=_uid(),
            attempt=1,
            segment_id="seg-1",
            node_hash=SAMPLE_SHA,
            status=NodeExecutionStatus.SUCCEEDED,
            actual_device="gpu",
            device_fallback=True,
        )


@pytest.mark.contract
def test_node_metric_batch_limits() -> None:
    """NodeMetricBatch ограничивает число точек и запрещает кардинальность в имени."""
    too_many = tuple(
        MetricPoint(name="rms", value=float(i), step=i, timestamp=NOW)
        for i in range(MAX_METRICS_PER_BATCH + 1)
    )
    with pytest.raises(ValidationError):
        NodeMetricBatch(
            message_id=_uid(),
            batch_id=_uid(),
            job_id=_uid(),
            node_id=_uid(),
            attempt=1,
            metrics=too_many,
        )

    # Превышение байтового лимита MAX_METRIC_BATCH_BYTES (65 536 Б) при <= 256 точках.
    oversized_bytes = tuple(
        MetricPoint(
            name="m" * 64,
            value=1.25,
            step=10**250 + i,
            timestamp=NOW,
        )
        for i in range(MAX_METRICS_PER_BATCH)
    )
    with pytest.raises(ValidationError):
        NodeMetricBatch(
            message_id=_uid(),
            batch_id=_uid(),
            job_id=_uid(),
            node_id=_uid(),
            attempt=1,
            metrics=oversized_bytes,
        )

    with pytest.raises(ValidationError):
        MetricPoint(
            name="job/123/rms",
            value=1.0,
            step=0,
            timestamp=NOW,
        )


@pytest.mark.unit
def test_schema_version_pattern_and_flat_subgraph() -> None:
    """Проверяет формат schema_version и запрет рекурсивных групп в SubGraph."""
    with pytest.raises(ValidationError):
        Branch(
            schema_version="v0.1",
            branch_id="main",
            project_id="p1",
            kind=BranchKind.MAIN,
            owner_actor=Actor(id="u1", kind=ActorKind.HUMAN),
        )

    with pytest.raises(ValidationError):
        SubGraph.model_validate({"nodes": [], "edges": [], "groups": []})
