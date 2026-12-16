# ARCHITECT

Как устроен SeisFlow. Правила разработки и законы взаимодействия — в [AGENTS.md](AGENTS.md), механика реализации — в [skills](develop/skills/SKILLS.md), план работ — в [ROADMAP.md](ROADMAP.md). Поля и семантика контрактов определены только в skill [CONTRACTS-keeper](develop/skills/CONTRACTS/SKILL.md).

## 1. Обзор

SeisFlow — кроссплатформенное desktop-приложение для обработки сейсмических данных. Граф процедур строится в нодном редакторе, считается на Dask (ноутбук, облачная машина, кластер компании), данные хранятся в MDIO v1 поверх транзакционного хранилища Icechunk.

Приложение состоит из трёх плоскостей. Массивы между плоскостями не пересекают границу управляющей плоскости.

| Плоскость | Содержимое | Транспорт | Владелец истины |
| --- | --- | --- | --- |
| Управляющая | Команды, события, граф, ревизии, задания | NATS JetStream, Project DB | Project DB (CORE) |
| Данных | Амплитуды, заголовки, снапшоты | Прямое чтение и запись Icechunk | Icechunk |
| Наблюдения | Эксперименты, метрики, телеметрия | MLflow API, Prometheus, Dask | Каждый источник — своего вида |

Охват версий:

- **MVP** — сквозной сценарий `IMPORT_SGY → SORT → BPFILTER → OUT → просмотр → EXPORT_SGY` на синтетическом и реальном профилях, локально, без мониторинга, облака и защиты. Архитектура MVP совпадает с архитектурой V1; упрощения записаны в `MVP_decision.md`.
- **V1** — один пользователь, локальный и облачный расчёт, ветки и группы, табличные объекты, библиотека процедур, VTK-просмотрщик, Monitoring, безопасность.
- **V2** — несколько пользователей (пять обработчиков и их ИИ-ассистенты), PostgreSQL, корпоративное хранилище и кластер, ИИ-помощник, RAG и автоподбор параметров.

После установки приложение работает без сети. Сеть нужна облачным профилям, установке и обновлению.

### Модель угроз V1

Защищаем от трёх вещей:

- утечка секретов: ключи хранятся только в `keyring` ОС, в файлах, логах и контрактах лежат ссылки на записи;
- перехват трафика к облаку: TLS на всех облачных соединениях;
- ошибочные действия агента (V2): отдельные учётные данные NATS, права по subjects, песочница ветки `ai-<user_id>`, одобрение человеком через доверенный канал.

Не входят в модель: кража устройства, шифрование диска, вредоносный код под учётной записью пользователя ОС. Локальные службы слушают только `127.0.0.1`.

## 2. Структура

### Общий вид

```mermaid
architecture-beta
    group client(internet)[Рабочее место]
    group control(server)[Управляющая плоскость]
    group compute(cloud)[Вычисления]
    group data(disk)[Хранение и наблюдение]

    service ui(internet)[UI QtAds] in client
    service viewer(internet)[VIEWER] in client
    service monwin(internet)[Monitoring окно UI] in client

    service nats(server)[NATS JetStream] in control
    service core(server)[CORE kernel] in control
    service pdb(database)[Project DB] in control
    service mon(server)[MONITORING] in control

    service manager(server)[MANAGER] in compute
    service dask(cloud)[Dask workers] in compute

    service ice(disk)[Icechunk MDIO] in data
    service mlf(database)[MLflow] in data
    service prom(database)[Prometheus] in data

    ui:R --> L:nats
    viewer:R --> L:nats
    monwin:B --> T:mon
    nats:R --> L:core
    core:B --> T:pdb
    nats:B --> T:manager
    manager:R --> L:dask
    dask:B --> T:ice
    viewer:B --> T:ice
    core:L --> R:mlf
    mon:B --> T:prom
```

Схема показывает связи. Подписи частей:

- `UI` и `VIEWER` — Qt-процессы пользователя; `Monitoring окно` — отдельное окно процесса `UI`;
- `NATS JetStream` — единственный транспорт команд, событий и заданий;
- `CORE kernel` — единственный писатель доменного состояния;
- `MANAGER` — адаптер Dask, единственный писатель Icechunk;
- `Dask workers` — исполнители математики нод;
- `VIEWER` читает Icechunk напрямую по мандату, минуя брокер.

### Части и процессы

| Часть | Процесс | Стек | Ответственность | Владелец состояния |
| --- | --- | --- | --- | --- |
| CORE broker | `nats-server` | NATS JetStream | Доставка команд, событий, заданий | Доставка (не статус задания) |
| CORE kernel | `seisflow-core` | asyncio, pydantic, SQLAlchemy, nats-py | Валидация, ревизии, задания, outbox, супервизор | Project DB |
| Tracking | внутри `seisflow-core` | MLflow Client (SQLite) | Проекция событий в эксперименты | MLflow |
| MANAGER | `seisflow-manager` | dask.distributed, icechunk | Компиляция графа, сегменты, запись снапшотов | Execution journal (runtime) |
| WORK | процессы Dask-воркеров | numpy, scipy, pylops, torch | Математика нод | Нет |
| STORAGE | библиотека `/storage` | icechunk, multidimio, zarr, xarray | Доступ к MDIO, мандаты, retention | Icechunk |
| VIEWER | `seisflow-viewer` | Qt, PyQtGraph, VTK, matplotlib | Просмотр по `snapshot_id`, интерактив | Нет |
| MONITORING | `seisflow-monitoring` | nats.micro, MLflow API, Prometheus API | Read-only агрегация (запуск по требованию) | Нет (кэш эфемерен) |
| UI | `seisflow-ui` | PySide6, QtAds, NodeGraphQt | Главное окно, окно Monitoring, настройки; отображение и ввод | Раскладка окон (perspectives) |
| AI (V2) | `seisflow-ai` | MCP SDK, MLflow GenAI | Источник Proposal | Нет |

Prometheus и exporter устанавливаются вместе с extra `[cloud]` или `[corp]`. Dask-планировщик и воркеры в облаке и корпоративном контуре — отдельные процессы; локально их создаёт MANAGER.

### Окна и доки

Главное окно `seisflow-ui` построено на QtAds и содержит четыре дока. `Monitoring` и `VIEWER` — отдельные окна, их открывает панель активности.

| Элемент | Тип | Содержимое |
| --- | --- | --- |
| `Data` (`dock.data`) | док | Каталоги объектов проекта: пять фиксированных вкладок `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER`. Таблица `SEIS` имеет четыре колонки (`id`, `name`, `created_at`, `storage_uri`); происхождение набора открывается по клику |
| `Graph` (`dock.graph`) | центральная область (`CDockManager.setCentralWidget`) | Слева вкладки графов `graph_id` активной ветки, справа выпадающий список веток `branch_id`. Ветку можно открыть в отдельном доке со своими вкладками графов |
| `Manager` (`dock.manager`) | док | Задания, очередь, профили запуска |
| `Chat` (`dock.ai`) | док | В V1 нередактируемое сообщение «ИИ-помощник появится в V2» |
| `Monitoring` | отдельное окно процесса `seisflow-ui` | Панель текущего задания (раздел 11); данные берёт у `seisflow-monitoring` |
| `VIEWER` | окно | Просмотр набора по `snapshot_id` |

Один запуск приложения открывает один проект. Закрытие вкладки или дока не удаляет ветку и граф. Окна VIEWER работают нативно средствами Qt; сеанс окна задают `(mandate, snapshot_id)`. Падение `seisflow-viewer` не затрагивает UI, CORE и MANAGER, а супервизор перезапускает его. Политика ресурсов нескольких открытых окон не фиксируется до проверки производительности.

### Каталоги репозитория

```mermaid
treeView-beta
    "SeisFlow"
        "core"
            "contracts"
            "state"
            "broker"
            "kernel"
            "projections"
        "manager"
        "work"
            "runtime"
            "registry"
        "proc"
        "storage"
        "viewer"
            "session"
            "render"
        "monitoring"
        "ui"
            "shapes"
            "actions"
            "NodeGraphQt"
            "monitoring"
            "theme"
            "hidpi"
        "ai"
        "proj"
        "system"
        "settings"
        "config"
        "lang"
        "install_app"
        "tests"
        "develop"
        "docs"
```

| Каталог | Назначение |
| --- | --- |
| `/core/contracts` | Pydantic-контракты (чистый пакет) |
| `/core/state` | Схема Project DB, миграции, репозитории, inbox/outbox |
| `/core/broker` | Серверная часть NATS (streams, outbox publisher, dead-letter) и клиентский фасад `client.py` |
| `/core/kernel` | Актор мутаций, политики, машина состояний, супервизор |
| `/core/projections` | Восстановимые проекции (MLflow projector) |
| `/manager` | Адаптер Dask, компилятор, журнал, профили кластеров |
| `/work/runtime` | `TaskContext`, `ArrayBackend`, агрегатор метрик, плагины воркеров |
| `/work/registry` | Регистрация нод, проверка чистоты, экспорт дескрипторов, `Containerfile` |
| `/proc` | Ноды: `descriptor.py` (параметры), `cpu.py`, `gpu.py`; гиперпараметры по умолчанию в JSON |
| `/storage` | Адаптеры Icechunk и MDIO, мандаты, retention |
| `/viewer` | `session/` (мандат, чтение срезов, кэш) и `render/` (отрисовка) |
| `/monitoring` | Read-only сервис мониторинга |
| `/ui` | Оболочка Qt, контроллеры, окно Monitoring (`ui/monitoring`), форк NodeGraphQt, тема, HiDPI |
| `/proj` | Шаблоны проектов |
| `/system` | `SystemFacts`, пути данных, загрузчик настроек |
| `/settings` | Значения по умолчанию в JSON (каталог — раздел 12) |
| `/config` | Сгенерированные JSON Schema (только чтение) |
| `/lang` | Переводы `.ts` и `.qm` |
| `/install_app` | CLI `seisflow` и `binaries.json` |
| `/develop` | Skills, ADR, планы, бенчмарки |

### Раскладка пользовательских данных

Код и данные разделены. Каталог установки после установки доступен только для чтения.

```text
<install_dir>/                    код, /settings, /lang, /bin
<data_root>/                      SEISFLOW_DATA_ROOT или platformdirs.user_data_dir("SeisFlow")
├── users/<user>/                 переопределения настроек, history, mcp
├── db/                           seisflow.sqlite, mlflow.sqlite, manager.sqlite, jetstream/
├── logs/<part>/
├── backups/
└── projects/<project>/           project_root (меняется пользователем)
    ├── project.json              манифест-указатель
    ├── workspace.ini             раскладка QtAds
    └── icechunk/<project_id>.icechunk
```

Исходные SEG-Y читаются по абсолютному пути из любого каталога и никогда не удаляются и не перемещаются приложением. Базы данных и JetStream хранятся только на локальном диске. Репозиторий Icechunk может лежать на сетевом диске или в S3.

## 3. Слои и правила зависимостей

```mermaid
flowchart TD
    L4["L4 Интерфейсы: ui, viewer, ai"]
    L3["L3 Исполнение и наблюдение: manager, monitoring"]
    L2["L2 Предметная логика: core/kernel, core/projections, work/registry"]
    L1["L1 Адаптеры: core/state, core/broker, storage, work/runtime, proc/*/cpu.py, proc/*/gpu.py"]
    L0["L0 Фундамент: system, core/contracts, proc/*/descriptor.py"]
    L4 --> L3
    L4 --> L2
    L4 --> L1
    L4 --> L0
    L3 --> L2
    L3 --> L1
    L3 --> L0
    L2 --> L1
    L2 --> L0
    L1 --> L0
```

Правило: модуль импортирует только слои ниже своего. Исключения перечислены в таблице.

| Исключение | Основание |
| --- | --- |
| `proc/*/cpu.py`, `proc/*/gpu.py` → `work/runtime` | Ноды используют `TaskContext` и `ArrayBackend` |
| `ui`, `viewer`, `monitoring`, `manager`, `ai` → `core/broker/client.py` | Единый клиентский фасад NATS |
| `core/kernel` → `proc/*/descriptor.py` | Валидация параметров нод без численных библиотек |

Запреты (проверяются `ruff` `TID251` в `ruff.toml` каждого каталога, `ruff` `C901` и агентом `review`):

| Каталог | Не импортирует |
| --- | --- |
| `core/contracts`, `system`, `proc/*/descriptor.py` | Всё, кроме `pydantic`, stdlib и `platformdirs` |
| `core`, `manager`, `work`, `proc`, `storage`, `monitoring`, `ai` | `PySide6`, `vtkmodules`, `pyqtgraph`, `matplotlib`, `ui`, `viewer` |
| `core/kernel`, `core/state`, `core/projections` | `dask`, `distributed`, `torch`, `icechunk` (запись) |
| `ui`, `viewer` | `core/kernel`, `core/state`, `core/projections`, `manager`, `work`, `proc/*/cpu.py`, `proc/*/gpu.py`, `sqlalchemy`, `mlflow`, `dask` |
| `proc/*/gpu.py` | `torch` на уровне модуля (импорт внутри блок-функции на воркере) |
| `viewer` | Запись в Icechunk |
| Любой процесс, кроме воркера | Создание CUDA-контекста |

Qt существует только в `/ui` и `/viewer`. Доменная логика не живёт в Qt-объектах.

## 4. Модель данных и версий

```mermaid
erDiagram
    PROJECT ||--o{ BRANCH : "содержит"
    BRANCH ||--o{ GRAPH : "содержит"
    GRAPH ||--o{ GRAPH_REVISION : "ревизии"
    GRAPH ||--|| GRAPH_HEAD : "голова (CAS)"
    GRAPH ||--o{ LAYOUT : "по пользователю"
    BRANCH ||--o{ TABLE_OBJECT : "содержит"
    TABLE_OBJECT ||--o{ TABLE_REVISION : "ревизии"
    BRANCH ||--o{ DATASET : "наборы SEIS"
    DATASET ||--o{ DATASET_REF : "версии"
    BRANCH ||--o{ JOB : "запуски"
    JOB ||--|| EXECUTION_SPEC : "фиксирует"
    JOB ||--o{ NODE_RESULT : "результаты"
    NODE_RESULT }o--o{ DATASET_REF : "выходы"
    JOB ||--o{ SNAPSHOT_LEASE : "аренды"
    PROJECT ||--o{ TAG : "теги"
```

Иерархия: `Project → Branch (branch_id) → Graph (graph_id) → Group/SubGraph (node_path) → Node (node_id)`. Группа — один уровень вложенности, рекурсия не поддерживается.

- **Ветка** — песочница. Объекты ветки (графы, таблицы, наборы) не выходят за её границы. Вид ветки: `main`, `user`, `ai_assist`. Правила видов задаёт `/settings/core/policy.json`:
  - `main` защищена: её меняют `MergeBranch` и прямые правки человека, если политика разрешает;
  - `user` — ветки человека, человек создаёт, правит и удаляет их свободно;
  - `ai_assist` — одна фиксированная ветка `ai-<user_id>` на пользователя. Ассистент не создаёт ветки, читает и копирует ноды и графы из других веток в свою и правит свою ветку без одобрения. `MergeBranch` в `main`, `RunGraph` и ноды с внешними эффектами (`EXPORT_SGY`, `TRANSFER`, облачное размещение) требуют одобрения человека.
- **Граф** принадлежит ветке. Графы одной ветки связаны только через `DatasetRef` выходов `OUT` этой ветки.
- **Ревизия** `GraphRevision` неизменяема и хранит семантику: патч, `graph_hash`, родителя. Номер ревизии монотонен внутри `(branch_id, graph_id)`. Голова `(branch_id, graph_id)` — единица CAS: `expected_revision` сравнивается с ней. Полный снимок графа сохраняется каждые N ревизий.
- **Layout** — оформление (позиции, цвета, свёрнутость групп). Ключ `(branch_id, graph_id, user_id)`, правило last-writer-wins, команда `SetLayout` без ревизии, не меняет `graph_hash` и `expected_revision`. Смысловая подпись ноды (`title`) хранится в ревизии и не входит в хеши.
- **TableObject** — пикировки, мьюты, скоростные функции и прочие таблицы ветки (`VEL`, `MUTE`, `PICK`, `OTHER`). У каждого объекта свои неизменяемые ревизии с CAS; задание закрепляет `(object_id, revision)`. Скоростной куб — обычный набор MDIO.
- **Tag** неизменяем и указывает на `(branch_id, graph_id, revision)`; для данных — тег Icechunk `keep/...`.
- **MergeBranch** — команда человека. Графы и таблицы сливаются трёхсторонне по нодам и объектам (идентификаторы стабильны при ветвлении). Конфликт возвращает смысловой diff и решается правкой ветки-источника. Данные не копируются: в целевой ветке появляются записи наборов, указывающие на пути и снапшоты источника.
- **Проект** идентифицируется `project_id`; межпроектные ссылки (V2) строятся на нём. Отдельного счётчика ревизий проекта нет; именованное состояние проекта — набор тегов.
- **Удаление.** Ревизии и снапшоты физически не удаляются. `DeleteBranch` архивирует ветку. `DeleteProject` архивирует проект, а очистку Icechunk и MLflow kernel запускает после окна ожидания из `/settings/storage/retention.json`.

## 5. Контракты

Три уровня, одно определение на сущность:

| Уровень | Где живёт | Форма | Проверка |
| --- | --- | --- | --- |
| 1. Внутри процесса | Только память одного процесса | `@dataclass(frozen=True, slots=True)` | `mypy --strict` |
| 2. Через границу процесса | NATS, диск, Project DB, MCP, ответ ИИ-помощника | `pydantic.BaseModel`, `ConfigDict(frozen=True, extra="forbid")`, `schema_version` | Валидация на входе; `model_construct` только для доверенной реконструкции после валидации |
| 3. Только облако и корпоративный контур | `core/contracts/cloud/` | Pydantic-модели | Устанавливаются с extra `[cloud]` или `[corp]` |

Сущность определяется один раз: либо без сериализации (уровень 1), либо с сериализацией внутри (уровень 2). Дублирующих описаний «для сети» и «для локальной работы» нет. `SystemFacts` (ОС, сессия, экраны, CPU, GPU) — контракт уровня 1: каждый процесс вычисляет его в памяти при старте, файла на диске нет.

Ключевые контракты (полные поля — в CONTRACTS-keeper):

```mermaid
requirementDiagram
    requirement envelope_req {
        id: C1
        text: "Каждое сообщение несёт command_id, expected_revision, schema_version; actor выводит kernel из идентичности отправителя"
        risk: high
        verifymethod: test
    }
    requirement patch_req {
        id: C2
        text: "GraphPatch атомарен, применяется к голове (branch_id, graph_id) через CAS и не содержит запуска"
        risk: high
        verifymethod: test
    }
    requirement spec_req {
        id: C3
        text: "ExecutionSpec неизменяем, хранится в Project DB, по NATS передаётся ссылкой с digest"
        risk: high
        verifymethod: test
    }
    requirement ref_req {
        id: C4
        text: "DatasetRef всегда закреплён snapshot_id и не содержит секретов"
        risk: high
        verifymethod: test
    }
    element envelope_model {
        type: "pydantic Envelope"
    }
    element patch_model {
        type: "pydantic GraphPatch"
    }
    element spec_model {
        type: "pydantic ExecutionSpec"
    }
    element ref_model {
        type: "pydantic DatasetRef"
    }
    envelope_model - satisfies -> envelope_req
    patch_model - satisfies -> patch_req
    spec_model - satisfies -> spec_req
    ref_model - satisfies -> ref_req
```

Через NATS, MLflow, результаты Dask и координационные примитивы Dask массивы не передаются: между частями ходят только `DatasetRef`, `NodeResult` и малые статистики.

---

## 6. События

### Хронология основного сценария

```mermaid
eventmodeling
    tf 01 ui Graph
    tf 02 cmd GraphPatch
    tf 03 evt GraphRevisionCreated
    tf 04 rmo WorkGraphView ->> 03
    tf 05 cmd RunGraph
    tf 06 evt JobQueued
    tf 07 pcr ManagerCompile
    tf 08 evt NodeResultRecorded
    tf 09 evt JobSucceeded
    tf 10 rmo JobStatus ->> 06 ->> 08 ->> 09
    tf 11 pcr TrackingProjector
    tf 12 evt TrackingRunBound
```

События создаёт только kernel и только после фиксации в Project DB. Проекции (`WorkGraphView`, `JobStatus`, эксперименты MLflow) восстанавливаются из событий и не являются источником истины.

### Путь команды

```mermaid
sequenceDiagram
    participant C as UI, VIEWER или AI
    participant N as NATS
    participant K as Kernel
    participant D as Project DB
    participant P as Outbox publisher
    C->>N: core.cmd.graph, Envelope
    N->>K: сообщение в ограниченную очередь
    K->>K: actor, права, inbox, CAS, валидация
    K->>D: транзакция: состояние, событие, outbox
    D-->>K: commit
    K-->>C: CommandResult
    P->>D: чтение outbox по возрастанию id
    P->>N: evt.PROJECT.graph.GraphRevisionCreated, Nats-Msg-Id
    N-->>C: событие, догоняющее по cursor
```

Гарантии:

- доставка — «минимум один раз»; эффект однократен за счёт `command_id` (inbox), `expected_revision` (CAS) и `message_id` (дедупликация получателя);
- подтверждение (`ack`) сообщения JetStream отправляется после долговечного результата;
- порядок событий одного агрегата задаёт номер ревизии, а не порядок доставки;
- клиент после переподключения получает снимок проекции и догоняет события от сохранённого cursor; чтение потока `EVENTS` с начала запрещено.

### Предложения ассистента (V2)

| Состояние | Переход |
| --- | --- |
| `PENDING_APPROVAL` | Агент отправил Proposal; kernel сохранил его с базовой ревизией |
| `APPLIED` | Человек одобрил через `human-approval-channel`, kernel повторно проверил права, срок и CAS |
| `CONFLICT` | Голова ветки ушла вперёд; ассистент получает новую ревизию и формирует новое предложение |
| `REJECTED` | Человек отклонил |
| `EXPIRED` | Истёк срок из `/settings/core/policy.json` |

Человек одобряет итоговый смысловой diff, а не каждый шаг ассистента внутри его ветки.

## 7. Процессы

### Обработка команды

```mermaid
flowchart TD
    A["Envelope на core.cmd"] --> B{"Схема и размеры допустимы?"}
    B -- нет --> R1["rejected: SCHEMA_INVALID"]
    B -- да --> C["actor из идентичности отправителя"]
    C --> D{"Права на агрегат и действие есть?"}
    D -- нет --> R2["rejected: FORBIDDEN"]
    D -- да --> F{"command_id уже в inbox?"}
    F -- да --> R3["вернуть сохранённый CommandResult"]
    F -- нет --> E{"Агент и действие требует одобрения?"}
    E -- да --> PA["pending_approval: Proposal сохранён в inbox"]
    E -- нет --> G{"expected_revision равен голове?"}
    G -- нет --> R4["rejected: REVISION_CONFLICT"]
    G -- да --> H{"Семантическая проверка пройдена?"}
    H -- нет --> R5["rejected: код, путь, порт"]
    H -- да --> I["транзакция: состояние, событие, outbox"]
    I --> J["accepted: ревизия, идентификаторы событий"]
```

### Жизненный цикл задания

Переходы фиксирует только kernel. Таблица переходов — в skill CORE-builder.

```mermaid
flowchart TD
    S["SUBMITTED: RunGraph принят"] --> V{"Входы закреплены snapshot_id?"}
    V -- нет --> F0["FAILED: SNAPSHOT_NOT_PINNED"]
    V -- да --> VAL["VALIDATED: ExecutionSpec сохранён"]
    VAL --> Q["QUEUED: outbox публикует dispatch"]
    Q --> H{"Нужно решение человека?"}
    H -- да --> WH["WAITING_FOR_HUMAN"]
    WH -- resume --> D
    WH -- cancel --> CR
    H -- нет --> D["DISPATCHED: MANAGER записал journal"]
    D --> R{"Ресурсов достаточно?"}
    R -- нет --> WR["WAITING_FOR_RESOURCES"]
    WR -- ресурсы появились --> RUN
    R -- да --> RUN["RUNNING: сегменты считаются в Dask"]
    RUN --> C{"Итог сегментов"}
    C -- все успешны --> CM["COMMITTING: commit Icechunk"]
    C -- часть нод упала --> PF["PARTIALLY_FAILED: отчёт по нодам"]
    C -- сегмент упал --> FL["FAILED"]
    CM --> OK["SUCCEEDED"]
    FL -- RetryJob по политике --> RW["RETRY_WAIT"]
    RW --> Q
    RUN -. отмена .-> CR["CANCEL_REQUESTED"]
    CR --> CI["CANCELLING"]
    CI --> CC["CANCELLED"]
```

`RetryJob` — единственная команда, создающая новый `attempt`. Повторы задач Dask, потеря воркера и повторная доставка сообщения остаются внутри того же `attempt`.

### Восстановление после сбоя

```mermaid
flowchart TD
    A["Рестарт seisflow-core"] --> B["Миграции Project DB"]
    B --> C["Outbox publisher продолжает с первой неопубликованной строки"]
    C --> D["Для заданий вне терминальных статусов: состояние journal MANAGER"]
    D --> E{"Запись journal"}
    E -- нет записи --> E1["Повторить dispatch с тем же job_id и attempt"]
    E -- COMPILING --> E2["Чистая компиляция повторяется, план сверяется"]
    E -- RUNNING --> E3["Сегмент пересчитывается: коммита ещё нет"]
    E -- COMMITTING --> E4{"Снапшот с метаданными job_id, attempt, segment_id есть в ancestry?"}
    E4 -- да --> E5["snapshot_id привязывается к NodeResult"]
    E4 -- нет --> E6["Запись и commit повторяются"]
    E -- RESULTS_PUBLISHED --> E7["NodeResult публикуется повторно с теми же message_id"]
```

Локальный Dask-кластер принадлежит процессу MANAGER и гибнет вместе с ним, поэтому восстановление не опирается на состояние планировщика. Состояние живого Dask — диагностика и не доказывает ни результат, ни commit.

### Слияние веток

```mermaid
flowchart TD
    A["MergeBranch источника в цель, команда человека"] --> B{"Голова цели равна базе источника?"}
    B -- да --> FF["Fast-forward: голова цели = голова источника"]
    B -- нет --> TW["Трёхстороннее слияние по node_id, рёбрам и TableObject"]
    TW --> CF{"Одна сущность изменена в обеих ветках?"}
    CF -- да --> RJ["rejected: MERGE_CONFLICT и смысловой diff"]
    CF -- нет --> NR["Новая ревизия цели"]
    FF --> L
    NR --> L["Наборы источника входят в цель как read-only DatasetRef на прежние пути и снапшоты"]
    L --> T["Теги keep закрепляют снапшоты"]
```

Данные не копируются: каждая ветка пишет только в своё пространство путей (раздел 9), а чужие наборы доступны как read-only ссылки, создаваемые командой `LinkDataset` или слиянием.

### Класс заданий `PREVIEW`

Предпросмотр параметров на выборке (сейсмограмма, окно трасс, срез). Класс `job_class = PREVIEW` резервируется контрактами с первого дня; расчёт только локальный.

- Kernel проверяет черновые параметры, не создаёт ревизию и хранит задание в таблице `preview_jobs` с TTL.
- MANAGER считает замыкание предков выбранной ноды на выборке с наивысшим приоритетом.
- Результат пишется в scratch-ветку Icechunk `preview/<session>` с коротким сроком хранения; VIEWER получает мандат на её снапшот.
- Запуски MLflow и записи в историю ревизий не создаются.
- Новый запрос той же вкладки отменяет предыдущий.

---

## 8. Модель вычислений

### Компиляция и сегменты

MANAGER принимает неизменяемый `ExecutionSpec`, раскрывает группы до листовых нод, отсекает ноды вне замыкания предков выбранных выходов, подставляет результаты из кэша по `node_hash`, оценивает ресурсы, делит граф на сегменты и строит ленивые коллекции Dask через `build()` нод. Планирование задач, повторы и размещение выполняет Dask.

**Сегмент** — единица записи и commit. Граница сегмента обязательна:

- на выходе `OUT` или `TRANSFER` и на ноде с `materialize=true`;
- при смене кластера или площадки хранения;
- на месте попадания в кэш.

Между сегментами передаются только `DatasetRef` с закреплённым `snapshot_id`.

**Стадия** — максимальная связная часть сегмента с одним устройством и одним набором ресурсов. Смена устройства CPU ↔ GPU — граница стадии. Стадии сегмента выполняются последовательно одним клиентом Dask:

1. Каждая стадия, кроме последней, завершается `Client.persist(..., resources=…)`. Результат остаётся в памяти и в spill-области кластера, запись в хранилище не выполняется.
2. Следующая стадия строится поверх persisted-коллекции.
3. Последняя стадия записывается в Icechunk (`to_icechunk` или `store_dask`) и закрывается единым commit сегмента.

Внутри стадии все слои имеют одинаковые ресурсы, поэтому Dask применяет к ней полную оптимизацию. Если оценка межстадийных данных превышает квоту памяти и spill кластера, MANAGER превращает границу стадии в границу сегмента с материализацией.

Причина разделения: Dask сливает соседние блочные слои в одну задачу (`optimize_blockwise`). Наблюдения на `dask 2026.8.0` при послойных аннотациях `dask.annotate(resources=…)` CPU-слоя и GPU-слоя:

- по умолчанию GPU-аннотация теряется, и задача выполняется на кластере без GPU-воркера;
- при `optimization.fuse.active=False` на кластере с раздельными CPU- и GPU-воркерами задание не завершается.

Ресурсы на уровне вызова (`Client.persist` и `Client.compute` с `resources=`) для однородной стадии отрабатывают корректно: цепочка GPU-слоёв выполняется на GPU-воркере, а связка «CPU-стадия, `persist`, GPU-стадия» даёт ожидаемый результат; запрос GPU-ресурса на кластере без такого воркера остаётся в ожидании. Отключать оптимизацию целиком (`optimize_graph=False`) допустимо только для диагностики.

### Размер чанка и режимы исполнения

- Целевой размер чанка — доля от лимита памяти одного воркера (CPU) или VRAM (GPU) с нижней и верхней границами, выровненный по целым трассам и сейсмограммам; формула и границы — в skill PERFORMANCE-expert и в `/settings/manager/chunking.json`. Ось времени не режется для одномерных фильтров и БПФ вдоль времени.
- Пользовательские настройки ресурсов — проценты от максимума. Перед запуском MANAGER переводит проценты в абсолютные значения (`n_workers`, `memory_limit_bytes`) и фиксирует их в `ExecutionSpec`.
- Если набор состоит менее чем из двух чанков, а граф не содержит GPU-стадий, MANAGER выполняет тот же ленивый граф на локальном планировщике (`threads`) без `LocalCluster`. Код нод один и тот же. Запись в Icechunk через `icechunk.xarray.to_icechunk` работает на этом планировщике без `Client`. Граф с GPU-стадией всегда идёт на кластер, даже если набор мал: CUDA-контекст создаётся только в процессе воркера.
- Локальный кластер: `LocalCluster(processes=True, memory_limit=…, resources={"CPU": 1})`. Вычисления выполняют дочерние процессы, и GIL процесса MANAGER не блокируется. Лимит памяти воркера — доля доступной RAM, чтобы Dask сбрасывал данные на диск, а не вызывал OOM-killer.
- На машине с GPU MANAGER добавляет отдельный воркер с ресурсом `GPU` (`Nanny(resources={"GPU": 1})`). Стадия с `resources={"GPU": 1}` выполняется на нём, CPU-стадия — на остальных воркерах (проверено на `dask 2026.8.0`).
- Параллелизм по классам заданий (`RUN`, `PREVIEW`) задаётся в `/settings/manager/parallelism.json`, значения по умолчанию — в PERFORMANCE-expert. Приоритеты: `high` и `low`.

### Процедуры, pylops и устройства

Математика процедур строится на `pylops`: он нативно реализует основные операторы обработки сейсмических данных и поставляется в default-установке и в профиле `--worker`.

- Процедура — каталог `/proc/<name>/` с общим описанием параметров `descriptor.py` (единственная параметризация для пользователя и ИИ) и реализациями `cpu.py` и `gpu.py`.
- `cpu.py` обязателен. Процедура получает `gpu.py` только тогда, когда второй бэкенд оправдан: GPU-вариант является основным в конвейере (например, распространение волн, когда CPU-ноды стоят в нём лишь препроцессингом и переносы между устройствами нежелательны), либо синтаксис и модель вычислений на GPU иначе, чем на CPU (операторы `pylops`, для которых нужна GPU-версия), либо CPU-вариант не даёт нужной скорости.
- Бэкенды GPU: операторы `pylops` работают на GPU через `cupy` (extra `pylops[gpu-cu13]`, только NVIDIA на Linux и Windows); собственные GPU-ядра проекта пишутся на `torch` (CUDA и MPS). Оба GPU-фреймворка существуют только в процессе воркера. Оператор `pylops` не принимает тензоры `torch` (результат умножения оператора на тензор — массив NumPy); данные между CuPy и torch передаются без копирования через DLPack (проверка — Issue 0.2.1.1). На macOS и AMD процедуры на `pylops` выполняются на CPU с `DEVICE_FALLBACK`.
- Гиперпараметры у обеих реализаций одни и те же; различаются только блок-функции.
- Требование DRY проверяется внутри одной реализации, но не между `cpu.py` и `gpu.py` одной процедуры.
- Выбор устройства выполняется на воркере: `TaskContext` создаётся в задаче и не передаётся между задачами. `ArrayBackend` на воркере переносит блок на устройство и возвращает массив в формате, принятом Dask.
- Если запрошено устройство `gpu`, а оно недоступно или процедура не поддерживает его (например, MPS): при `strict_device=True` задание завершается ошибкой `DEVICE_UNAVAILABLE`; иначе выполняется явный резерв на CPU с предупреждением `DEVICE_FALLBACK`, фактическое устройство записывается в `NodeResult`, а `node_hash` вычисляется по фактическому устройству (для процедур с `device_sensitive=True`). Резервное выполнение на CPU никогда не помечается как `gpu`.
- Точность и поведение GPU на разных ОС проверяются тестами эквивалентности CPU и GPU в допуске, заданном процедурой (skills SEISMIC и TESTING).

### Закрытые инварианты исполнения

- Нода — чистая функция над ленивыми массивами: не вызывает `compute`/`persist`, не коммитит, не пишет в MLflow и NATS.
- Commit Icechunk выполняет только MANAGER; воркеры участвуют через `icechunk.dask.store_dask` и `icechunk.xarray.to_icechunk`.
- `attempt` назначает только CORE (`RunGraph`, `RetryJob`).
- Метрики нод — малые, ограниченные по числу точек и именам из allowlist, и идут по каналу `WORK → MANAGER → CORE → MLflow`.

## 9. Модель хранения

- Один репозиторий Icechunk на проект на площадку хранения (`local`, `s3:<profile>`, позже `corp:<profile>`). Репозиторий — единица версии данных: версия набора — `snapshot_id`.
- Данные пишутся в ветку `main` репозитория. Изоляция веток графа обеспечена пространством путей групп:

  ```text
  /<branch_id>/<dataset_id>/<job_id>/<output_id>
  ```

  Воркеры разных заданий и разных веток никогда не пишут в одну группу, поэтому коммиты разных заданий не пересекаются, а `Session.commit(rebase_with=ConflictDetector(), rebase_tries=N)` примиряет параллельные коммиты в непересекающиеся группы. Запись двух сессий в одну группу завершается `RebaseFailedError` — типизированным отказом, а не повтором вслепую.
- **Один атомарный commit на сегмент.** Все `OUT` и `TRANSFER` сегмента и LOD-пирамиды пишутся в свои группы до единого `commit()`. Метаданные commit: `branch_id`, `graph_id`, `job_id`, `attempt`, `segment_id`, `group_ids`, `node_ids`, `output_ports`, `correlation_id`. Сегмент, у которого нет записей, commit не создаёт.
- Читатели (расчёт, VIEWER) открывают `readonly_session(snapshot_id=…)`. Чтение по ветке — только для навигации и немедленно превращается в `snapshot_id`.
- **Scratch-ветка** Icechunk `preview/<session>` служит классу `PREVIEW`; её удаляют по истечении срока хранения.
- **Кэш и сборка мусора.** Результат переиспользуется по `node_hash` для детерминированных нод. Таблица `snapshot_leases` в Project DB (создаётся при фиксации `ExecutionSpec` и при попадании в кэш, снимается при терминальном статусе задания) защищает снапшоты от удаления. Сборка выполняется по LRU в пределах квоты `/settings/storage/cache.json` (доля свободного места) для снапшотов без тегов и без аренды: `expire_snapshots` затем `garbage_collect`. Снапшоты под тегом `keep/...` не удаляются.
- **Слияние веток** не копирует байты (раздел 7). `reset_branch` в Icechunk используется только как fast-forward в пределах одной ветки Icechunk; операции слияния и ребейза между ветками Icechunk не существуют, и приложение на них не опирается.
- **Импорт SEG-Y** (`IMPORT_SGY`). Нативный `mdio.segy_to_mdio` пишет только в каталог Zarr (`UPath`), а не в хранилище Icechunk. Импорт в MVP: `segy_to_mdio` → временный каталог → `to_icechunk` → удаление временного каталога (запись в `MVP_decision.md`). Импорт V1 — потоковый инжестор на базе `mdio.ingestion` (`SchemaResolver`, `Grid`, `build_mdio_dataset`) и `icechunk.dask.store_dask` без второй копии на диске. Тот же инжестор лежит в основе расширения SEG-D.
- **Экспорт SEG-Y** (`EXPORT_SGY`). Блоки читаются из `readonly_session(snapshot_id)` и записываются функцией `mdio.segy.blocked_io.to_segy`, принимающей ленивые массивы; склейку блоков в итоговый файл выполняет `mdio.segy.creation.concat_files`. Промежуточной копии MDIO на диске нет (проверка связки — Issue 0.2.1.2).
- **Оптимизированные доступы** (`fast_<dim>`). Формируются ленивым `rechunk` в том же сегменте и записываются в тот же commit; сжатие без потерь (Blosc или Zstd) по умолчанию, ZFP — только по явному флагу пользователя. `mdio.optimize_access_patterns` не вызывается: он изменяет обычный Zarr по пути из `dataset.encoding["source"]` и включает ZFP по умолчанию.
- Заголовки трасс `raw_headers` (`V240`) и структурированные заголовки записываются Icechunk, но тип `RawBytes` не закреплён спецификацией Zarr v3. Обновление `zarr`, `icechunk`, `mdio` допускается только после прохождения бинарного round-trip теста (`amplitude`, `trace_mask`, `raw_headers`, структурные `headers`).
- Метаданные набора хранят `crs` (EPSG или WKT) и применённые скаляры `scalco`/`scalel`. Внутренние единицы — метрические; время хранится в секундах, отображается в миллисекундах.

## 10. Стыки MLflow, Icechunk, Dask, MDIO

| Стык | Факт | Решение |
| --- | --- | --- |
| MDIO → Icechunk (импорт) | `segy_to_mdio` и `blocked_io.to_zarr` принимают только `UPath` и открывают его через `zarr.open_group` в процессах `spawn` | Раздел 9: staging в MVP, потоковый инжестор в V1 |
| Icechunk → MDIO (экспорт) | `blocked_io.to_segy` принимает ленивые массивы | Потоковый экспорт без копии |
| Заголовки в Zarr v3 | `to_icechunk` записывает и читает `float32`, `bool`, `RawBytes(240)` и структурные dtype; Zarr предупреждает о нестабильном формате `RawBytes` | Блокирующий round-trip тест |
| Оптимизация доступа MDIO | `optimize_access_patterns` меняет обычный Zarr и включает ZFP | Не используется (раздел 9) |
| Ветки Icechunk | Нет слияния и ребейза между ветками; `Session.rebase` работает внутри одной ветки; `reset_branch` переставляет указатель | Одна ветка данных, изоляция по путям (раздел 9) |
| Dask: ресурсы и оптимизация | Слияние блочных слоёв теряет аннотации слоёв; `optimization.fuse.active=False` не останавливает склейку блочных слоёв; задача, требующая отсутствующий ресурс, ожидает вечно | Граница стадии при смене устройства; ресурсы на уровне вызова (раздел 8) |
| Dask: запись | `to_icechunk` выполняется на локальном планировщике `threads` без `Client`; при наличии `Client` — на кластере | Fast-path для малых наборов (раздел 8) |
| MLflow workspaces | Изоляция работает только при `MLFLOW_ENABLE_WORKSPACES=true`; имя — `^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`, до 63 символов; активный workspace хранится в `ContextVar` | Раздел 11 |

## 11. Tracking, мониторинг и наблюдение

### MLflow

MLflow — проекция событий CORE, не источник истины. Локально это `MlflowClient(sqlite:///<data_root>/db/mlflow.sqlite)` внутри процесса `seisflow-core`; отдельный сервер не запускается. Интерфейс `mlflow ui` пользователь запускает вручную в терминале. Для облака и корпоративного контура меняется только `tracking_uri`; код проектора тот же.

| Сущность SeisFlow | MLflow |
| --- | --- |
| Ветка | Workspace `<project_slug>-<branch_slug>` |
| Граф `graph_id` | Experiment `graph/<graph_id>` |
| Задание `job_id` | Parent run |
| Лист `(node_id, attempt)` | Nested run |
| Группа, `node_path`, `branch_id`, `project_id` | Теги `seisflow.*` |

Правила:

- Переменная `MLFLOW_ENABLE_WORKSPACES=true` обязательна для процесса проектора.
- Имя workspace строится функцией нормализации: строчные латинские буквы, цифры, дефис, длина не больше 63; уникальность обеспечивает короткий суффикс от UUID проекта. Пример имени ветки ассистента: `p-a1b2c3-ai-matvey`. Окно создания ветки показывает это правило и пример в виде подсказки рядом с полем.
- Активный workspace хранится в `ContextVar`; проектор устанавливает его в начале каждой задачи обработки события и не полагается на состояние предыдущей задачи.
- Отказ MLflow не останавливает расчёт: проектор догоняет события из `EVENTS` после восстановления.

### Мониторинг

Окно Monitoring — отдельное окно процесса `seisflow-ui` (не док), открывается с панели активности. Код окна лежит в `/ui`; данные оно получает запросами `monitoring.query.*` к сервису `seisflow-monitoring`. Показывает три вещи: сколько осталось и на какой ноде идёт задание; хватит ли памяти и диска; почему медленно (задачи по состояниям, загрузка CPU и GPU, очередь). Четвёртая секция — метрики нод из MLflow. Сервис `seisflow-monitoring` только читает: статус задания и связи берёт у CORE, историю метрик — у MLflow API, состояние кластера — у Dask (`scheduler_info`) и, при наличии, у Prometheus. Список кластеров и целей телеметрии сервис получает у MANAGER запросом `manager.query.targets`; файлы `file_sd` для Prometheus (расширения `[cloud]` и `[corp]`) записывает атомарно только MONITORING. Каждый ответ содержит `observed_at` и независимое состояние источника (`OK`, `STALE`, `UNAVAILABLE`, `NOT_CONFIGURED`). `NOT_CONFIGURED` — штатное состояние необязательного источника. Мониторинг не меняет статус задания и не управляет кластером.

## 12. Транспорт, процессы и профили

### Топология NATS

| Subject или поток | Назначение | Retention |
| --- | --- | --- |
| `core.cmd.<aggregate>.<command>` | Команды и Proposal (request/reply, `nats.micro`); агрегаты `project`, `branch`, `graph`, `job`, `table`, `dataset` | — |
| `core.cmd.approval.<command>` | Решения по предложениям | — |
| `core.cmd.interact.<command>`, `core.cmd.table.<command>` | Команды VIEWER: сеансы `PREVIEW`, пикировки, мьюты | — |
| `core.query.<query>` | Чтение: граф, реестр, связь задания, `ExecutionSpec` | — |
| `core.mandate.issue`, `core.mandate.refresh` | Мандаты VIEWER | — |
| `manager.query.targets` | Факты MANAGER о кластерах и целях телеметрии (`nats.micro`, только чтение) | — |
| `monitoring.query.<query>` | Запросы окна Monitoring к сервису `seisflow-monitoring` (`nats.micro`, только чтение) | — |
| `core.cmd.system.<command>` | Управление службами: запуск `seisflow-monitoring` по требованию, «Остановить все службы» (обрабатывает супервизор) | — |
| Поток `EVENTS`, `evt.<project>.<aggregate>.<type>` | События для UI и проекций | limits |
| Поток `WORK`, `work.dispatch.high`, `work.dispatch.low`, `work.cancel` | Задания MANAGER | workqueue |
| Поток `STATUS`, `status.<job>.<node>` | `NodeResult`, `NodeMetricBatch` | workqueue |
| Поток `DLQ`, `dlq.<source>` | Сообщения, исчерпавшие попытки | limits |
| `progress.<job>` | Прогресс в реальном времени, без хранения | Core NATS |
| `viewer.sync.<project>` | Синхронизация камеры окон VIEWER, без хранения | Core NATS |

Сообщения несут только `Envelope` и ссылки. Тело `ExecutionSpec` (до лимита `max_spec_bytes` из `/settings/core/kernel.json`; превышение отклоняется кодом `SPEC_TOO_LARGE`) хранится в Project DB; в `WORK` публикуется `{job_id, attempt, spec_digest, service_class}`, MANAGER получает тело через `core.query.execution_spec` и сверяет digest.

### Права процессов

Каждому процессу выдаётся собственная пара ключей NATS с минимальными правами по subjects.

| Процесс | Публикует | Подписывается |
| --- | --- | --- |
| UI | `core.cmd.>`, `core.query.>`, `monitoring.query.>` | `evt.>`, `progress.>` |
| VIEWER | `core.cmd.interact.>`, `core.cmd.table.>`, `core.mandate.>`, `viewer.sync.>` | `evt.*.dataset.>`, `viewer.sync.>` |
| MANAGER | `status.>`, `progress.>`, `core.query.>` | `work.>`, `manager.query.>` |
| CORE | `evt.>`, `$JS.API.>` | `core.cmd.>`, `core.query.>`, `core.mandate.>`, `status.>` |
| MONITORING | `core.query.>`, `manager.query.>` | `evt.>`, `monitoring.query.>` |
| AI (V2) | `core.cmd.graph.>`, `core.cmd.job.>`, `core.cmd.table.>`, `core.query.>` | `evt.>` |
| Telegram-шлюз (V2) | `core.cmd.approval.>` | `evt.*.proposal.>` |

Право `core.cmd.approval.>` принадлежит только роли `human-approval-channel`: локальному UI и, в V2, доверенному шлюзу уведомлений. Ключи ИИ-агента в эту роль не входят. Права фиксируются в `/settings/broker/accounts.json`. В MVP все процессы работают на `127.0.0.1` без разделения ключей; разделение вводится вместе с безопасностью V1.

### Профили запуска

| Профиль | Процессы |
| --- | --- |
| MVP | `nats-server`, `seisflow-core` (с проектором MLflow), `seisflow-manager` (локальный Dask), `seisflow-ui`, `seisflow-viewer` |
| V1 Local-lite | MVP; `seisflow-monitoring` запускает супервизор по команде `core.cmd.system.StartService` из окна Monitoring и останавливает после закрытия окна; Prometheus выключен, секция кластера строится из `scheduler_info` |
| V1 Cloud | Local-lite; удалённый Dask (`ClusterProvider`: Dask Gateway либо одиночный планировщик с TLS), S3; Prometheus и exporter по extra `[cloud]` |
| V2 Corp | Серверный `seisflow-core` на PostgreSQL, корпоративное хранилище и кластер, OIDC, `seisflow-ai`, Telegram-шлюз |

Процессы запускает и перезапускает супервизор в `seisflow-core` с ограниченной экспоненциальной задержкой. Падение любого процесса, кроме `nats-server` и `seisflow-core`, не останавливает остальные.

### Поддерживаемые платформы

| Платформа | Процессор | Ускоритель | Статус |
| --- | --- | --- | --- |
| Linux | x86_64 | CPU, NVIDIA CUDA | Поддерживается, тестируется |
| Linux | aarch64 | CPU, NVIDIA CUDA (при наличии драйвера) | Поддерживается, тестируется |
| Windows | x86_64 | CPU, NVIDIA CUDA | Поддерживается, тестируется |
| macOS | arm64 | CPU, MPS | Поддерживается, тестируется |
| macOS | x86_64 | CPU (torch не устанавливается) | Поддерживается, тестируется |
| Прочие (Windows ARM64, macOS/Windows 32-bit, ARM Linux 32-bit, AMD ROCm, TPU) | — | — | Без гарантий; принимаются исправления сообщества |

Минимальные среды Pre-Flight: Linux x86_64 — glibc 2.34, Linux aarch64 — glibc 2.39, Windows — 10/11 x86_64, macOS — 14 (обе архитектуры). Границы задают wheels PySide6 6.12 (`manylinux_2_34` / `manylinux_2_39` / `macosx_14_0`). До выпуска V1 команда `seisflow --install` рассчитана на checkout исходников; packaged `install_dir` и wheel-дистрибутив вводятся в Issue 2.4.3.1.

Qt сам выбирает платформенный плагин (`windows`, `cocoa`, `wayland`, `xcb`); переменная `QT_QPA_PLATFORM` по умолчанию не задаётся. На Linux до создания `QApplication` проверяется доступность графической среды (`WAYLAND_DISPLAY`, `DISPLAY` и каталог плагинов); при неработающем Wayland приложение переключается на X11 (`QT_QPA_PLATFORM=xcb`), а без графической среды `QApplication` не создаётся и процесс может работать в режиме CLI или без дисплея.

### Настройки

Значения по умолчанию лежат в `/settings` в виде JSON, проверяемого pydantic-моделью. Пользовательские переопределения лежат в `<data_root>/users/<user>/`; побеждает пользовательское значение. Один загрузчик (`/system`) читает оба уровня и глубоко их сливает. Настройки ресурсов задаются в процентах от максимума.

Каталог файлов: `core/kernel.json`, `core/policy.json`, `core/mandate.json`, `broker/streams.json`, `broker/consumers.json`, `broker/accounts.json`, `security/roles.json`, `manager/clusters.json`, `manager/parallelism.json`, `manager/chunking.json`, `manager/threads.json`, `manager/progress.json`, `work/metrics.json`, `storage/locations.json`, `storage/icechunk.json`, `storage/cache.json`, `storage/retention.json`, `project/backup.json`, `monitoring/*.json`, `perf/budgets.json`, `logging.json`, `network.json`, `ui/tokens.json`, `ui/hidpi.json`, `ui/shortcuts.json`, `viewer/threads.json`, `viewer/gpu.json`, `tracking.json`.
