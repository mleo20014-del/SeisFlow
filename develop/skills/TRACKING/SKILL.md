---
name: TRACKING-expert
description: MLflow в SeisFlow — workspaces, experiments, parent/nested runs для job и листовых нод, group/graph lineage, восстановимая проекция CORE events, идемпотентные params/metrics/bindings, Icechunk snapshots и read API для MONITORING. Загружать при любой записи или чтении MLflow.
---

# TRACKING-expert

## Роль

MLflow хранит эксперименты, параметры, метрики, lineage, traces и малые артефакты. Он не владеет доменным состоянием, не авторизует команды и не хранит инфраструктурную историю NATS/Dask.

Запись восстанавливается из Project DB и `EVENTS`. Расчёт продолжается при недоступности MLflow. Только projector пишет экспериментальный контур нод и заданий; WORK и MANAGER прямой записи не выполняют.

## Сервер и доступ

- Local: `MlflowClient` работает in-process внутри `seisflow-core` на backend store `<data_root>/db/mlflow.sqlite`; отдельный сервер `mlflow server` не запускается. `mlflow ui` пользователь запускает вручную в терминале. Corp (V2): PostgreSQL и утверждённый приватный artifact profile; меняется только `tracking_uri`, код проектора тот же.
- Переменная `MLFLOW_ENABLE_WORKSPACES=true` обязательна для процесса проектора; без неё изоляция workspaces не работает.
- Имя workspace строит функция нормализации: `f"{project_slug}-{branch_slug}"`, строчные латинские буквы, цифры и дефис по правилу `^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`, длина не больше 63; уникальность обеспечивает короткий суффикс от UUID проекта. Пример имени ветки ассистента: `p-a1b2c3-ai-matvey`. Окно создания ветки показывает правило и пример в подсказке рядом с полем.
- Активный workspace хранится в `ContextVar` MLflow; проектор устанавливает его в начале каждой задачи обработки события и не полагается на состояние предыдущей задачи.
- Tracking URI и credentials поступают из `/settings/tracking.json` и сейфа ОС.
- UI не подключается к backend store SQL и не читает MLflow напрямую. Чтение выполняет MONITORING через официальный REST API/`MlflowClient`.

## Отображение сущностей

| SeisFlow | MLflow |
|---|---|
| Ветка | Workspace `<project_slug>-<branch_slug>` |
| Граф `graph_id` | Experiment `graph/<graph_id>` |
| Задание `job_id` | Parent run |
| Листовая `(node_id, attempt)` | Nested run |
| `GroupSpec` | Теги `seisflow.group_id`, `seisflow.node_path` |
| Trial Optuna V2 | Nested run ноды |
| AI V2 | Experiment `ai/assistant`, traces |

Runs на GroupNode, сегмент, Dask task, блок, трассу или sample не создаются. Отдельный group run допустим только для явной экспериментальной единицы с собственными параметрами/метриками, заданной отдельным контрактом.

Parent run содержит:

- `seisflow.project_id`, `seisflow.branch_id`;
- `seisflow.job_id`, `seisflow.correlation_id`;
- `seisflow.graph_id`, `seisflow.graph_revision`, `seisflow.graph_hash`.

Nested run дополнительно содержит `seisflow.node_id`, `seisflow.node_path`, `seisflow.node_hash`, `seisflow.attempt`, `seisflow.segment_id` и applicable `seisflow.group_id`. Неприменимые теги не заполняются пустыми значениями. `attempt` относится к nested execution, parent run остаётся общим для job.

## Проектор событий

- Размещать projector в `/core/projections/mlflow.py` как изолированную asyncio-задачу вне `KernelActor`.
- Один активный projector на workspace последовательно обрабатывает durable consumer `mlflow-projector`; конкурентное создание runs несколькими projector instances исключается lease/fencing конфигурации.
- Cursor подтверждается после завершения API-операций и принятия binding CORE. Replay использует domain tags и существующие bindings.

### Runs и bindings

- `JobQueued` ищет parent run по `seisflow.job_id` и создаёт его при отсутствии. Повторная доставка использует найденный run.
- `NodeStarted` ищет nested run по `(seisflow.job_id, seisflow.node_id, seisflow.attempt)` и создаёт его при отсутствии с `mlflow.parentRunId`.
- Новый attempt активирует parent run через официальный resume API, если он был завершён; terminal job event завершает parent соответствующим статусом.
- `NodeFinished` сначала находит или создаёт nested run по тому же доменному ключу, затем завершает его по доменному результату. Это сохраняет lineage для cached/culled нод без стартового события. `SKIPPED_CACHED` и `SKIPPED_CULLED` отображаются конечным статусом и отдельным `seisflow.node_result` tag, без имитации вычисления.
- После создания run projector возвращает CORE типизированное `TrackingRunBound`. Kernel сохраняет node binding `(job_id, node_id, attempt, run_id)` и parent binding для `JobTelemetryBinding`.

Если процесс завершился между MLflow create и binding, replay сначала ищет run по domain tags и связывает его, а не создаёт второй. Обнаруженная неоднозначность даёт `TRACKING_BINDING_AMBIGUOUS` и требует восстановления, а не произвольного выбора run.

### Параметры и метрики

- Параметры ноды логируются один раз из immutable execution payload. Перед повторной записью projector сравнивает существующие params через `get_run`; одинаковые пропускает, конфликт возвращает как ошибку проекции.
- `NodeMetricBatch` преобразуется в ограниченный MLflow batch с исходными `step` и timestamp. `batch_id` связывается с durable cursor.
- При retry после неизвестного API outcome projector проверяет `get_metric_history` и записывает только отсутствующие точки с теми же `(name, step, timestamp, value)`. Атомарность MLflow write и cursor не предполагается.
- Порядок событий определяется CORE event sequence, а не временем MLflow.

При недоступности сервера consumer использует отложенный retry с ограничением. Backlog и последний успешный sync отображаются как `SourceHealth`, не как доменный сбой задания.

## Метрики и гиперпараметры

- Единственный путь метрик нод: WORK bounded aggregator → MANAGER `NodeMetricBatch` → CORE durable event → projector → MLflow.
- WORK и MANAGER не используют глобальный active run родительского процесса и не пишут из каждого Dask block.
- Async/batch logging, размер batch, retry и flush настраиваются в `/settings/tracking.json`. Потеря несброшенного внутреннего буфера MLflow не меняет доменный результат.
- Параметры ноды являются MLflow params. Их не копировать в Prometheus или Pushgateway.
- `get_metric_history` возвращает историю для окна Monitoring; нормализация времени и downsampling выполняются MONITORING без изменения исходных значений.
- MLflow system metrics описывают только процесс/хост, где включены. Они не заменяют Dask/Prometheus telemetry распределённого кластера.

## Lineage данных

- Входы ноды используют нативные MLflow Dataset/MetaDataset и `MlflowClient.log_inputs`; `digest=snapshot_id`, source не содержит signed credentials.
- Выходные `DatasetRef` записываются в малый versioned `lineage.json` artifact nested run с `output_port`, `snapshot_id`, `node_hash` и `graph_hash`. `log_outputs` для массивов/MDIO не используется: этот API относится к models.
- Parent run получает малые execution manifests по attempt с graph revision/hash, selected outputs и pinned input refs. Лимиты размера артефактов настраиваются.
- Локальные пути, cloud URI и схема представляются поддерживаемым DatasetSource без signed credentials.
- Сейсмические массивы не логируются как артефакты. Допустимы малые отчёты, превью, CSV и веса моделей по retention-политике.
- Snapshot остаётся версией данных Icechunk; MLflow хранит только ссылку и lineage.

## Чтение для MONITORING

- По `JobTelemetryBinding.mlflow_run_id` читать parent run, params, nested runs и выбранные metric histories.
- При отсутствии binding допускается поиск по `seisflow.job_id`; неоднозначный результат возвращает `TRACKING_BINDING_AMBIGUOUS`.
- Ограничивать список runs, число метрик и точек. Не включать artifact content, secrets и signed URL в `MonitoringSnapshot`.
- Недоступность MLflow возвращает `UNAVAILABLE` или `STALE` только для секции experiment; остальные секции независимы.

## Тесты

- Contract: mapping событий, parent/leaf runs, group tags, graph/node hashes, required tags и schema compatibility.
- Idempotency: crash после create/log перед binding/cursor, duplicate events/batches, conflicting params и exact metric-history recovery.
- Recovery: MLflow outage, projector restart, fenced single writer, replay и восстановление binding без остановки расчёта.
- Lineage: pinned input Dataset inputs, output lineage manifests, snapshots и отсутствие массивов/секретов в artifacts/tags.
- Read: поиск run, nested attempt filtering, metric history, pagination, partial monitoring response и запрет SQL/Pushgateway path.
- Load: допустимая частота `NodeMetricBatch` и отсутствие per-group/per-segment/per-block runs.
