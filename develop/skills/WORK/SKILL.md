---
name: WORK-builder
description: Математика нод SeisFlow и среда Dask-воркеров — локальный NodeRegistration, чистые ленивые build-функции над xarray/Dask, BuildContext/TaskContext, ресурсы, блочные алгоритмы и GPU, ограниченные метрики WORK→MANAGER, WorkerPlugin и Podman-образ. Загружать при работе в /proc и /work.
---

# WORK-builder

## Registry и wire contract

Python registry в `/work` хранит локальную регистрацию:

```python
class NodeRegistration:
    descriptor: NodeTypeDescriptor
    params_model: type[BaseModel]
    build: Callable[..., Mapping[str, xr.Dataset]]
    estimate_resources: ResourceEstimator
    rechunk: RechunkRequest | None
```

`NodeTypeDescriptor` — переносимый contract с `node_type`, `node_schema_version`, JSON Schema params, ports, defaults, resources constraints, `deterministic`, `materialize`, metric names, implementation digest и `resource_estimator_version`.

`params_model`, `build` и estimator не передаются через NATS, MCP или Project DB. MANAGER и CORE разрешают их только из доверенного registry по `(node_type, node_schema_version, registry_revision, implementation_digest)`.

`deterministic` обязателен и не имеет безопасного default. `materialize=true` требует сохранения выхода. `rechunk` описывает необходимое преобразование, которое MANAGER вставляет явно в план.

## BuildContext и ленивая нода

```python
def build(
    inputs: Mapping[str, xr.Dataset],
    params: Params,
    ctx: BuildContext,
) -> Mapping[str, xr.Dataset]:
    """Возвращает ленивые выходы без compute, persist и записи в STORAGE."""
```

MANAGER вызывает `build()` при компиляции сегмента. `BuildContext` содержит:

- `job_id`, `node_id`, `attempt`, `segment_id`, `correlation_id`;
- immutable input/output metadata и semantic registry view;
- logger без секретов;
- serializable `RuntimeSpec` с execution identity и `cancel_event_name`.

`BuildContext` не содержит worker device, Dask Future, writable Icechunk session, MLflow client, `report_metric` или живой cancellation object. Нода не выбирает кластер самостоятельно.

Нода не вызывает `compute()`/`persist()`, не обращается к NATS/MLflow, не открывает writer session Icechunk и не выполняет commit. Входные `DatasetRef` всегда закреплены `snapshot_id`; между кластерами MANAGER передаёт только snapshots.

## TaskContext на worker

Долгая block function получает `RuntimeSpec` как малый serializable объект. Внутри worker вызывается `TaskContext.from_worker(runtime_spec)`, реализованный в `/work/runtime.py`:

```text
TaskContext
├── device             выбран на текущем worker
├── cancel_token       адаптер distributed.Event из RuntimeSpec
├── report_metric      bounded aggregator текущего worker
└── logger             execution identity + correlation_id
```

`TaskContext` создаётся в задаче и не передаётся между задачами/кластерами. WorkerPlugin предоставляет read-only storage clients, device selection, cancellation adapter и aggregator. Глобальный mutable singleton контекста не используется; параллельные блоки различаются по `RuntimeSpec`.

Block function не возвращает device objects. Массивы переносятся на устройство внутри блока и возвращаются в поддерживаемом Dask representation.

## Контроль инвариантов

- Регистратор выполняет статическую проверку запрещённых импортов и вызовов: Icechunk write/commit, MLflow, NATS, `compute`, `persist`, скрытый `rechunk`.
- Статическая проверка дополняется runtime-тестом с запрещёнными адаптерами и integration-тестом чистоты; она не считается доказательством корректности динамического кода.
- Тесты подтверждают, что `BuildContext` не требует worker и что `RuntimeSpec` сериализуется без device/client/session.
- Нарушение блокирует регистрацию с типизированным `error_code`.

## Ресурсы и память

- `ResourceRequest` содержит CPU, GPU и memory bytes с документированными единицами.
- `estimate_resources(input_metadata, params) -> ResourceRequest` использует форму, размеры, dtype, chunks, overlap и параметры.
- MANAGER валидирует оценку против профиля кластера до dispatch. Невозможность безопасной оценки даёт `RESOURCE_ESTIMATE_UNAVAILABLE`.
- Memory estimate используется для admission и выбора безопасного плана; она не считается жёстким per-task limit без поддержки кластера.
- Runtime memory telemetry не изменяет оценку задним числом и не создаёт автоматический domain retry с неподходящими ресурсами.
- Chunking и GPU transfer оцениваются совместно в PERFORMANCE-expert; нода объявляет требования к доступу, MANAGER/STORAGE выбирают план.

## Блочные алгоритмы

- Поэлементные и потрассовые операции используют `xr.apply_ufunc(..., dask="parallelized")` или `da.map_blocks`.
- Оконные фильтры используют `da.map_overlap`; глубина перекрытия входит в params и resource estimate.
- Свёртки и редукции используют `da.blockwise`/`da.reduction`.
- Долгие блоки кооперативно проверяют `TaskContext.cancel_token` на безопасных границах.
- Нода не создаёт отдельную задачу `Client.submit` на каждый чанк: collection API формирует нативный Dask graph.

## GPU и детерминизм

- Математика процедур строится на `pylops` (default-зависимость и профиль `--worker`): операторы обработки нативны и составляют основу вычислений. Собственные GPU-ядра пишутся на `torch` (CUDA и MPS); GPU-бэкенд операторов `pylops` — `cupy` (только NVIDIA на Linux и Windows). Выбор GPU-фреймворка входит в `implementation_version`.
- GPU-нода объявляет ресурс `GPU`; workers получают соответствующий resource limit.
- Недетерминированные GPU-редукции и операции с нефиксированным порядком суммирования помечаются `deterministic=false`.
- Для `deterministic=true` тесты сравнивают порядок блоков и повторные запуски. Для допустимо недетерминированных нод фиксируются numerical tolerance и запрет cache reuse.
- Device и precision входят в `node_hash`, если влияют на результат; название кластера и retry policy не входят.
- Если запрошено устройство `gpu`, а оно недоступно или нода его не поддерживает: при `strict_device=True` — отказ `DEVICE_UNAVAILABLE`; иначе — явный резерв на CPU с предупреждением `DEVICE_FALLBACK`, фактическое устройство записывается в `NodeResult`, `node_hash` считается по фактическому устройству. Резервное выполнение на CPU никогда не помечается как `gpu`.

## live_mask

- Нода обязана пропускать мёртвые трассы по `live_mask`: не обрабатывать, не обнулять и не удалять их. Правила — SEISMIC-expert; тест каждой процедуры включает 50 % мёртвых трасс.

## Метрики нод

`TaskContext.report_metric` предназначен только для численных метрик уровня ноды/итерации из `metric_names`.

```text
WORK block/task → bounded worker aggregator → MANAGER NodeMetricBatch
               → CORE event_log/outbox → MLflow projector
```

- WORK не пишет в MLflow напрямую. MANAGER не передаёт инфраструктурные samples через `NodeMetricBatch`.
- Агрегировать по `(job_id, node_id, attempt, metric_name, step)`; значения и размер batch ограничены контрактом.
- WorkerPlugin отправляет малый bounded `WorkerMetricBatch` в Core NATS `work.metrics` не чаще интервала `/settings/work/metrics.json`; MANAGER проверяет его и формирует durable `NodeMetricBatch`. Subject не содержит job/node IDs.
- Переполнение локального буфера коалесцируется с явным `dropped_count`; потеря неподтверждённого realtime batch допустима.
- Метрики на каждую трассу, sample или Dask block запрещены. Не помещать `correlation_id`, dataset path и task key в имя метрики.
- `step` монотонен в пределах attempt. Повтор batch идемпотентен по стабильному `batch_id`.
- Потеря последнего неподтверждённого realtime sample допустима; она не меняет доменный результат. MLflow projection восстанавливается из durable событий.

## Среда воркера

- `WorkerPlugin` настраивает logging QueueHandler, лимиты нативных потоков, `TaskContext` factory и read-only клиенты хранилищ без секретов в контрактах.
- `NannyPlugin` задаёт environment до старта worker. Лимиты Dask и BLAS согласованы с `/settings/manager/threads.json`.
- Клиентский кэш ограничен lifetime worker, проверяется после ошибки и закрывается при остановке. Независимые writer-сессии Icechunk запрещены.
- Ingest workers используют `INGEST` и поддерживаемую Dask конфигурацию процессов; поведение daemon/nanny проверяется на всех ОС матрицы.
- Dask scheduler/workers публикуют нативные `/metrics`; WORK не создаёт собственный Prometheus registry для тех же показателей.

## Ноды MVP

| Нода | Назначение |
| --- | --- |
| `IN` | Лениво открывает `DatasetRef` по `snapshot_id` |
| `OUT` | Объявляет обязательную материализацию выхода |
| `TRANSFER` | Переносит набор через snapshots между площадками |
| `IMPORT_SGY` | Импортирует SEG-Y в MDIO (правила — STORAGE-manager) |
| `EXPORT_SGY` | Экспортирует MDIO в SEG-Y напрямую из Icechunk |
| `SORT` | Пересортировка трасс по ключам заголовков с пересборкой сетки |
| `MATH` | Сложение, вычитание, умножение на коэффициент |
| `FFT` | Одномерное и двумерное преобразование |
| `BPFILTER` | Полосовой фильтр с аналитическим эталоном |

`MATH`, `FFT` и `BPFILTER` имеют реализации CPU и GPU по правилам ARCHITECT.md («Процедуры, pylops и устройства»). Спецификации и допуски — SEISMIC-expert.

MANAGER использует `icechunk.xarray.to_icechunk` для Dataset или `icechunk.dask.store_dask` для arrays, merge/cooperative session и единый commit. Нода только формирует ленивые outputs.

## Образ вычислителя

- `/work/Containerfile` собирает воспроизводимый образ из `uv.lock` и `/proc`.
- Digest образа входит в `implementation_version` и `node_hash`.
- Версии Python, Dask, distributed и численных библиотек проверяются через `client.get_versions(check=True)`; несовместимость возвращает `WORKER_VERSION_MISMATCH`.

## Тесты

- Numerical: NumPy reference против Dask multi-block, overlap boundaries, units/dtype, NaN/Inf и dead traces.
- Context: build выполняется без worker, `RuntimeSpec` round-trip, `TaskContext` только на worker, параллельные execution identities изолированы.
- Determinism: повторы и перестановка порядка блоков; отдельные GPU tolerance tests.
- Resource: estimator на малых/больших входах, pre-dispatch rejection и OOM/fault injection.
- Contract: запрет прямых MLflow/NATS/Icechunk writes, snapshot pinning и cluster-boundary materialization.
- Metrics: allowlist, bounded batch, коалесцирование, `dropped_count`, duplicate `batch_id` и отсутствие per-block cardinality.
- Platform: ingest/nanny lifecycle на Linux, Windows и macOS.
