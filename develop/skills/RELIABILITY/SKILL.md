---
name: RELIABILITY-expert
description: Надёжность SeisFlow — at-least-once доставка JetStream, inbox/outbox, идемпотентность, политика повторов, dead-letter через advisories, orphaned-снапшоты, восстановление процессов, обязательные сценарии внедрения сбоев. Загружать при работе с повторами, восстановлением и fault-injection тестами.
---

# RELIABILITY-expert

## Гарантии

- Доставка JetStream — at-least-once. Бизнес-эффект однократен за счёт `command_id`/`message_id`, inbox и CAS по ревизии.
- Подтверждение (`ack`) — только после durable-исхода (commit в Project DB, commit Icechunk или фиксация отказа).
- Порядок событий одного агрегата задаёт `revision`, а не время и не порядок доставки.

## Consumer JetStream

- Durable pull consumer, `ack_policy=explicit`.
- `ack_wait` из настроек; долгие операции периодически вызывают `msg.in_progress()`.
- `max_deliver` и `backoff` — из `/settings/broker/consumers.json`.
- Временный отказ — `msg.nak(delay=...)`; заведомо необрабатываемое сообщение (ошибка схемы) — `msg.term()` с записью в `DLQ`.
- `max_ack_pending` ограничивает параллелизм и даёт backpressure; значение 1 — только для потребителей, которым нужна строгая последовательность.

## Dead-letter

- Подписка на advisories `$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.<stream>.<consumer>` и `$JS.EVENT.ADVISORY.CONSUMER.MSG_TERMINATED.>`.
- Обработчик достаёт исходное сообщение по `stream_seq` (`js.get_msg`) и публикует его в `dlq.<stream>` с заголовками причины, числа попыток и `correlation_id`.
- Replay из DLQ — явная операция оператора; повтор безопасен благодаря идемпотентности.

## Политика повторов

| Класс ошибки | Действие |
|---|---|
| Сеть, S3 5xx, таймаут | Ограниченный повтор с экспоненциальной задержкой и jitter |
| `REVISION_CONFLICT`, `icechunk.ConflictError` | Без слепого повтора: rebase по политике либо отказ клиенту |
| Ошибка схемы/сериализации | `term()` → DLQ, задание `FAILED` |
| Ошибка программирования | Fail fast с traceback, нода `FAILED`, тест обязан падать |
| Падение воркера | Dask retries по ноде внутри того же attempt; новый attempt создаёт только CORE командой `RetryJob` |
| Нет ресурса (GPU) | `WAITING_FOR_RESOURCES`, а не бесконечный `RUNNING` |

Все повторы ограничены по числу и времени и видны в логах и метриках.

## Два commit

1. Data commit — один атомарный снапшот Icechunk на исполняемый сегмент с метаданными `branch_id`, `graph_id`, `job_id`, `attempt`, `segment_id`, `group_ids`, `node_ids`, `output_ports`.
2. Domain commit — kernel связывает `NodeResult` со снапшотом.

Снапшот без domain commit — orphaned. Recovery находит его по метаданным commit в `ancestry()`, привязывает при повторной доставке `NodeResult` или оставляет на сборку мусора (skill STORAGE-manager). Отмена во время commit Icechunk: либо commit завершён и результат помечается `CANCELLED` с сохранённой ссылкой, либо commit не начат; промежуточного «полууспеха» нет.

## Деградация MLflow

Недоступность MLflow не меняет статус задания. Проекция MLflow — durable consumer `EVENTS`, догоняющий состояние после восстановления; UI показывает отставание синхронизации.

## Обязательные сценарии fault-injection

1. CORE падает после commit, до publish → outbox публикует при старте, дубликата нет.
2. Результат ноды записан в Icechunk, `NodeResult` не доставлен → повтор привязывается идемпотентно.
3. `ack_wait` истёк у живой долгой задачи → `in_progress()` предотвращает redelivery; при redelivery дедупликация.
4. MLflow недоступен → расчёт завершается, проекция догоняет.
5. Две команды с одним `expected_revision` → одна принята, вторая `REVISION_CONFLICT`.
6. Воркер убит → Dask retry внутри того же attempt, orphaned-снапшот обработан.
7. UI перезапущен → проекции восстановлены из KV/Project DB.
8. S3 transient error → повтор с jitter; постоянная ошибка → `FAILED` с причиной.
9. Отмена во время commit Icechunk → один из двух допустимых исходов.
10. Нет воркера с GPU → `WAITING_FOR_RESOURCES`.
11. Строка outbox получила постоянную ошибку N раз → переходит в `outbox_dead` с `error_code`; публикатор продолжает работу, остальные события публикуются.
12. Сборка мусора не удаляет снапшот с активной арендой `snapshot_leases`.

Тесты используют реальный `nats-server` из `/bin`, `LocalCluster`, `icechunk.in_memory_storage()` или `local_filesystem_storage()` во временном каталоге, MLflow на временной SQLite. Процессы убиваются сигналом на каждой границе commit.