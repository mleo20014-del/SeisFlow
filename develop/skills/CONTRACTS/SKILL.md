---
name: CONTRACTS-keeper
description: Переносимые контракты SeisFlow — pydantic/JSON Schema, envelope Proposal/Command/Event, WorkGraph/GroupSpec/GraphPatch/WorkGraphView/ExecutionSpec, DatasetRef, NodeResult/NodeMetricBatch, telemetry, канонические graph_hash/node_hash, versioning и golden tests. Загружать при создании или изменении любого сообщения между частями.
---

# CONTRACTS-keeper

## Источник контрактов

- Каждый wire contract — pydantic-модель в `/core/contracts` с `model_config = ConfigDict(frozen=True, extra="forbid")`.
- JSON Schema генерируется `model_json_schema()` командой `uv run python -m core.contracts.export` в `/config/contracts` и `/config/proc`. Сгенерированные файлы read-only; CI проверяет их соответствие моделям.
- Каждое сообщение содержит `schema_version` (`MAJOR.MINOR`). MINOR добавляет только необязательные поля с безопасным default. MAJOR вводит новый payload type и адаптер чтения сохранённых данных.
- Транспортная сериализация — `model_dump_json()`; десериализация — `model_validate_json()`. Ручная сборка словарей между процессами запрещена.
- Для hashing применяется отдельный `canonical_json` по RFC 8785, а не транспортный JSON и не Python `repr`.
- В wire contracts отсутствуют callable, `type[BaseModel]`, Qt/Dask/MLflow objects, Futures, массивы, credentials и signed URLs.

Локальный registry может хранить `params_model: type[BaseModel]`, `build` и estimator как Python objects. Через NATS, MCP и Project DB передаются только `node_type`, `node_schema_version`, JSON params, descriptors и digests; класс разрешается локально доверенным registry.

## Envelope

```text
message_id        uuid7          идентификатор сообщения (Nats-Msg-Id)
command_id        uuid7          ключ идемпотентности команды
kind              PROPOSAL | COMMAND | EVENT
project_id
aggregate         graph | node | job | project | branch | table | dataset
aggregate_id
expected_revision int | null     обязателен для мутации существующего агрегата
actor             {id, kind: human | agent | system}
source            UI | AI | SYSTEM
correlation_id    сквозной для цепочки
causation_id      message_id причины
created_at        UTC, только для аудита
schema_version
payload_type
payload
reason            текст обоснования, обязателен для AI
```

Authenticated session является источником actor; payload не может повысить права или подменить actor. `CommandResult`: `accepted{revision, event_ids}` | `rejected{error_code, params, current_revision?}` | `pending_approval{proposal_id}`.

Ошибка содержит `error_code`, типизированные безопасные params и `correlation_id`; UI строит текст через i18n.

## Графовые контракты

Полная семантика определена в `GRAPH-builder`; данный раздел фиксирует переносимые границы.

### WorkGraph и GroupSpec

`WorkGraph` содержит `branch_id`, `graph_id`, листовые `nodes`, `groups` и `edges` текущего уровня. `NodeInstance` содержит стабильный `node_id`, `node_type`, `node_schema_version`, JSON params, optional placement и смысловую подпись `title`.

`GroupSpec` содержит `group_id`, `SubGraph`, input/output exposures и presentation. `SubGraph` содержит только листовые ноды и внутренние рёбра. Доменная модель имеет корень и один уровень групп; рекурсивные группы требуют MAJOR-версии.

```text
Endpoint = {node_id, port_id}
Edge = {source: Endpoint, target: Endpoint}
GroupInputExposure = {group_port_id, targets: Endpoint[]}
GroupOutputExposure = {group_port_id, source: Endpoint}
```

IDs уникальны в графе и не зависят от title, позиции или NodeGraphQt object names. Оформление не входит в `WorkGraph`: оно живёт в контракте `Layout` и не входит в semantic hashes и compile validation.

### Branch и Layout

`Branch` содержит `branch_id`, `project_id`, `kind` (`main` | `user` | `ai_assist`), `owner_actor`, `base` (пара `(branch_id, revision)` или `null`) и признак архива. Вид ветки задаёт политику из `/settings/core/policy.json`.

`Layout` содержит `project_id`, `branch_id`, `graph_id`, `user_id` (или `__default__` для шаблона ветки) и оформление: позиции, цвета, свёрнутость групп и неканонические подписи. Запись — коалесцированная команда `SetLayout` по правилу last-writer-wins; ревизию, `graph_hash` и `expected_revision` она не создаёт.

### TableObject

`TableObject` — таблица ветки (`VEL`, `MUTE`, `PICK`, `OTHER`): `object_id`, `branch_id`, `kind`, ревизии с CAS по `(object_id, revision)`. Задание закрепляет `(object_id, revision)` в `pinned_inputs` `ExecutionSpec`; строки до 10⁶ лежат в Project DB, больший объём — набор MDIO со ссылкой в Project DB.

### GraphPatch

```text
schema_version, command_id, project_id, branch_id, graph_id, expected_revision
operations: discriminated union
```

Операции: `AddGroup`, `RemoveGroup`, `AddNode`, `RemoveNode`, `ConnectPorts`, `DisconnectPorts`, `SetNodeParams`, `SetTitle`, `ExposeGroupInput`, `ExposeGroupOutput`, `UnexposeGroupPort`, `SetPlacement`.

Patch атомарен. Он не содержит `RunGraph`; запуск оформляется отдельной командой. `AddNode`/`AddGroup` несёт заранее созданный UUID. `SetTitle` меняет смысловую подпись в ревизии и не входит в semantic hashes.

### WorkGraphRevision и WorkGraphView

`WorkGraphRevision` хранит immutable `graph`, `revision`, `graph_hash`, `command_id`, actor и timestamp. `WorkGraphView` содержит snapshot графа, revision/hash, registry descriptors, validation issues и cursor для синхронизации.

`NodeTypeDescriptor` передаёт JSON Schema params, ports, defaults, semantic signature, deterministic/materialize, resource constraints, metric names и implementation digest. Он не передаёт Python class.

### ExecutionSpec

```text
schema_version
job_id, attempt, command_id, correlation_id
project_id, branch_id, graph_id, graph_revision, graph_hash
graph: WorkGraph
selected_outputs: Endpoint[]
pinned_inputs: DatasetRef[]
manager_config_revision, manager_config
registry_revision, implementation_digests[]
cluster_profile_refs[]
created_at
```

Spec неизменяем и полностью фиксирует компиляционный вход. Все внешние входы имеют `snapshot_id`. `attempt` назначает CORE; redelivery его сохраняет, явный retry создаёт новый. MANAGER не читает current graph для исполнения этого spec.

## DatasetRef

```text
dataset_id
location          local | s3:<profile> | corp:<profile>
repo_uri          URI репозитория Icechunk без credentials
snapshot_id       обязателен; branch/tag только как navigation hint
group_path        путь группы MDIO внутри репозитория
mdio_template     имя шаблона MDIO
variable          имя переменной
shape, chunks, dtype
access_patterns   доступные оптимизированные паттерны
```

`DatasetRef` не содержит учётных данных. Для execution и VIEWER `snapshot_id` обязателен; branch/tag не используется как подвижная версия данных.

## NodeResult

```text
schema_version, message_id
job_id, node_id, attempt, segment_id, node_hash
status            SUCCEEDED | FAILED | CANCELLED |
                  SKIPPED_CACHED | SKIPPED_CULLED
outputs           NodeOutputRef[] {output_port, dataset_ref}
stats             малые агрегаты, не массивы
timings           {queued, started, finished}
error             {error_code, params, traceback_ref} | null
```

Бизнес-ключ идемпотентности — `(job_id, node_id, attempt)`. `segment_id` связывает ленивую ноду с фактическим исполнением. Промежуточная нода может не иметь materialized outputs. `mlflow_run_id` в `NodeResult` отсутствует: MLflow binding создаёт проектор и сохраняет CORE.

MANAGER публикует терминальный результат только из подтверждённых вычислительных/storage фактов. Повтор одного business key не меняет состояние; результаты старого attempt не перезаписывают текущий.

## NodeMetricBatch

```text
schema_version, message_id, batch_id
job_id, node_id, attempt
metrics[]         {name, value, step, timestamp}
dropped_count
```

`batch_id` стабилен при retry публикации. Имена метрик принадлежат allowlist registry; `step` монотонен внутри attempt. Batch ограничен числом точек и байтами. `job_id`, `node_id`, task key, path и correlation ID не помещаются в имя метрики.

Канал: WORK bounded aggregator → MANAGER → STATUS → CORE durable event → MLflow projector. Прямая запись WORK/MANAGER в MLflow отсутствует.

## Мандат VIEWER

```text
mandate_id, dataset_ref, mode = read_only
credentials_ref   ключ в локальном сейфе VIEWER, не значение
expires_at        короткий TTL из /settings/core/mandate.json
refresh_subject   core.mandate.refresh
```

Мандат ограничен проектом, репозиторием и snapshot. Его продление проходит CORE; мандат не является правом на запуск или мутацию.

## Telemetry и monitoring contracts

`JobTelemetryBinding` связывает `project_id`, `job_id`, optional MLflow run и cluster/target identifiers. Он read-only, не содержит credentials и не выводится из Prometheus labels.

`MonitoringQuery` содержит project/job, time range, выбранные секции, resolution и budgets. `MonitoringSnapshot` содержит requested identity/range, generation, timestamps, sections и независимый `SourceHealth` каждого источника: `OK`, `STALE`, `UNAVAILABLE`, `NOT_CONFIGURED`. Отсутствие наблюдения не кодируется нулём.

Секреты, signed URLs, массивы и произвольные artifact contents в telemetry contracts запрещены. `job_id`, `run_id`, `node_hash`, `correlation_id`, task key и dataset path не экспортируются как infrastructure labels.

## Канонические hashes

`NodeHashInput` и `GraphHashInput` — отдельные versioned pydantic-проекции. `canonical_json` соответствует RFC 8785 (JCS), возвращает UTF-8 и отклоняет NaN/Infinity, неразрешённые binary values и секреты.

```text
node_hash  = sha256(canonical_json(NodeHashInput))
graph_hash = sha256(canonical_json(GraphHashInput))
hash_algorithm = "sha256+rfc8785+v1"
```

В `node_hash` входят:

- `node_type`, `node_schema_version`, нормализованные semantic params;
- `implementation_version`: версия кода ноды и `implementation_digest` — SHA-256 исходников модуля ноды с транзитивными импортами из `/proc` и `/work` плюс версии численных пакетов `numeric_deps` по `uv.lock`; digest всего `uv.lock` не входит, digest образа Podman входит только при политике `reproducibility=strict`;
- `resource_estimator_version` и semantic execution environment;
- input bindings с output port и `node_hash` предшественника либо pinned `snapshot_id + group_path + variable`;
- `deterministic` и output semantic signature.

Не входят IDs, UI, comments, cluster name, retries и service class. Placement входит только через явно объявленный фактор численного результата. Для `deterministic=false` reuse запрещён.

В `graph_hash` входят канонически отсортированные семантические nodes/groups/edges/exposures, node hashes и placement. Не входят revision, timestamps, actor, command/correlation IDs, `title`, Layout, selected outputs и runtime credentials.

Изменение hash projection требует нового `hash_algorithm`, golden vectors и cache compatibility policy. `node_hash` служит reuse, но не является достаточным Dask key. Исполняемое отображение: `(job_id, attempt, segment_id, node_id, output_port) ↔ collection/task keys`.

## Реестр и MCP

Каждая команда и каждый тип ноды регистрируются в `core.contracts.registry`. UI и MCP tools строятся из одних descriptors и JSON Schema. Незарегистрированный контракт CORE отклоняет.

Registry snapshot получает `registry_revision` и immutable implementation digests. Запуск использует только указанную ревизию; изменение текущего registry не меняет accepted `ExecutionSpec`.

## Совместимость и тесты

- Round-trip всех моделей, `extra=forbid`, лимиты размера и отказ от unknown enum/type.
- Golden messages для каждой MAJOR/MINOR и adapters чтения persisted data.
- Golden JCS vectors: Unicode, floats, defaults, maps, set-like arrays, исключение `title`/Layout и hash_algorithm mismatch.
- Contract parity: одинаковый `GraphPatch` от UI и AI проходит одинаковую schema/semantic validation.
- Recovery: duplicate `command_id`, `batch_id`, `NodeResult` business key и событие outbox не создают второй эффект.
- Security: fixtures с credentials, signed URLs, arrays, Python classes и pickled payloads отклоняются.
- CI: повторный schema export не создаёт незапланированного diff; несовместимое изменение требует MAJOR и ADR.
