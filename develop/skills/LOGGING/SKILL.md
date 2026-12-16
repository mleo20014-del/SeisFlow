---
name: LOGGING-expert
description: Логирование SeisFlow — logging с QueueHandler/QueueListener, единый correlation_id через contextvars, уровни и каналы по частям, журнал действий пользователя, маскирование секретов, ротация, логи Dask/Icechunk/NATS, связь с MLflow. Загружать при настройке логирования в любом процессе.
---

# LOGGING-expert

## Конфигурация

- Каждый процесс конфигурирует `logging` один раз при старте через `logging.config.dictConfig` из `/settings/logging.json`.
- Неблокирующая запись: `logging.handlers.QueueHandler` в коде, `QueueListener` с файловыми обработчиками в отдельном потоке.
- Ротация — `RotatingFileHandler`/`TimedRotatingFileHandler`; лимиты — из настроек.
- Формат — одна JSON-строка на запись: `ts`, `level`, `process`, `logger`, `correlation_id`, `job_id`, `node_id`, `error_code`, `message`, `exc_info`.

## Каналы

| Канал | Путь |
|---|---|
| Системные логи частей | `/logs/<part>/<process>.log` (`core`, `broker`, `manager`, `work`, `ui`, `viewer`, `ai`, `mlflow`, `nats`) |
| Журнал действий пользователя | `/users/<user>/history/actions.log` — принятые команды, решения HITL, ошибки параметризации |
| Аудит | Project DB (skill Security-expert) |

Журнал пользователя пишет UI по событиям kernel, а не по нажатиям кнопок: в журнал попадает только подтверждённое.

## Корреляция

- `contextvars.ContextVar("correlation_id")` устанавливается на входе команды, сообщения JetStream и задачи Dask.
- `logging.Filter` добавляет `correlation_id`, `job_id`, `node_id` в каждую запись.
- `correlation_id` передаётся в заголовках NATS, тегах MLflow, атрибутах traces и метаданных commit Icechunk.

## Уровни

- `DEBUG` — детали разработки, по умолчанию выключен.
- `INFO` — переходы состояний, запуск/остановка процессов.
- `WARNING` — повтор, деградация (MLflow недоступен, отставание проекции).
- `ERROR` — типизированный отказ операции.
- `logger.exception` — на границе процесса или задачи, с traceback.

## Внешние компоненты

- Dask: логгеры `distributed.*` направляются в общий конфиг через `WorkerPlugin`; события scheduler — `client.subscribe_topic`.
- Icechunk: вывод в `logging` (уровень из настроек).
- `nats-server`: stdout процесса пишет супервизор CORE в `/logs/nats/`.
- MLflow: локально проектор работает внутри `seisflow-core` и отдельного сервера не имеет; канал `/logs/mlflow/` используется только облачным и корпоративным контуром.

## Маскирование

Фильтр `SecretMaskingFilter` удаляет значения ключей, токенов, паролей, presigned-параметров и заголовков `Authorization` до форматирования. Запись секретов в логи — дефект, ловится тестом с подставным секретом.