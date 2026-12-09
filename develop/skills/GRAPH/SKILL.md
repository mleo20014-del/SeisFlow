---
name: GRAPH-builder
description: Единый графовый контур SeisFlow — NodeGraphQt как проекция WorkGraph, GroupNode/SubGraph, атомарный GraphPatch, неизменяемые ревизии, ExecutionSpec, канонические graph_hash/node_hash, семантическая валидация CORE, компиляция MANAGER в нативные Dask collections, кластерные границы, Icechunk lineage и UI/AI parity. Загружать при любой работе с доменным графом, вложенными графами, их сериализацией, запуском или компиляцией.
---

# GRAPH-builder

## Три графа и их владельцы

```mermaid
flowchart LR
    UI[NodeGraphQt editor] -->|GraphPatch| CORE[CORE: WorkGraph revisions]
    AI[MCP tools] -->|тот же GraphPatch| CORE
    CORE -->|WorkGraphView| UI
    CORE -->|WorkGraphView| AI
    CORE -->|ExecutionSpec| MANAGER[MANAGER compiler]
    MANAGER -->|Dask collections| DASK[Dask scheduler/workers]
    MANAGER -->|DatasetRef snapshot_id| ICE[Icechunk]
    CORE -->|events| MLFLOW[MLflow projector]
```

| Граф | Назначение | Владелец |
|---|---|---|
| NodeGraphQt graph | Отображение и редактирование на холсте | UI; не источник доменной истины |
| `WorkGraph` | Пользовательский DAG, группы, параметры и placement | Project DB через CORE |
| Dask task graph | Chunk tasks, зависимости, оптимизация и исполнение | MANAGER строит collections; Dask владеет планированием |

NodeGraphQt не сериализуется в Project DB как доменный граф. Dask task graph не сохраняется как ревизия проекта. `DatasetRef` и snapshots связывают вычисления с версиями данных, а события CORE связывают запуск с MLflow.

## Доменная модель

Все модели размещены в `/core/contracts`, заморожены, запрещают дополнительные поля и имеют `schema_version`.

```text
WorkGraph
├── branch_id                      ветка версионирования
├── graph_id
├── nodes: NodeInstance[]          листовые ноды корня
├── groups: GroupSpec[]            группы корня
└── edges: Edge[]                  рёбра текущего уровня

NodeInstance
├── node_id                        стабильный UUID
├── node_type                      зарегистрированный листовой тип
├── node_schema_version
├── params                         JSON-данные params-модели
├── placement: PlacementHint | null
└── title                          смысловая подпись, не входит в hashes

GroupSpec
├── group_id                       стабильный UUID
├── title
├── subgraph: SubGraph
├── inputs: GroupInputExposure[]
└── outputs: GroupOutputExposure[]

SubGraph
├── nodes: NodeInstance[]          только листовые ноды
└── edges: Edge[]

Edge
├── source: Endpoint {node_id, port_id}
└── target: Endpoint {node_id, port_id}

GroupInputExposure
├── group_port_id
└── targets: Endpoint[]            fan-out на внутренние input ports

GroupOutputExposure
├── group_port_id
└── source: Endpoint               один внутренний output port
```

Редактор имеет два доменных уровня: корень и `SubGraph` внутри `GroupSpec`. `GroupSpec` не является исполняемой нодой и не имеет `build()`. Вложение `GroupSpec` в `SubGraph` требует новой MAJOR-версии схемы и отдельной модели рекурсивного раскрытия.

Оформление (позиции, цвета, свёрнутость групп, неканонические подписи) не входит в `WorkGraph`. Оно живёт в `Layout` с ключом `(branch_id, graph_id, user_id)`, пишется коалесцированной командой `SetLayout` по правилу last-writer-wins, не создаёт ревизию, не меняет `graph_hash` и не сдвигает `expected_revision`. Поля контракта `Layout` — в CONTRACTS-keeper.

`node_id` уникален во всём `WorkGraph`, включая внутренние ноды групп. `node_path` производится из `group_id/node_id` для отображения и MLflow и не заменяет `node_id`. Порты идентифицируются стабильными `port_id` из registry; локализованные названия не используются как идентификаторы.

Переименование, перемещение и изменение цвета не меняют IDs. Удалённый ID не используется повторно в том же графе. Производитель `AddNode`/`AddGroup` создаёт UUID до отправки команды, чтобы preview, semantic diff и повтор команды ссылались на один объект.

## Рёбра и границы групп

- `Edge` соединяет output endpoint с input endpoint одного уровня: корень с корнем или внутреннюю ноду с внутренней нодой той же группы.
- Прямое ребро через границу группы запрещено. Внешняя связь проходит только через exposed group port.
- Один input endpoint имеет не более одного входящего ребра. Output endpoint может иметь несколько исходящих рёбер.
- Group input может расходиться на несколько внутренних inputs. Group output читается ровно из одного внутреннего output и может расходиться снаружи.
- Обязательный внутренний input обязан получить источник через внутреннее ребро или exposure. Неподключённые optional inputs используют только явно объявленные defaults.
- Удаление group port, ноды или группы включает явные операции удаления зависимых рёбер в том же `GraphPatch`; скрытого каскадного изменения нет.

## GraphPatch и ревизии

```text
GraphPatch
├── schema_version
├── command_id
├── project_id
├── branch_id
├── graph_id
├── expected_revision
└── operations[]
```

Операции: `AddGroup`, `RemoveGroup`, `AddNode`, `RemoveNode`, `ConnectPorts`, `DisconnectPorts`, `SetNodeParams`, `SetTitle`, `ExposeGroupInput`, `ExposeGroupOutput`, `UnexposeGroupPort`, `SetPlacement`.

Каждая операция содержит типизированный payload. Произвольные Python classes, callable и pickled code в payload запрещены. `SetTitle` меняет смысловую подпись в ревизии и не входит в semantic hashes; оформление редактора командой не меняется — оно уходит в `SetLayout` (Layout, вне ревизий).

CORE применяет операции последовательно к копии графа текущей ревизии, проверяет структурные preconditions каждой операции и полную семантику результата. Ошибка отклоняет весь patch. Успешная транзакция создаёт новую неизменяемую `WorkGraphRevision` и атомарно перемещает current pointer с CAS:

```text
WorkGraphRevision
├── branch_id
├── graph_id, revision
├── graph: WorkGraph
├── graph_hash
├── command_id, actor, created_at
└── schema_version
```

`revision` — монотонный номер доменной версии; `graph_hash` — идентификатор семантического содержимого. В `graph_hash` не входят revision, timestamps, actor, command/correlation IDs, `title` и Layout.

`RunGraph` — отдельная команда, а не операция `GraphPatch`. Она ссылается на `expected_revision`, выбранные outputs и запускаемый профиль. Запуск не редактирует граф и не меняет его current revision.

## WorkGraphView

`WorkGraphView` — read-only snapshot для UI, консоли и AI:

```text
project_id, branch_id, graph_id, revision, graph_hash
graph: WorkGraph
registry: NodeTypeDescriptor[]
validation: ValidationIssue[]
cursor                         для snapshot+cursor синхронизации
```

`NodeTypeDescriptor` содержит `node_type`, `node_schema_version`, JSON Schema параметров, ports, units/dtypes, defaults, `deterministic`, `materialize`, resource constraints, metric names и implementation digest. Python `type[BaseModel]` в view и MCP tool не передаётся.

UI и AI получают одинаковые view, schemas и типизированные ошибки. Их отличие ограничено actor и политикой HITL в CORE.

## Семантическая валидация

| Слой | Проверки | Результат |
|---|---|---|
| UI/AI | JSON Schema, обязательные поля, локальная совместимость портов | Подсказка до отправки |
| CORE | Registry, структура, группы, DAG, params, placement, размеры и политика | Durable acceptance/rejection |
| MANAGER | Frozen spec, implementation digests, resource estimates, доступность кластеров и storage | Compile plan или `COMPILE_FAILED` |
| WORK | Численные preconditions, units, dtype, overlap и runtime limits | Типизированная ошибка ноды |
| Dask/Icechunk | Task execution, retries, storage conflicts | Факт для MANAGER, затем событие CORE |

CORE проверяет после раскрытия групп:

1. Существование и уникальность IDs, отсутствие ссылок на удалённые объекты.
2. Существование `node_type/node_schema_version` в immutable registry snapshot.
3. Валидацию params соответствующей pydantic-моделью и нормализацию defaults.
4. Направление, существование и типы портов, units/dtype и допустимую cardinality.
5. Отсутствие duplicate edges, самопетель, скрытых cross-level edges и незаполненных required inputs.
6. Корректность exposures и ацикличность полного leaf-level DAG, включая пути через несколько групп.
7. Совместимость placement с разрешёнными cluster profiles без обращения к живому scheduler.
8. Ограничения размера графа, params и числа операций.

Локальная проверка UI не создаёт права на запуск и не заменяет решение CORE.

## Каноническая сериализация и hashes

Для hashing используются отдельные pydantic-проекции `NodeHashInput` и `GraphHashInput`. Нельзя вычислять hash от произвольного `model_dump()` всего сообщения или от NodeGraphQt session.

`canonical_json` реализует RFC 8785 (JCS): UTF-8, каноническое представление чисел и строк, отсутствие незначащих пробелов и детерминированный порядок object keys. `NaN`, `Infinity`, `-Infinity`, неразрешённые binary values и секреты отклоняются до сериализации. Порядок arrays сохраняется; коллекция с семантикой set хранится как канонически отсортированный array по правилу соответствующей модели. Defaults, влияющие на результат, материализуются в hash input.

```text
hash = sha256(canonical_json(hash_input))
hash_algorithm = "sha256+rfc8785+v1"
```

`NodeHashInput` содержит:

- `node_type`, `node_schema_version`, нормализованные semantic params;
- `implementation_version`: версия кода ноды и `implementation_digest` — SHA-256 исходников модуля ноды с транзитивными импортами из `/proc` и `/work` плюс версии численных пакетов `numeric_deps` по `uv.lock`. Digest всего `uv.lock` не входит; digest образа Podman входит только при политике `reproducibility=strict`;
- `resource_estimator_version` и semantic execution environment: precision, device и другие факторы, только если они влияют на результат;
- упорядоченный по input `port_id` список bindings: output port источника и `node_hash` предшественника либо pinned `snapshot_id + group_path + variable` внешнего входа;
- `deterministic` и выходную semantic signature ноды.

В `node_hash` не входят `node_id`, `group_id`, позиции, названия, retries, service class, cluster name и placement, если они не меняют численный результат. При `deterministic=false` cache reuse по `node_hash` запрещён.

`GraphHashInput` содержит семантическую структуру корня и групп, node hashes, edges с IDs endpoints, exposures и placement. Порядок хранения nodes/groups/edges не влияет на hash: каноническая проекция сортирует их по стабильным IDs. `selected_outputs`, runtime credentials, manager queue state и `ExecutionSpec.created_at` не входят.

Hashes версионируются вместе с алгоритмом. Смена canonical projection требует нового `hash_algorithm`, golden vectors и явной политики cache compatibility.

`node_hash` не является уникальным Dask task key. Исполняемая идентичность имеет вид:

```text
(job_id, attempt, segment_id, node_id, output_port)
    ↔ Dask collection name / native task keys
```

MANAGER сохраняет это отображение в diagnostic plan. Dask генерирует chunk keys через публичный collection/tokenization API; MANAGER добавляет job/attempt/segment namespace и не создаёт вручную задачу на каждый чанк.

## NodeGraphQt ↔ WorkGraph

### Загрузка

1. `CoreClient` получает `WorkGraphView` вне GUI-потока.
2. View-model проверяет `(project_id, branch_id, graph_id, revision, generation)` и передаёт неизменяемый snapshot в GUI-поток.
3. Контроллер строит NodeGraphQt graph одной batch-операцией: сначала groups/nodes, затем exposures/edges, затем позиции и оформление из `Layout`.
4. Адаптер хранит отображения `node_id ↔ NodeGraphQt node`, `group_id ↔ GroupNode`, `(node_id, port_id) ↔ NodeGraphQt port`.
5. Пользовательский title не участвует в поиске объекта. При reconnect UI заново применяет snapshot и catch-up events.

### Редактирование

NodeGraphQt сигнал меняет только локальный draft. Контроллер преобразует действие в `GraphPatch` с текущей `expected_revision` и новым `command_id`, отправляет его через `CoreClient` и не объявляет доменное изменение успешным до ответа CORE. Подтверждённая ревизия обновляет view-model. Повторный сигнал из programmatic refresh подавляется адаптером, а не порождает новую команду.

`GroupNode` — визуальный адаптер `GroupSpec`; его `SubGraph` — адаптер `GroupSpec.subgraph`. Вход внутрь группы меняет видимый уровень холста и не является доменной командой. Exposed ports отображаются на границе GroupNode и связываются только через `ExposeGroup*`.

NodeGraphQt session/layout может использоваться как вспомогательный UI export, но не принимается CORE как `WorkGraph`. Undo/redo создаёт обратные patches с новыми `command_id` и актуальной `expected_revision`. После `REVISION_CONFLICT` UI показывает semantic diff и выполняет явный rebase.

### UI/AI parity

UI и AI используют общие:

- `WorkGraphView`, registry descriptors и JSON Schema;
- `GraphPatch`, operation payloads, limits и `expected_revision`;
- canonical serialization, hash vectors и semantic diff;
- ошибки валидации с `node_path`, `port_id` и `operation_index`.

AI Proposal получает `PENDING_APPROVAL`. Экран одобрения показывает diff по доменным операциям, а не по Qt object names или сериализованному Python. Одобрение проверяет CORE вместе с actor, revision и сроком действия Proposal.

## ExecutionSpec

После принятия `RunGraph` CORE закрепляет полный вход запуска:

```text
ExecutionSpec
├── schema_version
├── job_id, attempt, command_id, correlation_id
├── project_id, branch_id, graph_id, graph_revision, graph_hash
├── graph: WorkGraph
├── selected_outputs: Endpoint[]
├── pinned_inputs: DatasetRef[]          обязательный snapshot_id
├── manager_config_revision, manager_config
├── registry_revision, implementation_digests[]
├── cluster_profile_refs[]               без credentials
└── created_at
```

`attempt` назначает CORE. Повторная доставка сохраняет `(job_id, attempt)`; явный retry — новая CORE-команда и новый attempt. Внутренние Dask retries остаются внутри того же attempt.

`ExecutionSpec` неизменяем и самодостаточен для компиляции. MANAGER не перечитывает current graph и не подставляет более новые defaults. Все `IN` и внешние зависимости разрешаются в pinned `snapshot_id` до публикации в `WORK`. Недоступный snapshot или digest останавливает запуск до Dask-эффекта.

## Компиляция MANAGER

MANAGER выполняет детерминированную компиляцию одного frozen `ExecutionSpec`:

1. Проверить schema/hash, registry revision и implementation digests.
2. Раскрыть группы до leaf-level DAG.
3. Оставить ancestor closure от `selected_outputs`; остальные ноды получают `SKIPPED_CULLED`.
4. Проверить pinned inputs, semantic metadata и вычислить `node_hash` сверху вниз.
5. Запросить cache у CORE. Допустимое совпадение заменяет подграф на `DatasetRef` и даёт `SKIPPED_CACHED`.
6. Разрешить placement и оценить ресурсы из shape/chunks/dtype/params.
7. Разрезать DAG на сегменты по materialization и cluster/storage boundaries.
8. Построить для каждого сегмента ленивые xarray/Dask collections через `build()` нод.
9. Применить public `dask.annotate` и сформировать diagnostic mapping collections/outputs.
10. Материализовать требуемые outputs через нативную Icechunk/Dask интеграцию, выполнить commit и вернуть `NodeResult`.

### Раскрытие групп

Для каждой внешней связи `source → group.input` компилятор создаёт leaf edges от разрешённого `source` ко всем `GroupInputExposure.targets`. Для каждой внешней связи `group.output → target` источником становится `GroupOutputExposure.source`. Внутренние рёбра сохраняются. Групповые узлы исчезают из исполняемого DAG.

Раскрытие выполняется до проверки циклов и топологической сортировки. Цикл, проходящий через exposures, отклоняется так же, как цикл между нодами корня. В Dask попадают только листовые ноды и их chunk tasks.

### Сегменты и materialization

Обязательные границы:

- выход `OUT` или `TRANSFER`;
- `materialize=true`;
- смена Dask cluster;
- смена storage location, требующая отдельного snapshot;
- cache hit, заменяющий источник pinned `DatasetRef`.

Внутри сегмента ноды имеют один `Client` и соединяются лениво. Между сегментами передаются только `DatasetRef(snapshot_id=...)`; Dask Futures, xarray objects и массивы между кластерами не передаются. `segment_id` детерминированно вычисляется из frozen compile inputs и состава границ.

| Контур | Исполнение |
|---|---|
| Local | Один `LocalCluster/Client`; ленивая цепочка внутри сегмента; commit MANAGER |
| Cloud | Сегменты распределяются между Local и Cloud profiles; граница материализуется в STORAGE |
| Corp | Тот же compile plan с corporate profile, TLS/quotas и pinned images; отдельной доменной модели нет |

### Нативный Dask

Ноды используют `map_blocks`, `blockwise`, `map_overlap`, `apply_ufunc` и другие collection APIs. MANAGER не разворачивает чанки в собственный список `Client.submit` и не заменяет scheduler собственной очередью.

`dask.annotate(resources=..., priority=..., retries=...)` применяется при построении соответствующих operations. Смена устройства CPU ↔ GPU является границей стадии: внутри стадии все слои однородны по ресурсам, и Dask применяет к ней полную оптимизацию. Ресурсы задаются на уровне вызова (`Client.persist`/`Client.compute` с `resources=...`); модель стадий — ARCHITECT.md §8. Отключать оптимизацию (`optimize_graph=False`, `optimization.fuse.active=False`) допустимо только для диагностики. Приватные `HLGExpr`, `Expr` и внутренние scheduler structures не входят в контракт.

Dask выполняет culling, optimization, размещение, внутренние retries и вычисление порядка. Memory estimate используется MANAGER для admission и защиты от неподходящего профиля; она не объявляется жёстким per-task memory limit без поддерживающего механизма кластера.

## Icechunk и результаты

Для `xarray.Dataset` MANAGER использует `icechunk.xarray.to_icechunk`; для отдельных Dask arrays — `icechunk.dask.store_dask`, merge возвращённого `ForkSession` в управляющую session и последующий commit. `compute` kwarg этих API не подменяется самописным protocol.

MANAGER владеет writable session жизненного цикла сегмента. Workers участвуют только через нативный cooperative write; самостоятельные writer sessions и commits в нодах запрещены. Целевые chunks и regions выбираются так, чтобы write tasks не конфликтовали. Один атомарный commit на сегмент несёт метаданные `branch_id`, `graph_id`, `job_id`, `attempt`, `segment_id`, `group_ids`, `node_ids`, `output_ports`, `correlation_id` без секретов.

После commit MANAGER читает подтверждённый `snapshot_id` и помещает его в `DatasetRef` результата. Retry конфликта Icechunk не означает повтор численного графа автоматически: MANAGER применяет явную storage conflict policy, а неизвестный исход commit передаёт CORE как recoverable/unknown до сверки snapshot.

`NodeResult` идемпотентен по `(job_id, node_id, attempt)` и содержит только малые refs, stats, timings и error. Для промежуточной ленивой ноды `outputs` может быть пустым; terminal status такой ноды подтверждается завершением сегмента, а не отдельным `compute()` на каждую ноду.

## MLflow lineage

```text
Workspace ↔ ветка (<project_slug>-<branch_slug>)
Experiment ↔ graph/<graph_id>
Parent run ↔ job_id
Nested run ↔ листовая node_id + attempt
GroupSpec, node_path, branch_id, project_id ↔ теги seisflow.*
```

Группа не создаёт MLflow run только из-за наличия `GroupSpec`. Отдельный group run допустим для явной экспериментальной единицы с собственными параметрами и метриками, определённой контрактом.

Parent run содержит `graph_revision`, `graph_hash` и `correlation_id`. Nested runs содержат `attempt`, `node_hash`, `node_path`, `segment_id` и ссылки на входные/выходные snapshots. Runs на segment chunk, Dask task, block, trace или sample не создаются. MLflow заполняется проектором событий CORE и не участвует в машине состояний.

## Идемпотентность и recovery

- `GraphPatch`: CORE inbox по `command_id` + CAS по `expected_revision`; повтор возвращает сохранённый результат.
- Dispatch: MANAGER durable state по `(job_id, attempt)` до создания Dask/Icechunk эффекта; redelivery присоединяется к существующему execution record.
- Dask: повтор scheduler внутри attempt не создаёт новую доменную попытку.
- Commit: recovery сверяет execution record, Icechunk snapshot и `NodeResult` до повторной записи.
- Status: CORE дедуплицирует business key `(job_id, node_id, attempt)`; устаревший attempt не меняет текущее состояние.
- MLflow: projector ищет/связывает runs по domain tags и binding, повтор события не создаёт второй run.

MANAGER recovery не использует `client.who_has()` как доказательство успешного commit или доменного результата. Живой Dask state является диагностикой; источниками решения остаются Project DB, подтверждённые snapshots и durable execution records.

## Типизированные ошибки

Минимальный набор: `GRAPH_CYCLE`, `UNKNOWN_NODE_TYPE`, `UNKNOWN_PORT`, `PORT_TYPE_MISMATCH`, `REQUIRED_INPUT_MISSING`, `DUPLICATE_EDGE`, `GROUP_BOUNDARY_VIOLATION`, `GROUP_PORT_CONFLICT`, `PARAMS_INVALID`, `PLACEMENT_INVALID`, `REGISTRY_REVISION_MISMATCH`, `SNAPSHOT_NOT_PINNED`, `IMPLEMENTATION_DIGEST_MISMATCH`, `RESOURCE_ESTIMATE_UNAVAILABLE`, `COMPILE_FAILED`, `DAG_TOKENIZATION_FAILED`, `ICECHUNK_COMMIT_UNKNOWN`, `REVISION_CONFLICT`, `BACKPRESSURE`, `SPEC_TOO_LARGE`.

Ошибка содержит `error_code`, безопасные params, `operation_index`, `node_path` и `port_id`, где применимо. Traceback хранится по ref с ограничением размера и не попадает целиком в NATS/MLflow tags.

## Приёмка

- Golden: canonical JSON и hashes совпадают на всех поддерживаемых Python-рантаймах; порядок maps/sets, `title` и Layout не меняют semantic hash.
- Contract: round-trip `WorkGraph`, `GroupSpec`, `GraphPatch`, `WorkGraphView`, `ExecutionSpec`; отсутствие Python classes и секретов в wire payloads.
- Groups: fan-out input, fan-out output, required inputs, cross-group cycle, удаление exposures и полное раскрытие до leaves.
- CORE: atomic patch, CAS, duplicate command, HITL diff, immutable revision и frozen run spec.
- Compiler: ancestor culling, cache substitution, segment boundaries и отсутствие Futures между кластерами.
- Dask: сохранение resources после optimization, отсутствие per-chunk ручного планирования и корректная идентичность `(job, attempt, segment, node, output)`.
- Icechunk: cooperative write, один commit, pinned snapshots, conflict/crash recovery и отсутствие worker commits.
- UI: NodeGraphQt round-trip сохраняет IDs/edges/exposures, refresh не создаёт команды, reconnect начинается со snapshot+cursor.
- Parity: одинаковый patch от UI и AI даёт одинаковый доменный результат при одинаковых actor policy и revision.
- Tracking: parent/leaf runs, group tags, graph/node hashes, snapshot lineage и duplicate event safety.
