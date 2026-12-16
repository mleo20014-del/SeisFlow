---
name: MONITORING-expert
description: Единый read-only мониторинг SeisFlow — задание-ориентированное окно Monitoring, контракты MonitoringQuery/MonitoringSnapshot, Prometheus для NATS/Dask/хостов, MLflow API для экспериментов, service discovery, кардинальность, деградация источников и алерты. Загружать при работе в /monitoring, с телеметрией CORE/MANAGER/WORK/UI и при изменении monitoring-контрактов.
---

# MONITORING-expert

## Роль и границы

MONITORING объединяет наблюдение за заданием, экспериментом, брокером и вычислительным кластером. Он не управляет доменным состоянием и не заменяет MLflow, Dask Dashboard или Grafana.

- `seisflow-monitoring` — отдельный процесс без Qt и без права записи в Project DB, MLflow, NATS JetStream и Dask.
- Project DB через CORE остаётся источником истины о задании и его связях; MLflow — об экспериментах; Prometheus — об инфраструктурных временных рядах.
- Grafana необязательна. Окно Monitoring — отдельное окно процесса `seisflow-ui`, открывается с панели активности; данными его обслуживает сервис `seisflow-monitoring`.
- В профилях MVP и Local-lite Prometheus и exporter выключены; секция кластера строится из `scheduler_info` Dask, состояние источника — `NOT_CONFIGURED`. Расширенная диагностика (Prometheus + NATS exporter) включается одним переключателем с extras `[cloud]`/`[corp]`; контракт `MonitoringSnapshot` при этом не меняется.
- Отказ MONITORING, Prometheus, Grafana или MLflow не останавливает расчёт и не блокирует команды CORE.
- Любое действие оператора выполняется через Proposal/Command в CORE. Мониторинг только читает и сигнализирует.

## Потоки данных

```text
NATS monitoring → prometheus-nats-exporter ┐
Dask scheduler/workers /metrics ───────────┼→ Prometheus ┐
Host exporters / системные адаптеры ───────┘             │
                                                        ├→ seisflow-monitoring → UI
MLflow REST API ─ параметры, метрики, lineage ──────────┤
CORE read API ─ JobTelemetryBinding, статус задания ────┘
```

Инфраструктурные samples не проходят через `STATUS`, Project DB или результаты Dask. Метрики нод следуют по каналу WORK → MANAGER → CORE → MLflow, описанному в WORK-builder и TRACKING-expert.

## Контракты

Хранить pydantic-модели в `/core/contracts`, экспортировать `/config/contracts/monitoring.schema.json`. Каждая модель содержит `schema_version`; ошибки содержат `error_code` и `correlation_id`.

- `MonitoringQuery`: `job_id`, `project_id`, необязательный `cluster_id`, `time_range`, список секций, `max_series`, `max_points`.
- `JobTelemetryBinding`: `job_id`, `project_id`, `graph_revision`, `mlflow_run_id | None`, `cluster_id | None`, `started_at`, `finished_at | None`, `correlation_id`.
- `MonitoringSnapshot`: `job_id`, `generated_at`, `time_range`, `job_status`, `sources`, `experiment`, `broker`, `compute`.
- `MetricSeries`: стабильный `metric_id`, `name`, `unit`, `points`, отображаемые labels, `observed_at`.
- `SourceHealth`: `source`, `status`, `observed_at | None`, `error_code | None`.

`SourceHealth.status`: `OK`, `STALE`, `UNAVAILABLE`, `NOT_CONFIGURED`. Отсутствие данных не представлять нулевым значением. `STALE` обязательно содержит время последнего успешного наблюдения.

## Read-only API

Регистрировать `nats.micro` сервис `seisflow-monitoring`:

| Endpoint | Назначение |
|---|---|
| `monitoring.query.snapshot` | Актуальный срез выбранного задания |
| `monitoring.query.range` | История рядов для заданного диапазона |
| `monitoring.query.targets` | Диагностика настроенных источников без секретов |

MONITORING получает `JobTelemetryBinding` через read-only `core.query.telemetry_binding`. Кэш binding и ответов источников эфемерен, ограничен TTL и размером и не участвует в recovery домена.

Для каждого внешнего запроса задавать connect/read timeout, ограничение размера ответа и отмену. Один медленный источник не удерживает ответ остальных секций: возвращать частичный snapshot с независимым `SourceHealth`.

## MLflow: эксперименты и гиперпараметры

- Использовать `MlflowClient` либо MLflow REST API: `get_run`, `search_runs`, `get_metric_history`; не читать backend store через SQL.
- Гиперпараметры показывать как параметры run, а не как временные ряды Prometheus.
- Не дублировать runs, params и metric history через Pushgateway.
- Сопоставлять метрику MLflow и инфраструктурные ряды общим `time_range`; не утверждать причинную связь только на основании совмещённых графиков.
- Запрашивать только выбранные метрики и ограничивать историю. Секреты, подписанные URL и содержимое артефактов в snapshot не включать.

## Prometheus: NATS, Dask и хосты

### Конфигурация

- Настройки хранить в `/settings/monitoring/*.json`; адреса, интервалы, retention, лимиты запросов и пороги не хардкодить.
- Локальные процессы слушают loopback; Cloud/Corp используют только приватную сеть и TLS согласно Security-expert.
- Применять file-based service discovery для динамических Dask targets. MANAGER предоставляет фактические адреса кластера; MONITORING владеет генерацией telemetry targets и атомарно обновляет их.
- Проверять фактический `/metrics` после установки версии. Имена и префиксы метрик не копировать вслепую из примеров.

### Набор наблюдений

| Область | Обязательные наблюдения |
|---|---|
| NATS Core | сообщения/с и байты/с на входе/выходе, соединения, slow consumers |
| JetStream | stream bytes/messages, consumer `num_pending`, `ack_pending`, redeliveries, DLQ |
| Dask | workers, задачи по состояниям, CPU, managed/unmanaged memory, spill, reconnects |
| Хост | RAM available/total, swap, CPU, диск, сеть; GPU/VRAM при наличии адаптера |

Скорость вычислять по монотонным counters через `rate()` с окном из настроек. Очередь и память показывать как gauges. `slow_consumers` не интерпретировать как доказательство медленного Dask: отображать конкретный consumer и проводить диагностику по нему.

## Кардинальность и бюджеты

- В Prometheus labels допускать только ограниченные измерения: `cluster`, `worker`, `stream`, `consumer`, `host`, `device`.
- Не использовать `job_id`, `run_id`, `node_hash`, `correlation_id`, имена файлов и task key как labels инфраструктурных метрик.
- Для деталей задания использовать binding CORE, MLflow tags и журналы; для realtime-прогресса — существующие события MANAGER/CORE.
- Ограничивать `max_series`, `max_points`, число параллельных запросов и частоту refresh. Повторные запросы с теми же параметрами коалесцировать.
- Не создавать Dask runs или Prometheus series на каждый блок, трассу или sample.

## Окно Monitoring в UI

Панель строится по правилам UI-style и содержит:

1. Выбор `job_id`, общий временной диапазон и индикатор свежести.
2. Состояние и прогресс задания из CORE.
3. Параметры и выбранные метрики MLflow.
4. Пропускную способность и backlog NATS/JetStream.
5. Состояние workers, задачи и память Dask/хостов.

Один scheduler обновляет всю панель. При смене задания отменять устаревший запрос; поздний ответ не изменять модель. Сетевой I/O выполняется только вне GUI-потока. Ошибка секции не очищает остальные данные.

Ссылки «Открыть MLflow Run», «Открыть Dask Dashboard» и «Открыть Grafana» ведут во внешнюю диагностику и не являются основным навигационным сценарием. Не встраивать сторонние localhost UI через `iframe`/`QWebEngineView` в окне Monitoring.

## Алерты

- Пороги, окна, cooldown и severity хранить в `/settings/monitoring/alerts.json` и версионировать.
- Оценивать доступность источника, backlog, повторные доставки, потерю workers, spill и исчерпание памяти отдельно.
- Не переводить задание в `FAILED`, не отменять расчёт и не менять ресурсы по одному telemetry alert.
- Предупреждение UI содержит источник, время наблюдения, `correlation_id` и следующий безопасный diagnostic action.
- Внешние уведомления Grafana необязательны и не являются durable журналом событий SeisFlow.

## Деградация и восстановление

- При недоступном CORE показывать последнюю binding только как `STALE`; не выдумывать текущий статус задания.
- При недоступном MLflow сохранять NATS/Dask секции; после восстановления TRACKING projector догоняет проекцию.
- При недоступном Prometheus сохранять статус CORE и доступные данные MLflow; не переключаться автоматически на прямой scrape в обход контракта.
- После рестарта MONITORING заново получить bindings и targets. История Prometheus не является обязательной частью domain backup.
- При конфликте времени источников показывать фактические timestamps; не выравнивать данные искусственно.

## Тесты и приёмка

- Contract: round-trip, совместимость схем, обязательные timestamps и частичные snapshots.
- Unit: PromQL/построение запросов, нормализация единиц, freshness, лимиты кардинальности, коалесцирование запросов.
- Integration: реальные NATS exporter, Dask `/metrics`, MLflow API и Prometheus на временных targets.
- Fault: timeout и malformed response каждого источника; падение MONITORING/Prometheus/MLflow не меняет статус задания.
- UI: смена задания во время запроса, stale response, 100k+ точек после downsampling, reconnect и отсутствие блокировки GUI.
- Security: отсутствие секретов в labels, snapshot, targets, логах и ссылках; порты только loopback/private.
- Performance: измерить стоимость refresh на заявленном числе clusters/workers/series и зафиксировать baseline в PERFORMANCE-expert.
