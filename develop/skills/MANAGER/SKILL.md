---
name: MANAGER-builder
description: MANAGER SeisFlow как компилятор WorkGraph и адаптер Dask Distributed — frozen ExecutionSpec, durable execution journal, раскрытие GroupSpec, node_hash cache, сегментация Local/Cloud/Corp, нативные Dask collections/annotations, Icechunk cooperative writes, отмена, recovery, метрики и telemetry targets. Загружать при работе в /manager и с manager_config.
---

# MANAGER-builder

## Границы

- MANAGER компилирует immutable `ExecutionSpec`, владеет `distributed.Client` и кооперативной записью Icechunk.
- MANAGER не планирует chunk tasks сам: размещение, очередь внутри кластера, приоритеты и повторы вычислений выполняет scheduler Dask.
- MANAGER не меняет Project DB и доменный граф. Результаты поступают в CORE как `NodeResult`, `NodeMetricBatch` и типизированные статусы.
- MANAGER не пишет в MLflow. CORE projector создаёт runs и bindings.
- Только MANAGER инициирует materialization и commit Icechunk. Ноды и workers не выполняют самостоятельный commit.

## Кластеры

- Профили — `/settings/manager/clusters.json`: `local` (`LocalCluster(n_workers, threads_per_worker, memory_limit, resources, dashboard_address="127.0.0.1:0")`), `cloud:<name>`, `corp:<name>` (scheduler address, TLS `distributed.security.Security`).
- Один `Client` на активный профиль создаётся асинхронно (`Client(..., asynchronous=True)`) в цикле MANAGER.
- Масштабирование поддерживающих кластеров — `cluster.adapt(minimum=..., maximum=...)`.
- Перед segment dispatch проверяются workers, resources, versions и implementation compatibility; отсутствие ресурсов даёт `WAITING_FOR_RESOURCES`.
- Credentials разрешаются из сейфа по profile ref и не попадают в `ExecutionSpec`, compile plan, logs или telemetry targets.

## manager_config

```text
placement_default     {cluster, location}
service_class         high | medium
limits                {wall_time, memory_per_worker, cpu, gpu}
parallelism           max_concurrent_segments, max_concurrent_jobs
retries               Dask retries внутри attempt
survey_order          порядок профилей съёмки
```

`manager_config_revision` и полный config закреплены в `ExecutionSpec`. Настройки retries/service class не входят в `node_hash`. Device/precision входят только если меняют численный результат.

## Очереди и execution journal

- Отдельные durable pull consumers обслуживают `work.dispatch.high` и `work.dispatch.medium`; доля выборки задаётся настройками.
- `work.cancel` обрабатывается отдельным consumer без ожидания класса обслуживания.
- MANAGER ведёт собственный journal `/db/manager.sqlite`. Это runtime execution state, не доменная истина и не вторая Project DB.

Уникальный ключ записи: `(job_id, attempt)`; запись дополнительно содержит `spec_digest`. Повтор с другим digest возвращает `EXECUTION_SPEC_CONFLICT`.

```text
RECEIVED → COMPILING → COMPILED → RUNNING → COMMITTING
         → RESULTS_PUBLISHED | FAILED | CANCELLED
```

Перед Dask-эффекта MANAGER сохраняет immutable compile plan и deterministic `segment_id`. Журнал хранит состояние сегментов, message IDs и подтверждённые output refs. Redelivery с тем же spec присоединяется к текущей стадии или повторяет публикацию с теми же IDs.

JetStream `in_progress()` используется во время работы. Dispatch подтверждается после durable `RESULTS_PUBLISHED`/terminal state. Повторная публикация безопасна для CORE по message ID и `(job_id, node_id, attempt)`.

## Компиляция

Компилятор — чистая детерминированная функция от `ExecutionSpec`, registry snapshot и cache decisions:

1. Проверить schema, `graph_hash`, registry revision и implementation digests.
2. Раскрыть `GroupSpec` до leaf-level DAG.
3. Выбрать ancestor closure `selected_outputs`; остальные ноды пометить `SKIPPED_CULLED`.
4. Проверить pinned inputs и вычислить `node_hash` топологически.
5. Запросить `core.query.node_cache`; допустимый deterministic hit заменяет источник на `DatasetRef` и даёт `SKIPPED_CACHED`.
6. Разрешить placement и вызвать resource estimators по input metadata.
7. Построить materialization и cluster/storage boundaries, затем deterministic segments.
8. Вызвать `build()` каждой ноды с `BuildContext` и соединить ленивые xarray/Dask collections.
9. Применить `dask.annotate` и сохранить mapping `(job_id, attempt, segment_id, node_id, output_port)` к collection names/native keys.
10. Сохранить compile plan до первого submit/write.

Компилятор не читает current graph, не вызывает `compute()` на этапе построения и не создаёт собственный граф словарей на каждый чанк.

### Раскрытие групп

External `source → group.input` отображается на каждый internal target exposure. External `group.output → target` получает источник из внутреннего output exposure. Внутренние рёбра сохраняются, GroupNode исчезает. Ацикличность проверяется на полном leaf-level DAG до compile plan.

Группа не получает Dask task или MLflow run только по факту группировки. `group_id/node_path` сохраняются как lineage metadata листовой ноды.

### Сегменты и materialization

Граница обязательна для `OUT`, `TRANSFER`, `materialize=true`, смены cluster, смены требующей отдельного snapshot storage location и cache substitution.

Внутри сегмента используется один `Client`; ноды соединяются лениво без промежуточного compute. Между сегментами передаются только `DatasetRef(snapshot_id=...)`. Futures, device objects, xarray collections и массивы между кластерами запрещены.

**Стадия** — максимальная связная часть сегмента с одним устройством и одним набором ресурсов. Смена устройства CPU ↔ GPU — граница стадии. Стадии сегмента выполняются последовательно одним клиентом: каждая стадия, кроме последней, завершается `Client.persist(..., resources=...)`, результат остаётся в памяти и spill-области кластера; последняя стадия записывается в Icechunk и закрывается единым commit сегмента. Если оценка межстадийных данных превышает квоту памяти и spill, граница стадии превращается в границу сегмента с материализацией.

`segment_id` вычисляется из spec identity, состава нод, boundaries и implementation inputs. Повторная компиляция того же spec даёт те же segment IDs. Порядок обхода и сортировки зафиксирован.

## Нативный Dask

- Использовать `map_blocks`, `blockwise`, `map_overlap`, `apply_ufunc`, collection tokenization и `Client.compute` через public API.
- Приватные `HLGExpr`, `Expr` и внутренние scheduler structures не использовать.
- Применять `with dask.annotate(resources=..., priority=..., retries=...)` к operations соответствующей ноды.
- Сохранять Dask optimization/culling. Не отключать оптимизации глобально и не отключать `optimization.fuse.active` как способ сохранить ресурсы.
- Смена устройства CPU ↔ GPU — граница стадии. Внутри стадии все слои однородны по ресурсам; ресурсы задаются на уровне вызова `Client.persist`/`Client.compute` с `resources=...`. Модель стадий и наблюдения по `dask 2026.8.0` — ARCHITECT.md §8.
- `node_hash` используется для cache/reuse и диагностики, но не как единственный task key. Namespace исполнения включает job/attempt/segment; chunk keys генерирует Dask.
- Memory estimate ограничивает admission и план; CPU/GPU/resources работают через поддерживаемую конфигурацию workers.

High/medium service class отображается в Dask priority. Вытеснение уже запущенных задач не гарантируется. Dask retries не создают новый доменный attempt.

## Исполнение сегментов

MANAGER соблюдает зависимости сегментов и `max_concurrent_segments/jobs`; внутри сегмента параллелизмом управляет Dask. MANAGER не дублирует scheduler очередь.

Перед submit сегмент переводится в журнале в `RUNNING`. Для входящих в него нод публикуются стартовые события. Промежуточные ленивые ноды получают terminal result после подтверждённого завершения сегмента; отдельный `compute()` на каждую ноду запрещён.

Готовность отслеживается через async Client/Futures или awaitable адаптера записи. Блокирующий native вызов выполняется через `asyncio.to_thread` с ограничением и watchdog. В Futures возвращаются только малые metadata/stats; массивы не возвращаются.

Ошибка преобразуется в `NodeResult.error{error_code, params, traceback_ref}`. `fire_and_forget` не используется для операций, влияющих на результат.

## Icechunk commit

Для `xarray.Dataset` использовать `icechunk.xarray.to_icechunk`. Для Dask arrays использовать `icechunk.dask.store_dask`, merge возвращённого `ForkSession` в управляющую session и commit в MANAGER. Не использовать distributed `Dataset.to_zarr`/`Array.to_zarr` как обходной путь.

MANAGER владеет writable session и стадиями:

1. Создать/проверить target layout и непересекающиеся write regions.
2. Перевести сегмент в `COMMITTING` в журнале.
3. Завершить cooperative Dask write и merge remote session.
4. Выполнить один commit на сегмент с метаданными `branch_id`, `graph_id`, `job_id`, `attempt`, `segment_id`, `group_ids`, `node_ids`, `output_ports`, `correlation_id`.
5. Сохранить подтверждённый `snapshot_id` и сформировать `DatasetRef` в journal/NodeResult.

Конфликт решается явной Icechunk conflict/rebase policy только для доказанно совместимых изменений. При неизвестном исходе MANAGER сверяет snapshot/ancestry до повторной записи и возвращает `ICECHUNK_COMMIT_UNKNOWN`, если успех не подтверждён. Численный граф не повторяется автоматически из-за одного только commit timeout.

## Результаты и кэш

`NodeResult` содержит `(job_id, node_id, attempt)`, `segment_id`, `node_hash`, status, малые output refs/stats/timings/error. `mlflow_run_id` отсутствует.

Cache query выполняется по `node_hash` только для `deterministic=true` с совместимым implementation/hash algorithm и подтверждённым `snapshot_id`. Hit возвращает `SKIPPED_CACHED`; hit не является Dask Future и не переносится между кластерами.

Terminal statuses всех выбранных/исполняемых нод сохраняются в journal до ack dispatch. `SKIPPED_CULLED` выдаётся нодам вне ancestor closure и не считается ошибкой.

## Отмена

По `work.cancel`:

1. Проверить `(job_id, attempt)` и сохранить cancel requested в journal.
2. Установить `distributed.Event` из `RuntimeSpec.cancel_event_name`.
3. Вызвать `client.cancel(futures)` для ещё не завершённых collections.
4. Дождаться безопасной остановки block functions и закрытия операций записи.

Если cooperative commit уже начался, MANAGER завершает или однозначно сверяет его исход. Подтверждённый snapshot сохраняется в refs; `NodeResult` получает `CANCELLED` с этими refs, если они относятся к завершённому output. Неизвестный исход не маскируется успешной отменой.

## Прогресс и метрики

- Прогресс агрегируется по job/segment/node и публикуется в Core NATS `progress.<job>` с частотой `/settings/manager/progress.json`.
- WorkerPlugin отправляет малые bounded `WorkerMetricBatch` в Core NATS `work.metrics`; subject не содержит job/node IDs.
- MANAGER проверяет allowlist и execution identity, коалесцирует samples в `NodeMetricBatch` и публикует в durable `STATUS`.
- Потеря неподтверждённого realtime sample допустима и отражается `dropped_count`; инфраструктурные samples в `work.metrics` не отправляются.
- Ни worker, ни MANAGER не пишут метрики нод напрямую в MLflow или Pushgateway.

MLflow получает принятые CORE batches через projector. Prometheus получает инфраструктуру независимо.

## Telemetry targets

MANAGER публикует для MONITORING file-based service discovery targets scheduler/workers/dashboard по активным cluster profiles. Targets содержат address, role, cluster profile, scheme и health metadata без credentials.

`job_id`, `run_id`, `node_hash`, `correlation_id`, task key и dataset path не добавляются в infrastructure labels. CORE владеет `JobTelemetryBinding`; MANAGER предоставляет только cluster/target facts.

Dask dashboard и `/metrics` доступны только loopback/private network. MONITORING не использует telemetry для управления заданием.

## Recovery

После рестарта MANAGER:

1. Читает journal и повторно проверяет spec digest.
2. Для `COMPILING` повторяет чистую компиляцию и сравнивает deterministic plan.
3. Для `RUNNING` пересчитывает незавершённые сегменты: подтверждённого коммита ещё нет. Сверка с состоянием планировщика не используется как доказательство результата; живой Dask — только диагностика.
4. Для `COMMITTING` сверяет Icechunk snapshots/ancestry и output layout до повторной записи.
5. Для `RESULTS_PUBLISHED` повторно публикует сохранённые результаты при redelivery или подтверждает dispatch.

`client.who_has()`/`client.processing()` помогают найти живые задачи, но не доказывают commit и не меняют доменный статус. Сироты с корректным execution namespace отменяются по команде CORE. Неизвестные задачи другого application/tenant не затрагиваются.

## Тесты

- Compile golden: groups expansion, ancestor culling, hashes, segment IDs, cache substitution и deterministic plan на повторе.
- Contract: frozen spec, отсутствие current-graph read, `NodeResult` business keys и отсутствие MLflow fields.
- Dask: resources/priority/retries после optimization, native culling, worker loss и отсутствие ручного per-chunk submit.
- Journal fault: crash до/после compile, submit, write, merge, commit, result publish, journal mark и JetStream ack.
- Icechunk: cooperative Dataset/array writes, один commit, conflict, unknown outcome, pinned snapshots и запрет worker commits.
- Cancel: до submit, во время blocks, во время write/commit и при redelivery.
- Metrics: bounded worker batches, duplicate `batch_id`, dropped samples и отсутствие infra/high-cardinality labels.
- Local/Cloud/Corp: boundary snapshots, отсутствие cross-cluster Futures, profile TLS/digests и telemetry target isolation.
