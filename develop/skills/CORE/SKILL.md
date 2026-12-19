---
name: CORE-builder
description: Kernel-daemon SeisFlow без Qt — актор мутаций, HITL и авторизация, атомарный GraphPatch, immutable WorkGraph revisions и ExecutionSpec, семантическая валидация DAG/GroupSpec, машина состояний заданий, Project DB inbox/outbox, NATS JetStream, backpressure, watchdog и recovery. Загружать при любой работе в /core.
---

# CORE-builder

## Границы

- Kernel — единственный писатель доменного состояния Project DB. Остальные части изменяют его только через Proposal/Command.
- Kernel не импортирует Qt, Dask, VTK и не выполняет запись Icechunk. Чтение метаданных Icechunk допускается для мандатов и проверки `snapshot_id`.
- MONITORING получает только read-only `JobTelemetryBinding`; kernel не запрашивает Prometheus, Dask Dashboard или MLflow ради telemetry-ответа.
- Kernel переживает закрытие UI. UI, консоль и AI используют одни контракты и политики.
- NodeGraphQt graph и Dask task graph не хранятся как доменное состояние. Kernel владеет `WorkGraphRevision`, current pointer, jobs и immutable `ExecutionSpec`.

## Процесс и конкурентность

- Один процесс `seisflow-core`, один `asyncio`-цикл и один `KernelActor` для мутаций.
- `KernelActor` читает bounded `asyncio.Queue`; размер и таймауты задаются в `/settings/core/kernel.json`.
- Сетевые handlers валидируют envelope и ставят команду в очередь. Полная очередь немедленно возвращает типизированный `BACKPRESSURE`; бесконечное ожидание места запрещено.
- Синхронный SQLAlchemy вызывается через `asyncio.to_thread` внутри актора. Следующая мутация начинается после завершения текущей транзакции.
- Чистая ресурсоёмкая graph validation выполняется через `asyncio.to_thread` последовательно внутри актора и не пересекается с другой мутацией. Параллельный второй актор для ускорения запрещён.
- Read-only запросы используют отдельные сессии, пул и лимиты; они не проходят через актор.
- UI коалесцирует интерактивное редактирование. Kernel не обязан обрабатывать событие на каждое движение мыши.

### Watchdog транзакции и validation

- Настраивать driver/busy timeout, бюджет graph validation и бюджет транзакции. Отмена `asyncio.to_thread` не считается остановкой потока.
- При превышении watchdog kernel помечает mutation path нездоровым, прекращает приём новых мутаций и завершает процесс под контролем супервизора. Параллельный актор не запускается, пока старая операция может завершиться.
- После рестарта inbox, CAS и recovery определяют фактический результат. Клиент повторяет команду с тем же `command_id` только по политике retry.

## Входы и read API

| Вход | Механизм | Семантика |
|---|---|---|
| Proposal/Command UI/AI | `nats.micro` `core.cmd.<aggregate>` | `CommandResult` после durable outcome |
| Approval | `core.cmd.approval` | Только authenticated human actor |
| `NodeResult`, `NodeMetricBatch`, статусы MANAGER | durable pull `core-status` на `STATUS` | Inbox-дедупликация по message id и бизнес-ключу |
| Граф и registry view | `core.query.graph`, `core.query.registry` | `WorkGraphView`, snapshot+cursor |
| Cache query | `core.query.node_cache` от MANAGER | Read-only поиск допустимого `node_hash` |
| Мандаты VIEWER | `core.mandate.issue/refresh` | Короткий TTL и аудит |
| Binding для MONITORING | `core.query.telemetry_binding` | Read-only `JobTelemetryBinding`, без секретов |
| Health | `$SRV.PING/INFO/STATS` | Диагностика процесса, не доменный статус |

## GraphPatch и семантическая валидация

`GraphPatch` применяется к копии графа текущей `WorkGraphRevision`. Kernel выполняет операции по порядку, проверяет structural preconditions каждой операции и валидирует итоговый граф:

1. Registry содержит каждый `node_type/node_schema_version`; params проходят локальную pydantic-модель и нормализуются.
2. IDs и endpoints существуют; типы, units/dtype и cardinality портов совместимы.
3. Отсутствуют duplicate edges, самопетли, скрытые cross-level edges и незаполнённые required inputs.
4. `GroupSpec` exposures корректны; group input имеет допустимый fan-out, group output — один внутренний source.
5. Полный leaf-level DAG после раскрытия групп ацикличен, включая пути через exposures.
6. Placement совместим с `manager_config` и разрешёнными profiles без запроса к живому Dask scheduler.
7. Число операций, нод, рёбер, exposures и размер params находятся в лимитах.

Чистый validator использует immutable registry snapshot и не обращается к NATS, Dask, MLflow или UI. Ошибка содержит `operation_index`, `node_path` и `port_id`, где применимо, и отклоняет весь patch.

Успешная транзакция сохраняет новую immutable `WorkGraphRevision`, вычисляет `graph_hash`, обновляет current pointer через CAS и записывает событие/outbox. `SetTitle` создаёт ревизию без изменения semantic hash. `SetLayout` — коалесцированная запись оформления по правилу last-writer-wins: она не создаёт ревизию, не меняет `graph_hash` и не сдвигает `expected_revision`. История ревизий не перезаписывается.

## RunGraph и frozen ExecutionSpec

`RunGraph` — отдельная команда с `expected_revision`, selected outputs и launch profile. Kernel:

1. Проверяет авторизацию, HITL, CAS и достижимость selected outputs.
2. Закрепляет все внешние `DatasetRef` на обязательные `snapshot_id` и проверяет metadata.
3. Фиксирует `graph`, revision/hash, manager config, registry revision, implementation digests и cluster profile refs.
4. Назначает `job_id` и `attempt`; повтор dispatch сохраняет их, явный retry является новой командой.
5. В одной транзакции сохраняет job и immutable `ExecutionSpec`, событие и outbox `WORK`.

Kernel не меняет spec после commit. MANAGER не читает current graph или новые defaults для этого запуска. Секреты разрешаются MANAGER локально по profile refs и в spec не попадают.

## Транзакция команды

В одной последовательной операции актора:

1. Валидировать envelope, payload, `schema_version` и ограничения размера.
2. Вывести actor из authenticated session и проверить авторизацию.
3. Применить политику источника: AI Proposal без одобрения получает `PENDING_APPROVAL`.
4. Вставить `command_id` в inbox; повтор возвращает сохранённый результат.
5. Загрузить агрегат и выполнить CAS по `expected_revision`; конфликт возвращает `REVISION_CONFLICT`.
6. Для graph/run выполнить чистую semantic validation и сформировать immutable revision/spec.
7. Записать доменное состояние, событие и outbox с уникальными `message_id`.
8. Выполнить commit; отправить ответ только после durable outcome.

`NodeMetricBatch` ограничивается контрактом и частотой. Инфраструктурная телеметрия в эту транзакцию не входит.

## Outbox publisher

- Отдельная asyncio-задача читает outbox по возрастанию id пачками ограниченного размера.
- Публикация использует `Nats-Msg-Id = message_id`; JetStream дедупликация действует в пределах настроенного `duplicate_window`.
- `published_at` отмечается после `PubAck`; retention опубликованных строк задаётся настройками.
- Сбой между commit, publish и отметкой закрывается повторной обработкой. Идемпотентность получателя обязательна независимо от окна дедупликации.

## Топология JetStream

| Stream | Subjects | Retention | Потребители |
|---|---|---|---|
| `EVENTS` | `evt.<project>.<aggregate>.<type>` | limits | UI cursor/catch-up, durable MLflow projector |
| `WORK` | `work.dispatch.high/medium`, `work.cancel` | workqueue | MANAGER durable pull |
| `STATUS` | `status.<job>.<node>` | workqueue | `core-status` |
| `DLQ` | `dlq.<source_stream>` | limits | оператор и replay-утилита |

- KV `PROJECTIONS` — восстановимый кэш, который пишет только kernel после commit. TTL, очистка и rebuild задаются конфигурацией.
- UI получает snapshot проекции и затем catch-up с подтверждённой revision/cursor. Полное чтение `EVENTS` с начала при каждом подключении запрещено.
- Realtime-прогресс использует Core NATS `progress.<job>` и не участвует в восстановлении.
- Streams/consumers декларативно описаны в `/settings/broker/streams.json` и идемпотентно согласуются при старте.

## Политики

- HITL: человек применяет разрешённую команду сразу; AI ждёт одобрения. Автоодобрение допускается только для read-only tools и явно перечисленных операций.
- Approval содержит semantic diff того же `GraphPatch`, actor и base revision. Kernel повторно проверяет права, срок, revision и payload.
- Конфликты ревизий возвращают `REVISION_CONFLICT`; last-writer-wins запрещён.
- `WAITING_FOR_HUMAN` — состояние задания для доменных checkpoints. Resume/cancel являются отдельными командами с CAS и аудитом.
- Optuna V2 фиксирует `base_revision`; применение результата проходит HITL.
- Просроченный Proposal получает `EXPIRED` по настроенной политике.

## Машина состояний заданий

Основная цепочка: `SUBMITTED → VALIDATED → QUEUED → DISPATCHED → RUNNING → COMMITTING → SUCCEEDED`.

Ветки: `WAITING_FOR_RESOURCES`, `WAITING_FOR_HUMAN`, `RETRY_WAIT`, `PARTIALLY_FAILED`, `FAILED`, `CANCEL_REQUESTED → CANCELLING → CANCELLED`.

- Таблица переходов декларативна; недопустимый переход возвращает `InvalidTransition`.
- Терминальный статус выводится только из durable фактов CORE, а не из Prometheus, MLflow или realtime-прогресса.
- `SKIPPED_CACHED` и `SKIPPED_CULLED` являются допустимыми результатами ноды и не означают вычислительный сбой.
- Отмена начинается с durable `CANCEL_REQUESTED`; `CANCELLED` фиксируется после подтверждения MANAGER.
- Повтор терминального `(job_id, node_id, attempt)` подтверждается без эффекта. Старый attempt не меняет текущее состояние.

## Супервизор и recovery

- Local запускает `nats-server`, Project DB migrations, CORE, затем независимые Tracking/MONITORING и MANAGER. Недоступность необязательной проекции не блокирует mutation path.
- Дочерние процессы перезапускаются с ограниченной экспоненциальной задержкой; состояние процесса публикуется в `PROJECTIONS`.
- Recovery сверяет незавершённые задания Project DB с durable execution records MANAGER, подтверждёнными snapshots и фактическими задачами Dask. `who_has()` не доказывает commit или доменный успех.
- MANAGER дедуплицирует redelivery по `(job_id, attempt)` до нового Dask/Icechunk эффекта.
- Во время недоступности kernel клиенты показывают последнюю проекцию как устаревшую. VIEWER использует мандат только до истечения TTL.
- При закрытии UI активные задания отменяются или продолжаются по выбору пользователя; recovery не зависит от истории UI.

## Хранилища и нагрузка

- SQLite настраивается для локальной однопроцессной записи; lock/busy timeout, WAL и ограничения транзакций фиксируются конфигурацией и тестами целевых ОС.
- Project DB, MLflow DB, MANAGER journal и JetStream не размещаются на сетевых дисках в Local.
- Нагрузочные тесты измеряют graph patches, semantic validation, STATUS fan-in и длительность транзакций. Превышение бюджета очереди является наблюдаемой деградацией.

## Тесты

- Unit: graph validator, nested exposures/cycles, atomic patch, immutable revisions, frozen spec, переходы, HITL, CAS и inbox.
- Contract: `WorkGraphView`, `ExecutionSpec`, read API, `NodeResult`, `NodeMetricBatch`, `JobTelemetryBinding`, ошибки и schema compatibility.
- Fault: crash на каждой границе commit/publish/mark/ack, зависание БД/validator, redelivery и повторный запуск MANAGER.
- Integration: реальные NATS и SQLite/PostgreSQL; reconnect UI начинается со snapshot+cursor; одинаковый UI/AI patch даёт одинаковый доменный результат.
- Performance: большой вложенный граф, серия patches, длинная история проекта, STATUS bursts и Windows file-locking.
