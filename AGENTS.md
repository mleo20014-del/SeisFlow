# Инструкции для AI-агентов

> Этот файл задаёт правила и ограничения разработки, архитектуру приложения и базовый технологический стек для ИИ-ассистентов, работающих с этим репозиторием. Здесь зафиксированы роли частей, их границы, контракты верхнего уровня и законы взаимодействия. Механика реализации («как именно») находится в skill-файлах `/develop/skills/`. Документ описывает всё необходимое для релиза V1; возможности V2 помечены явно и зарезервированы контрактами V1.

## 1. Обзор проекта

- **Назначение:** геофизическое desktop-приложение на Python для обработки сейсмических данных «SeisFlow».
- **Общие сведения:**
**V1.0:** кроссплатформенное приложение с легко масштабируемой модульной архитектурой на PySide6 (Qt 6.12). Современный, похожий на браузерный UI на QtAds + Qt Widgets. Граф процедур обработки (DAG) строится в двухуровневом нодном редакторе на форке NodeGraphQt (SubGraph внутри GroupNode). Высокооптимизированная визуализация сейсмических данных: 3D-объём и 2D-разрезы в собственном просмотрщике трасс на VTK. Хранение данных локально и в облачных хранилищах (например S3 Selectel) в формате MDIO v1 поверх транзакционного Zarr-хранилища Icechunk. Расчёт математики на Dask-кластерах: локальное железо ноутбука и облачные серверы. Менеджер задач: конфигурация кластеров, ресурсов, очередей и приоритетов. Единый Monitoring Dock связывает состояние задания, эксперимент MLflow, телеметрию NATS и нагрузку Dask. Интернационализация: русский (родной язык разработки), английский (второй язык, язык терминологии и общепринятых констант). Многоуровневая система логирования с единым `correlation_id`.

Приоритет V1 — максимальная производительность и отзывчивость, единая масштабируемая архитектура с одним владельцем каждого вида состояния, базовые процедуры обработки (самые популярные и часто используемые).

**V2.0:** добавляются хранение данных в корпоративной СХД, расчёт на Dask-кластере сервера компании, Project DB и backend store MLflow на PostgreSQL. ИИ-помощник: поиск по документации (векторная БД и RAG), ответы на узкоспециализированные вопросы (дообучение LLM на специфику обработки сейсморазведки), управление приложением через tools MCP-сервера, автоподбор параметров нод (Optuna). Контракты V1 (Proposal, схемы tools, `param_autosearch`) содержат всё необходимое для V2.

Приоритет V2 — подключение к корпоративной среде, практическая глубина интеграции с ИИ, расширение математического аппарата и количества процедур обработки.

- **Процессная модель:** каждая часть — отдельный процесс; падение одного процесса не роняет остальные. MONITORING и Tracking являются вспомогательными контурами: их отказ не останавливает доменные команды и вычисления.

| Процесс | Часть | Роль |
| --- | --- | --- |
| `nats-server` (JetStream) | CORE (broker) | Транспорт команд, событий, очередей заданий и realtime-уведомлений |
| `seisflow-core` | CORE (kernel) | Daemon. Единственный писатель доменного состояния. Супервизор локальных процессов |
| `mlflow server` | Tracking | Эксперименты, lineage, traces, Prompt Registry, AI Gateway. Проекция, не источник истины |
| `seisflow-manager` | MANAGER | Адаптер Dask: компилирует граф в задачи Dask, владеет `distributed.Client` |
| `dask-scheduler` / `dask-worker` | WORK | Исполнение математики нод на CPU/GPU (Local — `LocalCluster`, Cloud/Corp — внешний кластер) |
| `prometheus` / `prometheus-nats-exporter` | MONITORING (telemetry) | Сбор и хранение инфраструктурных временных рядов NATS, Dask и хостов |
| `seisflow-monitoring` | MONITORING | Read-only агрегация CORE, MLflow и Prometheus; нормализованные snapshots для UI/AI |
| `seisflow-ui` | UI | Оболочка QtAds + Qt Widgets. Только отображение и ввод |
| `seisflow-viewer` | VIEWER | Отдельное вызываемое окно визуализации с собственным Qt Widget; изолирует GPU-нагрузку |
| `seisflow-ai` | AI (V2) | MCP-сервер и LLM-агент; источник Proposal |

## 2. Разделение приложения на части-сервисы

1. **UI-часть.** Источник сигналов от человека. Может иметь визуальную оболочку, а может и не иметь: консольный режим использует те же контракты. Оболочка имеет 4 базовых доков QtAds: `Data` (табличный вид на `QAbstractTableModel`), `Flow` (с форком NodeGraphQt), `Manager` (запуск заданий), `Chat` (AI V2). UI ничего не знает о логике выполнения процедур: виджет эмитит сигнал, контроллер формирует Proposal и отправляет его в CORE. Состояние UI — проекция подтверждённого состояния CORE и read-only snapshots MONITORING. Сетевой I/O никогда не выполняется в GUI-потоке. UI не обращается напрямую к MLflow, Prometheus, Dask или Project DB. Раскладка окон — perspectives QtAds; это последнее состояние рабочего места. Подробнее — skills [UI-style](/develop/skills/UI/SKILL.md), [GRAPTH-builder](/develop/skills/GRAPTH/SKILL.md) и [MONITORING-expert](/develop/skills/MONITORING/SKILL.md).
2. **CORE-часть (kernel + broker).** Оркестратор и единственный источник истины доменного состояния (проект, граф, задания, ревизии, решения HITL). Kernel — Python/asyncio-daemon без Qt-объектов; все мутации выполняются одним актором последовательно. Kernel принимает Proposal/Command, валидирует контракт (pydantic + JSON Schema), атомарно применяет `GraphPatch`, проверяет вложенный DAG и exposures, права, политику HITL и `expected_revision`, подавляет повторы по `command_id`, фиксирует immutable `WorkGraphRevision`/`ExecutionSpec`, изменение и событие в одной транзакции Project DB (transactional outbox) и публикует событие в JetStream. Kernel выдаёт VIEWER мандат доступа к данным и предоставляет MONITORING read-only связь задания с экспериментом и кластером. Kernel переживает закрытие UI; при старте восстанавливает задания из Project DB и сверяет их с JetStream и Dask. Подробнее — skills [CORE-builder](/develop/skills/CORE/SKILL.md), [CONTRACTS-keeper](/develop/skills/CONTRACTS/SKILL.md), [GRAPTH-builder](/develop/skills/GRAPTH/SKILL.md), [RELIABILITY-expert](/develop/skills/RELIABILITY/SKILL.md).
3. **VIEWER-часть.** Визуализация MDIO-наборов в двух режимах: 2D-разрез и 3D-объём. Каждый сеанс просмотра закреплён за одним `snapshot_id` Icechunk и никогда не читает движущуюся ветку. Читает чанки напрямую из STORAGE (`readonly_session(snapshot_id=...)`) по мандату от kernel: Local — путь к репозиторию с правом только чтения; S3 — короткоживущие read-only учетные данные, ограниченные префиксом репозитория. Канал STORAGE–VIEWER прямой, вне брокера NATS. От kernel по NATS приходят только мандат и уведомления о новых снапшотах. Производительность достигается пирамидами LOD, приоритетом видимой области, отменой устаревших запросов и бюджетом GPU-текстур. Подробнее — skill [VIEWER-builder](/develop/skills/VIEWER/SKILL.md).
4. **STORAGE-часть.** Хранение тяжёлых артефактов: сейсмика — MDIO v1 (Zarr v3) в репозиториях Icechunk; `.csv`, `.pth` и прочие файлы — артефакты MLflow или объекты того же хранилища. Поддерживаемые хранилища: локальная ФС, S3-совместимые (V1), СХД компании (V2). Версия набора — `snapshot_id` Icechunk. Один репозиторий Icechunk на проект на каждую площадку хранения; в рамках проекта данные могут лежать частично локально, частично в облаке. STORAGE пассивен: обслуживает запросы и сам передачу не инициирует. Передача наборов между площадками — нода `TRANSFER`. Через NATS, MLflow, результаты Dask Future и координационные примитивы Dask массивы не передаются: между частями ходят только `DatasetRef`. Подробнее — skill [STORAGE-manager](/develop/skills/STORAGE/SKILL.md).
5. **WORK-часть.** Библиотека нод обработки и среда исполнения Dask-воркеров. Нода — чистая функция над ленивыми Dask/xarray-массивами: принимает входы и параметры, возвращает ленивый результат и не выполняет commit. Запись в STORAGE и commit снапшота выполняет MANAGER через нативную интеграцию `icechunk.dask`. Граф выполняется гетерогенно (CPU/GPU, Local/Cloud/Corp); между разными кластерами данные передаются только через снапшоты STORAGE. `node_hash` — SHA-256 канонического представления типа и схемы ноды, semantic params, реализации, resource estimator и входных bindings (`node_hash` предшественника или pinned `snapshot_id` внешнего входа); совпадение позволяет переиспользовать только детерминированный подтверждённый результат. `param_autosearch` включает автоподбор параметров (Optuna, V2). Метрики нод ограничены контрактом и поступают только через MANAGER; WORK не пишет в MLflow напрямую. Доставка математики на серверные воркеры — Podman-образ, digest которого входит в `node_hash`. Подробнее — skill [WORK-builder](/develop/skills/WORK/SKILL.md).
6. **MANAGER-часть.** Адаптер к Dask Distributed, а не собственный планировщик. Отвечает на вопросы: на каких кластерах и машинах считать, сколько CPU/GPU/памяти занимать, какие ограничения по времени, какой параллелизм, какие приоритеты, в каком порядке исполнять профили съёмки. Принимает immutable `ExecutionSpec` из очереди JetStream, дедуплицирует `(job_id, attempt)` в собственном execution journal до Dask-эффекта, раскрывает группы, оценивает ресурсы, строит ленивые Dask collections и сегменты, задаёт `resources`, `priority`, `retries` через public annotations, выполняет кооперативную запись в Icechunk и возвращает в CORE маленький `NodeResult`. `node_hash` служит cache identity; исполняемое отображение дополнительно содержит job, attempt, segment, node и output. Ограниченные метрики нод передаются в CORE через `NodeMetricBatch`; адреса telemetry targets предоставляются MONITORING. Размещение по ресурсам, приоритизацию задач и повторы вычислений выполняет планировщик Dask. Подробнее — skills [MANAGER-builder](/develop/skills/MANAGER/SKILL.md), [GRAPTH-builder](/develop/skills/GRAPTH/SKILL.md) и [MONITORING-expert](/develop/skills/MONITORING/SKILL.md).
7. **PROJECT-часть.** Создаёт проект из шаблона, сохраняет и восстанавливает его состояние. Проект — запись в Project DB с линейкой неизменяемых ревизий (граф, конфигурация MANAGER, ссылки на снапшоты), workspace MLflow и репозитории Icechunk на площадках хранения. Git-подобное версионирование: ревизии, ветки и теги проекта в Project DB; версии данных — снапшоты и теги Icechunk; эксперименты — runs MLflow; рабочее место — perspectives QtAds. Эти четыре вида версий связаны ссылками и не подменяют друг друга. Шаблоны и логика default-состояния живут в `/proj`, манифест проекта и раскладка рабочего места — в `/users/<user>/projects`. Подробнее — skill [PROJECT-expert](/develop/skills/PROJECT/SKILL.md).
8. **AI-часть (V2).** Ещё один равноправный источник сигналов помимо UI. LLM-агент в отдельном изолированном процессе, подключённом к приложению через MCP-сервер. Tools MCP зеркалируют каждое действие оператора (Command Pattern) и генерируются из тех же pydantic-контрактов, что и команды CORE. Агент только предлагает (Proposal); исполнение агентских предложений требует подтверждения человека, и это подтверждение проверяет kernel, а не UI. Read-only мониторинг доступен агенту через те же контракты MONITORING. MLflow GenAI отвечает за наблюдаемость и качество агента: tracing, Prompt Registry, AI Gateway, evaluation и feedback человека. Права исполнения MLflow не выдаёт. Подробнее — skills [MCP-builder](/develop/skills/MCP/SKILL.md) и [AI-control-manager](/develop/skills/AI/SKILL.md).
9. **MONITORING-часть.** Отдельный read-only процесс объединяет состояние задания из CORE, эксперименты и историю метрик из MLflow API, инфраструктурные ряды NATS/Dask/хостов из Prometheus. MLflow params и metric history не копируются в Prometheus; backend store MLflow не читается через SQL. Prometheus получает нативные Dask metrics и NATS metrics через официальный exporter. MONITORING не пишет в доменные и внешние системы, не меняет статус задания по alert и не выполняет управляющих команд. Источники деградируют независимо; каждый snapshot содержит freshness и типизированное состояние источника. Grafana необязательна и служит внешним инструментом диагностики и уведомлений. Подробнее — skill [MONITORING-expert](/develop/skills/MONITORING/SKILL.md).

### Законы взаимодействия

1. **Один владелец у каждого вида состояния.**

| Состояние | Владелец истины | Не является истиной |
| --- | --- | --- |
| Проект, граф, ревизии, задания, попытки, отмены, решения HITL | Project DB (CORE) | NATS, MLflow, Prometheus, QtAds, JSON-экспорт |
| Доставка команд, событий и заданий | NATS JetStream | Финальный статус задания |
| Байты сейсмических массивов и их версии | Icechunk (MDIO-layout) | MLflow-артефакты, сообщения NATS, результаты Dask |
| Эксперименты, параметры, метрики, lineage, traces, prompts, оценки AI | MLflow | Доменные транзакции, авторизация, Prometheus |
| Инфраструктурные временные ряды NATS/Dask/хостов | Prometheus | Статус задания, Project DB, MLflow runs |
| Связь задания с run и кластером | Project DB (CORE) | Кэш MONITORING, labels Prometheus |
| Раскладка окон | QtAds perspectives | Версия проекта или данных |
| Realtime-прогресс, кэши, проекции UI/MONITORING | Эфемерные проекции (Core NATS, KV, memory) | Восстановление после сбоя |

2. **Два источника — один контракт.** Человек и агент эмитят идентичный Proposal. Различие только в политике применения, и политика живёт в kernel: предложение человека применяется сразу, предложение агента ждёт одобрения человека.
3. **Мутации — только через kernel.** VIEWER не меняет проект, WORK не меняет граф, MLflow и MONITORING не управляют приложением, UI не пишет в хранилища.
4. **At-least-once доставка, идемпотентные эффекты.** Каждая команда несёт `command_id`, каждое изменение — `expected_revision`; повтор не создаёт второго эффекта, конфликт ревизий возвращает типизированный результат и никогда не перезаписывает чужое изменение молча.
5. **Данные не ходят через управляющую плоскость.** Между частями передаются `DatasetRef` и `NodeResult`; массивы читаются из STORAGE напрямую.
6. **Снапшот закрепляется.** Расчёт читает входы по зафиксированному `snapshot_id`, сеанс VIEWER — по одному `snapshot_id`.
7. **Деградация без остановки.** Недоступность MLflow, MONITORING, Prometheus или Grafana не останавливает расчёт и не блокирует доменный CORE: проекции догоняют состояние или восстанавливаются из своих источников.
8. **Нет тихих ошибок.** Каждый сбой завершается типизированной ошибкой с `error_code`, `correlation_id` и понятным пользователю текстом. Отсутствие telemetry не представляется нулевым значением.
9. **Мониторинг read-only и ограничен по кардинальности.** `job_id`, `run_id`, `node_hash` и `correlation_id` не становятся labels инфраструктурных метрик. Связь задания выполняется через CORE binding, MLflow tags и общий временной диапазон.

### Контракты и жизненный цикл запуска

Все контракты — pydantic-модели в `/core/contracts`; JSON Schema генерируется из них в `/config/contracts` и `/config/proc` (read-only). Каждое сообщение несёт `schema_version`.

| Контракт | Направление | Файл схемы |
| --- | --- | --- |
| SYSTEM | PC → все части (при установке и смене железа) | `/config/sys/system.json` |
| ENVELOPE (Proposal / Command / Event) | UI/AI ↔ CORE | `/config/contracts/envelope.schema.json` |
| PROJECT | UI/AI → CORE | `/config/contracts/project_config.schema.json` |
| WORK (`WorkGraph`/`GroupSpec`) | UI/AI ↔ CORE | `/config/proc/work_graph.schema.json` |
| GraphPatch / WorkGraphView | UI/AI ↔ CORE | `/config/contracts/graph.schema.json` |
| ExecutionSpec | CORE → MANAGER | `/config/contracts/execution_spec.schema.json` |
| MANAGER | UI/AI → CORE → MANAGER | `/config/contracts/manager_config.schema.json` |
| DatasetRef | CORE ↔ MANAGER/WORK/VIEWER | `/config/contracts/dataset_ref.schema.json` |
| NodeResult / NodeMetricBatch | MANAGER → CORE | `/config/contracts/node_result.schema.json` |
| JobTelemetryBinding | CORE → MONITORING | `/config/contracts/telemetry_binding.schema.json` |
| MonitoringQuery / MonitoringSnapshot | UI/AI ↔ MONITORING | `/config/contracts/monitoring.schema.json` |
| Мандат доступа | CORE → VIEWER | `/config/contracts/viewer_mandate.schema.json` |
| MCP tools (V2) | CORE → AI | генерируются из ENVELOPE, WORK и read-only contracts |

Состояния задания: `SUBMITTED → VALIDATED → QUEUED → DISPATCHED → RUNNING → COMMITTING → SUCCEEDED`; отдельные ветки `WAITING_FOR_RESOURCES`, `WAITING_FOR_HUMAN`, `RETRY_WAIT`, `PARTIALLY_FAILED`, `FAILED`, `CANCEL_REQUESTED → CANCELLING → CANCELLED`. Каждый переход фиксирует только kernel.

Запуск расчёта: UI/AI → CORE (валидация `WorkGraph` и `manager_config`, атомарный GraphPatch, фиксация неизменяемого `ExecutionSpec` с pinned inputs и attempt, outbox) → JetStream, очереди по классам обслуживания (`high`, `low`) → MANAGER раскрывает группы и компилирует сегменты в ленивые Dask collections → WORK читает входы из STORAGE по закреплённым `snapshot_id` → MANAGER выполняет кооперативный commit в Icechunk → `NodeResult` через JetStream → CORE фиксирует результат и публикует событие → UI/AI и проекция MLflow. Метрики нод поступают ограниченными `NodeMetricBatch` по тому же durable контуру CORE→MLflow. Realtime-прогресс идёт отдельным неперсистентным каналом с агрегацией. Результат пишется в STORAGE нодой `OUT` или `TRANSFER`.

Наблюдение: NATS/Dask/host → Prometheus; CORE → `JobTelemetryBinding`; MLflow → параметры и metric history; MONITORING объединяет read-only ответ в `MonitoringSnapshot`. Telemetry не меняет машину состояний и не передаётся через доменные очереди. При частичном сбое задание завершается со статусом `PARTIALLY_FAILED` и отчётом по каждой ноде; сообщения, исчерпавшие попытки доставки, уходят в dead-letter stream с причиной и историей попыток. При закрытии UI пользователю предлагается «отменить» или «оставить считаться» идущие задания; CORE продолжает работу независимо от UI, а при следующем запуске UI восстанавливает статусы из Project DB, а не из очередей или monitoring cache.

## 3. Архитектура и внутреннее устройство файлов

Базовые директории, которые появляются сразу после установки приложения пользователем:

`/proc` — логика нод обработки и default-гиперпараметры процедур в JSON. Устанавливается заранее на сервер вычислений (Podman-образ) и/или локально.

`/bin` — бинарные файлы (`nats-server`, Prometheus и telemetry exporters).

`/core/broker` — вся логика работы с NATS JetStream: streams, consumers, KV, outbox publisher, dead-letter.

`/core/kernel` — актор мутаций, политики HITL и авторизации, конфликты, машина состояний заданий, супервизор процессов.

`/core/contracts` — pydantic-модели всех контрактов. Чистый Python-пакет без зависимостей от kernel; импортируется всеми частями.

`/core/state` — схема Project DB (SQLAlchemy), миграции, репозитории доступа, inbox/outbox.

`/core/projections` — восстановимые внешние проекции, включая MLflow projector, изолированные от актора мутаций.

`/ui/shapes` — только визуальная QtAds + Qt Widgets-оболочка приложения.

`/ui/actions` — контроллеры, view-модели и клиенты read/write API.

`/ui/NodeGraphQt` — форк NodeGraphQt под себя (логика + визуал).

`/viewer` — всё, что нужно для VIEWER-части (логика + визуал). Полноценная и независимая директория модуля визуализации сейсмических трасс.

`/storage` — логика STORAGE-части: адаптеры Icechunk/MDIO, мандаты, retention.

`/work` — среда воркеров WORK-части: плагины Dask-воркеров, реестр нод, ограниченные агрегаторы метрик, Containerfile.

`/manager` — логика MANAGER-части: адаптер Dask, компиляция графа, профили кластеров, resource estimation, execution journal и telemetry targets.

`/monitoring` — read-only сервис MONITORING: адаптеры CORE/MLflow/Prometheus, service discovery, query facade, freshness и alerts.

`/proj` — PROJECT-часть: шаблоны и логика default-состояния.

`/ai` — AI-часть: MCP-сервер и интеграция LLM-помощника.

`/config/contracts` — JSON Schema контрактов и мандата (read-only, генерируется из `/core/contracts`).

`/config/proc` — JSON Schema графа обработки и параметров нод (read-only, генерируется из `/proc`).

`/config/sys` — записанные сведения о системе и экранах, которые потребляют части приложения.

`/settings` — default-настройки приложения: токены UI, брокер, CORE, политики, кластеры, подключения, мониторинг и алерты. Каждое настраиваемое значение лежит в валидированном JSON и доступно пользователю через виджет «Настройки».

`/docs` — документация для человека. Не читать и не заходить внутрь.

`/system` — единственное место логики сбора сведений о ПК и системе пользователя и приоритета чтения настроек. `DEFAULT_PRIORITY = 0`, `USER_PRIORITY = 1`; побеждает большее число.

`/develop` — правила и инструкции по разработке для AI-агентов: `/develop/skills`, ADR-журнал `/develop/adr` и прочее.

`/lang` — файлы `.ts` и `.qm` для интернационализации и локализации. Скрипты для перевода.

`/.github` — CI YAML-инструкции (GitHub Actions), разделённые по задачам.

`/tests` — unit, контрактные, интеграционные тесты с внедрением сбоев и производительность (pytest). Внутри директории по темам.

`/install_app` — установка приложения и обновления.

`/logs` — системные логи запуска и работы процессов, разделённые по частям; действия пользователя хранятся в `/users/<user>/history`.

Ниже перечислены директории рантайма. При разработке они попадают в `.gitignore`. При первом запуске пользователь может создать профиль; директории создаются приложением, привязываются к пользователю и шифруются его паролем. При default-старте используется профиль `admin` без шифрования и заготовки из `/config` и `/settings`.

`/users/<user>/data` — локальные тяжёлые файлы-артефакты: репозитории Icechunk (MDIO), исходные `.segy`, `.sgy`, `.segd`, `.pth`, артефакты MLflow.

`/users/<user>/data/telemetry` — TSDB Prometheus и генерируемые telemetry targets; не является доменным backup.

`/users/<user>/db` — локальные БД: Project DB (`seisflow.sqlite`), backend store MLflow (`mlflow.sqlite`) и runtime execution journal MANAGER (`manager.sqlite`); каталог JetStream. MANAGER journal не является доменной истиной и не заменяет Project DB.

`/users/<user>/` — всё, что создаёт пользователь: персонализация UI, конфиги, самописные ноды и плагины.

`/users/<user>/projects` — манифесты проектов и раскладки рабочего места.

`/users/<user>/scripts` — вспомогательные скрипты, не входящие в проект.

`/users/<user>/history` — журнал действий пользователя, запускаемых процессов и ошибок параметризации нод.

`/users/<user>/mcp` — рантайм-настройки подключения LLM-помощника к MCP-серверу.

## 4. Технологический стек

**Язык/версия:** Python 3.14. Используются последние совместимые версии библиотек; точные версии фиксируются в `uv.lock`, поддерживаемые сочетания ОС/Python/Qt/CUDA/MPS — матрицей CI.

| Слой/часть | Технология | Причина выбора |
| --- | --- | --- |
| ОС | Linux (ОС разработки), Windows, macOS | Кроссплатформенность обязательна |
| UI | `pyside6-essentials` (Qt 6.12), `PySide6-QtAds>=5.1.1.1`, `PySide6-WebEngine`, Qt Widgets, форк NodeGraphQt, `QAbstractTableModel`/`QTableView`, `QThread`/`QThreadPool` | Нативная Python-совместимость, model/view для больших таблиц, I/O вне GUI-потока |
| CORE (kernel) | `asyncio`, `pydantic`, `SQLAlchemy` | Однопоточный актор мутаций, валидация и сериализация контрактов, транзакционное состояние |
| CORE (broker) | NATS JetStream, `nats-server`, `nats-py` (JetStream, KV, `nats.micro`) | Durable-очереди, дедупликация публикаций, явные ack, backpressure, request/reply |
| Project DB | SQLite (Local/Cloud) / PostgreSQL (Corp, V2) через SQLAlchemy; Alembic | Транзакции, оптимистичная конкуренция, inbox/outbox |
| БД метаданных MLflow | Отдельный backend store на том же движке; vector search V2: `sqlite-vec`/`pgvector` | Единая схема Local/Cloud/Corp без смешивания БД |
| STORAGE | `multidimio` (MDIO v1), Icechunk, Zarr v3, `fsspec`, `aiohttp` | Транзакционные снапшоты, кооперативная запись, ranged GET и S3/СХД |
| WORK | NumPy, SciPy, PyTorch, `dask[array]`, xarray; Numba/JAX по задаче | Производительность C, освобождение GIL, out-of-core обработка |
| VIEWER | VTK (`QVTKRenderWindowInteractor`), PyQtGraph, QThread/QThreadPool, MDIO/Icechunk read-only | Оптимизированный просмотр с LOD и ограничением GPU |
| MANAGER | `dask-distributed` (`Client`, `LocalCluster`, resources, priority, plugins) | Распределённые вычисления для данных, не влезающих в RAM/VRAM |
| Tracking | MLflow Tracking, Datasets, system metrics, workspaces | Эксперименты, метрики, lineage и аудит |
| MONITORING | Prometheus, `prometheus-nats-exporter`, нативные Dask `/metrics`, MLflow REST API, `nats.micro` | Единая read-only телеметрия без дублирования экспериментов и доменного состояния |
| Внешняя диагностика | Grafana (необязательно) | Сложные dashboards и внешние уведомления без зависимости desktop UI |
| PROJECT | Project DB, Icechunk tags, MLflow workspaces, QtAds perspectives | Раздельное версионирование проекта, данных, экспериментов и рабочего места |
| AI (V2) | MLflow GenAI, MCP Python SDK, облачный/корпоративный LLM, RAG | Управление через Proposal, наблюдаемость и контроль качества |
| Безопасность | `keyring`, `cryptography`, TLS, NATS accounts/nkeys, MLflow auth, JWT/OIDC и VPN для Corp | Секреты в сейфе ОС, авторизация kernel, шифрование транспорта и минимальные права |

## 5. Команды для разработки

- Синхронизация окружения: `uv sync --locked`.
- Запуск тестов: `uv run pytest`.
- Форматирование, затем линтер: `uv run ruff format`, `uv run ruff check`.
- Оценка кода: `uv run pylint <имя_файла.py>` (не меньше 8/10).
- Генерация JSON Schema контрактов: `uv run python -m core.contracts.export`.
- Обновление переводов: `pyside6-lupdate`, затем `pyside6-lrelease`.

## 6. Стиль кода и правила

- Короткие функции (желательно до 40–50 строк) и docstring к каждой функции.
- Сложная логика комментируется через `#`.
- UI: MVVM (виджет → view-модель → контроллер → клиент CORE/MONITORING). Логика не живёт в виджетах.
- Доменное ядро, MONITORING и адаптеры не импортируют Qt; Qt есть только в `/ui` и `/viewer`.
- Все контракты — pydantic-модели с `schema_version`; словари без схемы между частями не передаются.
- Ошибки — типизированные исключения доменного уровня с `error_code`; общий перехват только на границе процесса или задачи.
- Нативный API используемой библиотеки выше самописной реализации.

## 7. MUST DO

- Использовать самое простое и нативное решение, которое выполняет требования.
- Покрывать новый функционал тестами; изменения kernel, контрактов и машины состояний — также контрактными тестами и тестами сбоев.
- Выполнять этапы и фазы ROADMAP последовательно; переход и приёмка требуют подтверждения человека.
- После завершения фазы запросить проведение тестов; после подтверждения прочитать `/develop/skills/CI/SKILL.md`, выполнить тесты и продолжить по плану.
- Проводить любую мутацию доменного состояния через Proposal/Command kernel с `command_id` и `expected_revision`.
- Передавать между частями только `DatasetRef`/`NodeResult`; закреплять `snapshot_id` на расчёт и сеанс просмотра.
- Сопровождать новую ноду или команду pydantic-контрактом, сгенерированной схемой и экспортом в MCP-инструменты.
- Ограничивать и агрегировать метрики WORK на воркере/MANAGER до передачи в CORE; инфраструктурные samples направлять только в Prometheus.
- Читать MLflow для единого мониторинга через официальный API; каждый monitoring response снабжать timestamps и независимым health источников.
- Использовать `pathlib` для кроссплатформенной и безопасной работы с путями.
- Логировать через `logging` с `correlation_id`.
- На границе процесса/задачи вызывать `logger.exception` и превращать сбой в типизированный результат; ожидаемые ошибки обрабатывать отдельными типами. Пользовательский текст строить через i18n по `error_code`.
- Фиксировать архитектурное решение, меняющее закон взаимодействия или контракт, записью в `/develop/adr`.

## 8. MUST NOT DO

- Не использовать `print` для логирования.
- Не домысливать за пользователя: если запрос амбициозен или данных не хватает, задать уточняющий вопрос.
- Не предлагать и не внедрять замену технологического стека без явного запроса и описания проблемы.
- Не игнорировать молча ошибки и не подгонять ответ под успешное прохождение линтера, тестов и CI.
- Не изменять конфигурацию CI и линтеров без необходимости.
- Не выполнять деструктивные команды; `sudo` запрещён.
- Не передавать конфиденциальные данные; секреты не попадают в контракты, параметры, теги MLflow, labels Prometheus, traces, snapshots и логи.
- Не использовать блокирующие вызовы в продакшн-коде и не выполнять сетевой I/O в GUI-потоке.
- Не хардкодить настройки, адреса, пороги и интервалы.
- Не открывать порты в публичный интернет: NATS, MLflow, Dask, Prometheus, exporters и dashboards слушают loopback или приватную сеть.
- Не передавать сейсмические массивы через NATS, MLflow, Dask Future results и координационные примитивы Dask.
- Не создавать второго писателя доменного состояния и не размещать доменную логику в Qt-объектах.
- Не выполнять commit Icechunk из кода ноды и не открывать независимые writer-сессии на каждом воркере.
- Не исполнять предложение AI без одобрения человека, проверенного kernel; не принимать от AI произвольный код.
- Не заменять самописным механизмом то, что нативно делает выбранная библиотека.
- Не читать backend MLflow напрямую через SQL, не дублировать experiment metrics через Pushgateway и не делать Grafana обязательной частью desktop UI.
- Не использовать `job_id`, `run_id`, `node_hash`, `correlation_id`, task key и dataset path как labels инфраструктурных метрик.
- Не изменять статус задания, ресурсы кластера или отмену по telemetry alert в обход CORE.

## 9. Skills

Загружать наиболее актуальный skill-файл при работе с задачей из его области. Полный индекс — `/develop/skills/SKILLS.md`.

| Skill | Файл | Загружать когда |
| --- | --- | --- |
| CI-expert | `/develop/skills/CI/SKILL.md` | Нужно написать CI pipeline, матрицу совместимости или запустить тесты фазы |
| UI-style | `/develop/skills/UI/SKILL.md` | Нужно создать оболочку, элементы, нодный граф, Monitoring Dock, view-модели |
| CORE-builder | `/develop/skills/CORE/SKILL.md` | Нужно написать kernel, политики, машину состояний, NATS JetStream и Project DB |
| CONTRACTS-keeper | `/develop/skills/CONTRACTS/SKILL.md` | Нужно создать или изменить контракт, envelope, `DatasetRef`, `NodeResult`, monitoring schema |
| GRAPTH-builder | `/develop/skills/GRAPTH/SKILL.md` | Нужно изменить WorkGraph, GroupSpec/SubGraph, GraphPatch, hashes, ExecutionSpec или компиляцию |
| STORAGE-manager | `/develop/skills/STORAGE/SKILL.md` | Нужно работать с Icechunk/MDIO, мандатами VIEWER, площадками, retention |
| WORK-builder | `/develop/skills/WORK/SKILL.md` | Нужно написать математику нод, среду воркеров, метрики нод и образ вычислителя |
| MANAGER-builder | `/develop/skills/MANAGER/SKILL.md` | Нужно настроить запуск, Dask, ресурсы, очереди, target discovery |
| TRACKING-expert | `/develop/skills/TRACKING/SKILL.md` | Нужно писать/читать MLflow: runs, метрики, lineage, workspaces, проекцию событий |
| MONITORING-expert | `/develop/skills/MONITORING/SKILL.md` | Нужно объединить CORE/MLflow/NATS/Dask telemetry, Monitoring Dock, alerts и service discovery |
| PROJECT-expert | `/develop/skills/PROJECT/SKILL.md` | Нужно изменить создание проекта, ревизии, бэкапы и версионирование |
| VIEWER-builder | `/develop/skills/VIEWER/SKILL.md` | Нужно написать VTK-движок, LOD, кэш и чтение снапшотов |
| RELIABILITY-expert | `/develop/skills/RELIABILITY/SKILL.md` | Нужно обеспечить идемпотентность, повторы, восстановление, dead-letter, тесты сбоев |
| PERFORMANCE-expert | `/develop/skills/PERFORMANCE/SKILL.md` | Нужно настроить чанкинг, конкурентность, бюджеты отклика и провести benchmark |
| LOGGING-expert | `/develop/skills/LOGGING/SKILL.md` | Нужно настроить логирование, `correlation_id`, журнал пользователя, ротацию |
| LANG-expert | `/develop/skills/I18N_L10N/SKILL.md` | Нужна интернационализация кода и локализация текста |
| MCP-builder | `/develop/skills/MCP/SKILL.md` | Нужна конфигурация подключения LLM-помощника через MCP |
| AI-control-manager | `/develop/skills/AI/SKILL.md` | Нужно написать tools, политики HITL и контроль качества агента |
| Security-expert | `/develop/skills/SECURITY/SKILL.md` | Нужно шифрование, авторизация, TLS, секреты |

## 10. Референсные программы

Ниже показаны продукты или репозитории — ориентиры по технологиям, визуалу и принципам работы:

1. **Внешний вид UI:**

- VS Code — основной референс по визуалу: цветовые токены, компоновка элементов рабочего окна.

2. **Инфраструктура «всё есть конфигурация» для MCP-сервера:**

- OpenCode — гибкая и открытая система подключения и конфигурации агентов и внешних сервисов.

3. **VIEWER-часть:**

- geotoolkit.js от SLB, но для десктопа. Функционал и принципы визуализации.
- napari — производительность просмотрщика, пирамиды и GPU-ускорение.