# Гриллинг SeisFlow (раунд 2): предлагаемые решения

Ответы по умолчанию на вопросы из `Questions_v2.md`. Все технические выводы по `icechunk 2.3.1`, `mdio 1.2.3`, `zarr 3.4.1`, `xarray 2026.9.0`, `dask/distributed 2026.8.0` и `mlflow 3.18.0` подтверждены прямым запуском в `.venv` проекта.

Если согласны с решением, в `Questions_v2.md` достаточно указать `ID: <код>`. После вашего подтверждения эти решения фиксируются в `ARCHITECT.md`, `AGENTS.md`, `ROADMAP.md`, skills и `.opencode/`.

---

## Сводка ключевых решений раунда 2

| # | Решение | Вопросы |
|---|---|---|
| 1 | Icechunk хранит ветки графа на ветке `main` с изоляцией по пути `/<branch_id>/<dataset_id>/<job_id>/<output_id>` (zero-copy merge) **либо** на ветках Icechunk со ссылочным merge + `keep/`-тегами — **никакого несуществующего cross-branch `rebase`** | S1 |
| 2 | Один атомарный `commit()` Icechunk на исполняемый сегмент в одном репозитории; в метаданных — `branch_id`, `job_id`, `attempt`, `group_ids`, `node_ids`, `output_ports`; LOD пишется до `commit()` | S2 |
| 3 | `IMPORT_SGY`: в MVP — через staging-каталог (`MVP_decision.md`), в V1 и для `SEG-D` — прямой потоковый инжестор в Icechunk без 2× диска. `EXPORT_SGY` сразу стримит из Icechunk через `mdio.segy.blocked_io.to_segy` | S3 |
| 4 | `mdio.optimize_access_patterns` не используется напрямую; оптимизированные `fast_<dim>` строятся ленивым `rechunk` и пишутся `to_icechunk` с Blosc/Zstd (ZFP только явно) | S4 |
| 5 | Смена устройства (`CPU ↔ GPU`) — обязательная граница сегмента (исключает эмпирически доказанный deadlock `dask 2026.8.0` при `optimize_blockwise`) | S5 |
| 6 | MLflow Workspaces: обязательный `MLFLOW_ENABLE_WORKSPACES=true`, slug `<project>-<branch>` по regex `^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`, локально in-process SQLite без daemon `mlflow server` | S6, K1 |
| 7 | Задел на 10 писателей V2: ветка ИИ `ai-<user_id>`, идемпотентность/CAS/блокировки в транзакциях БД (не в RAM), персональный `Layout(branch_id, graph_id, user_id)` | R1 |
| 8 | 4 базовых дока (`Data`, `Graph`, `Manager`, `Chat`); `Monitoring` и `VIEWER` — отдельные окна. Внутри `Graph` — динамические вкладки графов (`graph_id`) + переключатель ветки (`branch_id`) | R2 |
| 9 | Карточка пользователя V1 без пароля и пофайлового шифрования; секреты только в OS `keyring`; логин/пароль/OIDC — V2 | R3 |
| 10 | VIEWER общается с CORE по локальному NATS (<0,5 мс, без массивов); один процесс `seisflow-viewer` держит все окна с выгрузкой GPU/кэша неактивных | R4 |
| 11 | Ноды на едином `xp`-ядре (DRY) с явным GPU-override только где нужно; явный `DEVICE_FALLBACK` в `NodeResult`/`node_hash`, запрет молчаливого fallback | R5 |
| 12 | 3 уровня контрактов (внутрипроцессный `dataclass`+`mypy` / межпроцессный `pydantic` / `[cloud]` extra); без `system.json` на диске; Qt сам выбирает нативный плагин (fallback на `xcb` только на Linux) | R6 |
| 13 | В MVP: адаптивные чанки 64–128 МБ (GPU) / 128–256 МБ (CPU) + small-data fast path (`< 2 чанков` → локальный планировщик Dask), `MLflow` in-process включён, `SORT` с честной пересортировкой, `SectionRenderer` (PyQtGraph → VTK) | M1–M6 |
| 14 | Единый Python CLI `seisflow --install/--update` вместо `.sh`/`.ps1`; удаление `PySide6-WebEngine`; раскладка extras; `ARCHITECT.md` + 4 новых skill + `GRAPTH → GRAPH` | K2–K6 |
| 15 | FDD `ROADMAP.md` (`Initiative → Epic → Feature → Issue`, 4 Initiatives) с жёсткой машинной `ПРИЁМКОЙ` агента `accept` (без приёмки человеком) | F1–F4 |

---

## Матрица стыков технологий (проверено в `.venv`)

| Стык | Проверенный факт (`.venv`) | Что ломается при наивном подходе | Архитектурное решение SeisFlow |
|---|---|---|---|
| **MDIO 1.2.3 → Icechunk 2.3.1 (`IMPORT`)** | `segy_to_mdio` и `blocked_io.to_zarr` принимают только `UPath` и открывают `zarr.open_group(path)` через `mp.spawn`; не принимают `IcechunkStore` | Прямой вызов падает; staging на диске требует +2 ТБ свободного места для 2 ТБ 3D | **MVP:** staging-каталог + `to_icechunk` (`MVP_decision.md`). **V1:** потоковый Icechunk-инжестор на базе `mdio.ingestion` (`SchemaResolver`, `Grid`, `build_mdio_dataset`) + `icechunk.dask.store_dask` |
| **Icechunk 2.3.1 → MDIO 1.2.3 (`EXPORT`)** | `mdio_to_segy` требует `UPath`, **но** `mdio.segy.blocked_io.to_segy(samples, headers, live_mask, segy_factory, file_root)` принимает Dask-массивы напрямую | Вызов `mdio_to_segy` требует staging-копии на диске | Сразу (уже в MVP) стримим из `readonly_session(snapshot_id).store` → `xr.open_zarr` → `blocked_io.to_segy` без временной копии MDIO |
| **MDIO `raw_headers` (`V240`) + Zarr 3.4.1 + Icechunk 2.3.1** | `to_icechunk` успешно пишет и читает `RawBytes(240)` и structured headers; Zarr выдаёт `UnstableSpecificationWarning` | Тихое обновление `zarr` может сломать чтение старых снапшотов | Контрактный round-trip тест в CI как обязательный блокер обновления `zarr`/`icechunk`/`mdio` |
| **MDIO `optimize_access_patterns` + Icechunk** | Читает `dataset.encoding["source"]`, мутирует plain Zarr in-place (`mode="a"`), ставит lossy ZFP по умолчанию | Падает на `IcechunkStore` и тихо портит точность (нарушение A10) | Не вызываем напрямую; строим `fast_<dim>` ленивым `rechunk` и пишем `to_icechunk` с Blosc/Zstd (ZFP по явному флагу) |
| **Icechunk 2.3.1 Branching vs `MergeBranch`** | Нет кросс-веточного `merge` и нет кросс-веточного `rebase`; `Session.rebase` работает только в пределах одной ветки; `reset_branch` перезаписывает tip | Реализация B5+B11 через `rebase` невозможна; `reset_branch` сотрёт коммиты `main` | См. **S1** (изоляция по group path на `main` — zero-copy, либо ссылочный merge под `keep/`-тегами) |
| **Dask 2026.8.0 `annotate(resources)` + `optimize`** | Default `optimize_graph=True` сбрасывает `GPU`-аннотацию (задача идёт на CPU); `optimization.fuse.active=False` **зависает (deadlock)** из-за `optimize_blockwise` | Рецепт в текущих `GRAPTH`/`MANAGER` приводит к вечному зависанию на CPU→GPU графе | Смена устройства (`CPU ↔ GPU`) = граница сегмента (однородные сегменты с полной оптимизацией Dask) |
| **MLflow 3.18.0 Workspaces + SQLite** | Работают на SQLite, но **только** с `MLFLOW_ENABLE_WORKSPACES=true`; regex имени `^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`; `set_workspace` — глобальный ContextVar | `ai_assist` падает; без env-переменной изоляции нет; `main` двух проектов сталкиваются | Воркспейс = `<project_slug>-<branch_slug>`, обязательный `MLFLOW_ENABLE_WORKSPACES=true`, локально `MlflowClient(sqlite:///...)` in-process без daemon |

---

## S. Стыки технологий: решения

**S1. Решение:** рекомендую **вариант (а) — одна ветка Icechunk `main` + изоляция данных по пространству имён групп `/<branch_id>/<dataset_id>/<job_id>/<output_id>`** (и отдельная ветка `preview/<session>` только для временного `PREVIEW` с коротким retention).
- **Почему:** в Icechunk 2.3.1 физически нет кросс-веточного `merge`/`rebase`. Пространство имён `/<branch_id>/...` гарантирует то же самое, что вы хотели в B4 (*ветка `ai-<user>` физически не может перезаписать наборы `main`*), при этом: (1) `MergeBranch` в Project DB выполняет **zero-copy** переключение ссылок на уже существующие immutable `snapshot_id` за миллисекунды, (2) не бывает «расходящихся веток Icechunk», которые невозможно слить без перекопирования терабайт, (3) при 5 пользователях в V2 не плодятся десятки висячих веток Icechunk.
- *Альтернатива (если принципиально иметь ветки внутри Icechunk, вариант б):* разрешить ветки Icechunk, но честно зафиксировать правило слияния — fast-forward через `reset_branch` если `main` не двигалась, а при расхождении — **ссылочный merge** (Project DB `main` ссылается на immutable `snapshot_id` ветки-источника + вешает тег `keep/<branch>/<dataset>`), без перекопирования байт и без мифического `rebase`.
- **Куда:** `ARCHITECT.md`, `STORAGE`, `GRAPH`, `CORE`.

**S2. Решение:** один атомарный `commit()` Icechunk на **исполняемый сегмент** (внутри одного репозитория и целевой ветки). Все `OUT`/`TRANSFER` и LOD этого сегмента записываются кооперативно в свои группы до единого `session.commit(metadata={branch_id, graph_id, job_id, attempt, segment_id, group_ids, node_ids, output_ports, correlation_id})`. Если в графе все ноды на одном кластере и без промежуточной материализации — это и есть один commit на всё задание.
- **Почему:** Icechunk не позволяет держать открытую writable-сессию между заданиями или делить сессию между Local и Cloud репозиториями; VIEWER читает только закоммиченный `snapshot_id`.
- **Куда:** `ARCHITECT.md`, `STORAGE`, `MANAGER`.

**S3. Решение:** принимаем двухшаговую стратегию:
- `EXPORT_SGY`: **сразу в MVP** потоковый экспорт напрямую из Icechunk (`readonly_session(snapshot_id)` → `xr.open_zarr` → `mdio.segy.blocked_io.to_segy`), **ноль** временных копий MDIO на диске.
- `IMPORT_SGY`: в **MVP** — через временный staging-каталог (`segy_to_mdio` → `xr.open_zarr` → `to_icechunk` → удаление staging, записано в `MVP_decision.md`); в **V1** (и сразу как база для вашего `SEG-D` расширения) — прямой потоковый инжестор в Icechunk, переиспользующий `mdio.ingestion` (`SchemaResolver`, `Grid`, `build_mdio_dataset`) + `segy` reader + `icechunk.dask.store_dask`.
- **Почему:** экономит недели в MVP на малых/средних наборах, но полностью снимает риск переполнения SSD 512 ГБ на 1–2 ТБ наборах в V1.
- **Куда:** `STORAGE`, `WORK`, `MVP`, `ROADMAP.md`.

**S4. Решение:** не вызываем `mdio.optimize_access_patterns` напрямую. Реализуем в `STORAGE`/`MANAGER` ленивую сборку переменных `fast_<dim>` (`ds[var].chunk(...)` с encoding `Blosc`/`Zstd` по умолчанию; `ZFP` только если пользователь явно включил lossy-опцию) и пишем их через `to_icechunk` в ту же сессию до `commit()`.
- **Почему:** сохраняет совместимость с Icechunk, соблюдает lossless A10 и не плодит отдельный Dask-клиент внутри `mdio`.
- **Куда:** `STORAGE`, `PERFORMANCE`.

**S5. Решение:** принимаем **вариант (а) — смена устройства (`CPU ↔ GPU`) является обязательной границей сегмента**, с уточнением для локального контура:
- Если между CPU-нодой и GPU-нодой стоит `OUT`/`materialize` или другой кластер — материализация в Icechunk (стандартная граница сегмента).
- Если CPU-нода и GPU-нода идут подряд на **одном** кластере и промежуточный результат не материализуется — MANAGER компилирует их как два последовательных субсегмента внутри одного `Client` (или вызывает `compute(..., optimize_graph=False)` на точке стыка через явный барьер, не давая `optimize_blockwise` склеить CPU и GPU слои).
- Удалить из `GRAPH` и `MANAGER` ошибочную рекомендацию про `optimization.fuse.active=False` — она доказанно приводит к deadlock на `dask 2026.8.0`!
- **Почему:** сохраняет 100 % оптимизаций Dask внутри однородных цепочек и гарантирует отсутствие зависаний и ложного запуска GPU-нод на CPU.
- **Куда:** `ARCHITECT.md`, `MANAGER`, `GRAPH`, `WORK` + обязательный регрессионный тест в CI.

**S6. Решение:** утверждаем жёсткий контракт MLflow Workspaces:
- Всегда задаётся `MLFLOW_ENABLE_WORKSPACES=true` в конфиге окружения проектора и при запуске `mlflow ui`.
- Функция нормализации имени workspace: `f"{project_slug}-{branch_slug}"` (строчные `[a-z0-9-]`, дефис вместо `_` и `/`, уникальность гарантирована коротким суффиксом от UUID проекта/ветки, например `p-a1b2c3-ai-matvey`).
- Все переключения `mlflow.set_workspace(...)` внутри асинхронного проектора выполняются последовательно в одном выделенном потоке/executor с проверкой активного workspace перед вызовом API.
- Контрактный тест в CI проверяет, что эксперименты из `proj1-main`, `proj1-ai-matvey` и `proj2-main` строго изолированы в одной SQLite/PostgreSQL БД.
- **Куда:** `TRACKING`, `CONTRACTS`, `ARCHITECT.md`.

**S7. Решение:** в `tests/contract/test_storage_compat.py` закрепляется обязательный бинарный round-trip тест (`amplitude float32` + `trace_mask bool` + `raw_headers V240` + structured `headers`) поверх Icechunk + Zarr v3. В `CI` обновление `zarr`/`icechunk`/`mdio` запрещено без прохождения этого теста и без проверки чтения эталонного снапшота предыдущей версии.
- **Куда:** `STORAGE`, `CI`, `TESTING`.

---

## R. Противоречия после раунда 1: решения

**R1. Решение:** закрепляем в `ARCHITECT.md` все 5 гарантий масштабируемости на 10 одновременных писателей (5 людей + 5 ИИ в V2):
1. **Ветка ИИ per-user:** `branch_id = "ai-<user_id>"` (`kind = "ai_assist"`, `owner = user_id`), а не одна глобальная `ai_assist`. В V1 у одного пользователя она одна; в V2 у 5 людей — 5 независимых веток без конфликтов.
2. **DB-first конкуренция вместо in-memory state:** `/core/state` с первого дня реализует `inbox` (unique `command_id`), `CAS` (`UPDATE ... WHERE branch_id=? AND head_revision=?`), `outbox` и `snapshot_leases` исключительно в транзакциях SQLAlchemy. В V1 один `KernelActor` над SQLite гарантирует последовательность; в V2 тот же код на PostgreSQL (`FOR UPDATE` + `SKIP LOCKED` в outbox) обслуживает 10 писателей через центральный `seisflow-core` (UI подключаются по NATS+TLS) без переписывания ядра.
3. **Персональная раскладка:** `Layout` хранится по ключу `(project_id, branch_id, graph_id, user_id)` с опциональным `user_id = "__default__"`. Движение нод одним пользователем никогда не дёргает экран коллеги и не сдвигает `expected_revision`.
4. **Непересекающиеся пути Icechunk:** каждый выход пишет в `/<branch_id>/<dataset_id>/<job_id>/<output_id>` (в V2 при конкурирующих заданиях 5 людей чанки физически не пересекаются; проверка conditional writes на S3/СХД — обязательный gate этапа облака/Corp).
5. **Чистая иерархия (исправление опечатки B2):**
   `Project (project_id) → Branch (branch_id) → Graph (graph_id) → Group/SubGraph (node_path) → Leaf Node (node_id)`.
   Ветка внутри ветки не вкладывается; внутри ветки может быть N графов, которые обмениваются данными только через `DatasetRef` выходов `OUT` внутри той же ветки.
- **Куда:** `ARCHITECT.md`, `CORE`, `CONTRACTS`, `GRAPH`, `STORAGE`.

**R2. Решение:** утверждаем 4 базовых дока и чёткое именование без противоречий:
- `Data` (`dock.data`): без динамических вкладок, ровно 5 фиксированных вкладок-каталогов `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER`.
- `Graph` (`dock.graph`, центральная область `CDockManager.setCentralWidget`): компактный переключатель активной ветки `branch_id` в тулбаре области + динамические вкладки графов `graph_id` внутри этой ветки; кнопка «Открыть ветку в отдельном доке» создаёт док второй ветки со своими вкладками графов. (Слово `Flow` как название дока и вкладки убираем полностью — один термин `Graph` и `Branch` везде, DRY!)
- `Manager` (`dock.manager`): задания, очередь, профили запуска.
- `Chat` (`dock.ai`): в V1 видимый док с нередактируемым уведомлением «ИИ-помощник появится в V2».
- `Monitoring` и `VIEWER` — отдельные независимые окна (вызов с Activity Bar), не доки главного окна.
- **Куда:** `ARCHITECT.md`, `AGENTS.md`, `UI`, `MONITORING`, `VIEWER`, `layout-map.md`.

**R3. Решение:** принимаем **вариант (а) — чистый KISS без ложной безопасности**:
- В V1 карточка первого запуска создаёт локальный профиль (`display_name`, выбор `data_root`) — лёгкая и понятная, **без пароля** и **без пофайлового AESGCM** для `/users/<user>`.
- Все секреты (ключи Selectel S3, токены облачных кластеров, в V2 — токены LLM/Telegram) хранятся **исключительно в системном `keyring` ОС**; в файлах `/users/<user>` лежат только имена ссылок (`keyring_ref`), никогда не значения.
- В V2 (многопользовательский/корпоративный режим) добавляются аутентификация (OIDC / логин-пароль против корпоративного сервера) и ролевая авторизация в kernel.
- **Почему:** шифрование конфигов ключом из `keyring` без ввода пароля на старте не защищает ни от одного сценария из вашей модели угроз (C1), но ломает отладку, бэкапы и сторонние инструменты.
- **Куда:** `ARCHITECT.md`, `SECURITY`, `UI`.

**R4. Решение:**
1. `seisflow-viewer` общается с `seisflow-core` **по тому же локальному NATS (`127.0.0.1`)** с отдельным nkey и узкими правами (`core.cmd.interact.*`, `core.cmd.table.*`, `core.mandate.*`, подписка `evt.<project>.dataset.>`). Никакого второго IPC-транспорта! Задержка loopback NATS <0,5 мс, сейсмические массивы по NATS никогда не передаются (прямое чтение из Icechunk/диска).
2. **Один процесс `seisflow-viewer`** управляет неограниченным числом окон/вкладок просмотра: активное окно держит GPU-текстуры и RAM-кэш тайлов; при сворачивании или потере фокуса сверх лимита неактивные окна освобождают GPU/кэш, оставляя в памяти только `(snapshot_id, camera_state, selection)` (~1 КБ), и мгновенно подгружают видимые тайлы при активации. Падение `seisflow-viewer` не затрагивает UI/CORE/MANAGER.
- **Куда:** `ARCHITECT.md`, `VIEWER`, `SECURITY`, `CORE`.

**R5. Решение:** единый DRY-паттерн реализации нод без тотального дублирования:
- Удаляем `core/check_engine.py` и старый прототип `work/engine.py` (выполняем M9).
- В `/work/runtime.py` (`TaskContext`) вводим тонкий адаптер массива `ArrayBackend` (`cpu` → `numpy`/`scipy`, `cuda`/`mps` → `torch`), создаваемый **на воркере**.
- Нода регистрирует `build()` с **одним** алгоритмом поверх `xp` (`ArrayBackend`) там, где код совпадает (~80 % нод: `MATH`, `FFT`, `BPFILTER`, `AGC`, `NMO`), и опциональный `gpu_build` / `gpu_block` **только там**, где на GPU нужен принципиально иной алгоритм (например, кастомный CUDA/Numba-кернел).
- Политика fallback: если запрошен `GPU`, но устройство недоступно или нода не поддерживает MPS:
  - при `strict_device=True` → отказ `DEVICE_UNAVAILABLE`;
  - при `strict_device=False` (по умолчанию) → явный fallback на CPU с логом `WARNING (DEVICE_FALLBACK)`, записью `executed_device="cpu"` в `NodeResult` и вычислением `node_hash` по **фактическому** устройству (если `device_sensitive=True`). Бэкенд никогда не маркирует CPU-выполнение как `gpu`.
- **Куда:** `ARCHITECT.md`, `WORK`, `CONTRACTS`.

**R6. Решение:** закрепляем 3-уровневую политику контрактов и отказ от `system.json`:
1. **Уровень 1 (внутри одного OS-процесса):** `@dataclass(frozen=True, slots=True)` + строгий `mypy` (`SystemFacts`, `BuildContext`, `TaskContext`, `CompilePlan`, состояния ViewModel).
2. **Уровень 2 (граница OS-процесса, NATS, диск/настройки, Project DB, MCP/AI):** единый `pydantic.BaseModel` с `ConfigDict(frozen=True, extra="forbid")` + `schema_version` (`model_construct` только внутри доверенного процесса после уже прошедшей валидации, запрещено на входе NATS/файла/AI).
3. **Уровень 3 (только Cloud/Corp):** `pydantic`-модели в `core/contracts/cloud/` (extra `[cloud]`/`[corp]`).
4. **`config/sys/system.json` удаляется** из репозитория и из рантайма: `system.platform.detect_system_facts() -> SystemFacts` вычисляется в памяти каждого процесса при старте (<5 мс, экраны дочитываются в UI после `QApplication`).
5. **Qt platform fallback:** `QT_QPA_PLATFORM` по умолчанию **не задаётся** (Qt сам выбирает `windows` / `cocoa` / `wayland` / `xcb`). Профиль `linux-wayland` при ошибке инициализации откатывается на `xcb` (только на Linux!). Обязательный тест в CI проверяет отсутствие `xcb`/`wayland` в env на Windows и macOS.
- **Куда:** `ARCHITECT.md`, `CONTRACTS`, `UI`, `system/`.

**R7. Решение:** принимаем все 5 уточнений пакетом:
1. В UI/настройках пользователь задаёт `% от максимума` (`cpu_percent`, `ram_percent`, `vram_percent`, `disk_cache_percent`); `MANAGER` перед стартом задания переводит их в абсолютные значения (`n_workers`, `memory_limit_bytes`) и фиксирует в `ExecutionSpec`/метаданных для воспроизводимости.
2. Таблица `SEIS` в `Data` показывает строго 4 колонки (`id`, `name`, `created_at`, `storage_uri`); детали lineage (`job_id`, `node_id`, `snapshot_id`, `branch_id`, `shape`, `chunks`) показываются по клику в компактной панели инспектора.
3. Права на `core.cmd.approval` выдаются роли `human-approval-channel` (локальный UI в V1/V2 + отдельный доверенный Telegram-шлюз в V2 со своим nkey; nkey AI-агента **никогда** не входит в эту роль).
4. Официальная матрица поддержки V1 = тестируемые платформы (Linux x86_64 CPU+NVIDIA, Windows x86_64 CPU+NVIDIA, macOS arm64 CPU+MPS); AMD ROCm, ARM Linux/Win, macOS Intel, TPU — *best-effort* до появления раннеров и оборудования.
5. Имя файла настроек кэша — `/settings/storage/cache.json`.
- **Куда:** `ARCHITECT.md`, `UI`, `MANAGER`, `SECURITY`, `CI`, `STORAGE`.

---

## M. Реализация MVP: решения

**M1. Решение:** **включаем минимальный `MLflow projector` (in-process SQLite + `MLFLOW_ENABLE_WORKSPACES=true`, без `mlflow server`) уже в MVP**, как последнюю тонкую фичу перед бенчмарками.
- **Почему:** цель MVP — доказать жизнеспособность архитектуры и стыка всех 4 фреймворков (`mdio + icechunk + dask + mlflow`). Проектор поверх `MlflowClient(sqlite:///...)` — это ~150 строк кода, 0 лишних процессов, но сразу проверяет в бою workspaces, теги, nested runs, деградацию при отключении MLflow и потребление памяти. Если отложить MLflow до V1, один из 4 главных стыков останется непроверенным до середины V1.
- **Куда:** `ROADMAP.md` (Initiative 1), `MVP/SKILL.md`.

**M2. Решение:** отказываемся от жёсткого 1 ГБ чанка в пользу **адаптивной формулы по % памяти воркера**:
- `target_chunk_bytes = clamp(worker_mem_limit * chunk_mem_fraction, min_bytes, max_bytes)`, выровнено по целым трассам/сейсмограммам (ось времени не режется для 1D-фильтров и 1D-FFT!).
- Дефолты для референсного ноутбука (16 ГБ RAM, RTX 3050 4 ГБ VRAM):
  - **CPU:** `128–256 МБ` на чанк (при 4 воркерах остаётся запас на 3–4× расширение памяти в `FFT`/complex64 без spill/OOM);
  - **GPU (4 ГБ VRAM):** `64–128 МБ` на чанк (128 МБ вход + 256 МБ complex64 + 128 МБ выход + буфер cuFFT ≈ 0,8–1,2 ГБ из 4 ГБ VRAM — безопасно без `CUDA OOM`!).
- **Small-data fast path (ваша идея сохранена!):** если после расчёта чанков массив состоит из `< 2 чанков` (настраиваемый порог `min_distributed_chunks = 2`), MANAGER выполняет тот же ленивый Dask-граф на локальном `threads`-планировщике без накладных расходов `LocalCluster`. Код нод один и тот же (DRY).
- **Бенчмарк в MVP:** на CPU прогоняем сетку `64 / 128 / 256 / 512 МБ` (и 1 ГБ при достаточной RAM) и фиксируем реальную точку оптимума в `develop/benchmarks/mvp_baseline.md`.
- **Куда:** `MANAGER`, `PERFORMANCE`, `SEISMIC`, `MVP`.

**M3. Решение:** принимаем **вариант (а) — честная сортировка `SORT` по ключам заголовков с пересборкой MDIO-сетки** (например, `shot_point/channel` или `cdp/offset`), но в MVP ограничиваем размер тестового прогона синтетическим (~190 МБ и ~2,5 ГБ) и реальным `F1000R1.SGY`:
- На входе `SORT` читает индексные заголовки трасс (лёгкий вектор без амплитуд), строит новую `Grid` и карту перестановки, затем ленивым блочным перекладыванием (Dask `map_blocks`/chunked gather) собирает отсортированный набор и коммитит в Icechunk.
- **Почему:** именно `SORT` проверяет самое слабое место связки `MDIO + Dask + Icechunk` (нелокальный доступ и смену размерностей сетки). Если схалтурить на `SORT` в MVP, проблема выстрелит в конце V1.
- **Куда:** `WORK`, `SEISMIC`, `ROADMAP.md` (Initiative 1).

**M4. Решение:** фиксируем 2 эталонных профиля MVP:
1. **Синтетический генератор (`tests/fixtures/synth_segy.py`, детерминирован по `seed=42`):**
   - `synth_small` (~190 МБ): 2D морские ОПВ, 200 ОПВ × 120 каналов × 2000 отсчётов (`dt = 2 мс`, float32), сумма гармоник `10 Гц + 35 Гц + 85 Гц` + импульс Рикера + 5 % мёртвых трасс (`live_mask=False`). Позволяет аналитически с точностью `rtol=1e-4` проверить `BPFILTER(20–60 Гц)` (должна остаться ровно 35 Гц!), `FFT`, `MATH` и пропуск мёртвых трасс.
   - `synth_stress` (~2,4 ГБ, флаг `--stress`): 2500 ОПВ × 120 каналов × 2000 отсчётов — честная проверка out-of-core Dask `LocalCluster` и сравнения CPU vs GPU.
   - В git хранится только скрипт генератора (~100 строк), сами `.sgy` создаются в `/tmp` или `data_root/fixtures`.
2. **Настоящий профиль:** ваш локальный `F1000R1.SGY` (путь через переменную `SEISFLOW_REAL_SEGY`, по умолчанию `users/admin/data/seis/raw_data/F1000R1.SGY`, остаётся в `.gitignore`). Тесты реального профиля помечены маркером `@pytest.mark.real_data` (пропускаются в GitHub Actions, обязательны на локальной приёмке).
- **Куда:** `MVP/SKILL.md`, `SEISMIC/SKILL.md`, `CI/SKILL.md`.

**M5. Решение:** утверждаем:
- `viewer/session/` (мандат, `readonly_session(snapshot_id)`, чтение срезов, кэш) полностью изолирован от `viewer/render/` (`SectionRenderer` Protocol: в MVP — `PyQtGraphRenderer` в grey-палитре; в V1 — добавляется `VtkRenderer`, а `PyQtGraph` остаётся для спектров и графиков).
- Контракты MVP сразу содержат `branch_id` и `groups`, но в UI MVP активна одна ветка `main` и плоский граф (записано в `MVP_decision.md` со ссылкой на Issue V1).
- В MVP **отключается только `pylint`**; `ruff format/check`, `mypy`, `pytest` и `@review` обязательны на каждом Issue.
- **Куда:** `MVP/SKILL.md`, `VIEWER/SKILL.md`.

**M6. Решение:** все 6 метрик утверждаются как обязательный артефакт приёмки **Initiative 1 (MVP)** (`develop/benchmarks/mvp_baseline.md`). Дополнительно добавляется 7-я метрика: **время холодного старта всего локального стека (`nats + core + manager + ui`)** — целевой ориентир `< 5 с`.

---

## K. Аудит KISS и DRY: решения

### Сводная таблица аудита KISS / DRY

| Область | Нарушение KISS или DRY | Решение | Эффект |
|---|---|---|---|
| **Локальный MLflow** | Постоянный HTTP-демон `mlflow server` локально при одном пользователе (KISS) | In-process `MlflowClient(sqlite:///...)`; `mlflow ui` только по команде из терминала | −300 МБ RAM, −1 процесс в супервизоре, 0 изменений API для V2 |
| **Установщики** | Дублирование логики в `install.py`, `.sh`, `.ps1`, `README` (DRY) + синтаксический мусор `[cite: 1]` | Один чистый Python CLI `seisflow --install/--update` + `install_app/binaries.json` (SHA-256) | 1 кодовая база на 3 ОС, ноль расхождений |
| **Зависимости** | `PySide6-WebEngine` (250 МБ) не используется; все роли в одном списке (KISS) | Удалить `WebEngine`; default = локальный стек; extras `[vtk]`, `[cloud]`, `[monitoring]`, `[corp]`, `[ai]`; группа `worker` без Qt | Чистый образ воркера (~10× легче), быстрая установка |
| **CPU/GPU ноды** | Две копии кода каждой ноды (DRY) | Единое `xp`-ядро + опциональный `gpu_impl` только при ином алгоритме | Нет расхождения математики, вдвое меньше тестов |
| **Контракты в skills** | Определения полей скопированы в 5 skills (DRY) | Единый `ARCHITECT.md` + единственный источник полей `CONTRACTS/SKILL.md` | −35 % объёма skills, исключены рассинхроны |
| **Undo / граф в UI** | Два `QUndoStack` (внутренний NodeGraphQt + доменный) и 2 формата графа (DRY) | Внутренний undo NodeGraphQt отключается; все правки идут через один контроллер `GraphPatch` | Один источник истины |
| **Системные факты** | `system.json` на диске с неатомарной записью и гонкой чтения (KISS) | Вычисляемый в памяти `SystemFacts` (`frozen dataclass`) без файла на диске | Устраняет баг старта на Windows/macOS и гонки |
| **Настройки** | 3 разных JSON-ридера и 4 пути (DRY) | Один `system.settings` (pydantic + глубокое слияние + `data_root`) | Единый приоритет настроек |
| **VIEWER IPC** | Второй протокол «без NATS» для отдельного процесса (KISS + DRY) | Тот же локальный NATS для команд <1 КБ (<0,5 мс); массивы мимо NATS | 1 транспорт, 1 модель авторизации |
| **`dask-gateway` V1** | Traefik + SNI + SQLite + Podman для одной облачной VM (риск KISS) | Абстракция `ClusterProvider` (см. K4) | Не блокирует V1, легко расширяется в V2 |

**K1–K3. Решение:** утверждаем полностью (in-process SQLite MLflow локально; единый Python CLI `seisflow --install/--update` вместо `.sh`/`.ps1`; удаление `PySide6-WebEngine` + раскладка extras в `pyproject.toml`).

**K4. Решение:** в `manager/clusters/` делаем абстракцию `ClusterProvider`:
- `LocalClusterProvider` (MVP/V1, `LocalCluster(processes=True, memory_limit=...)`);
- `DaskGatewayProvider` (V1/V2 — если в spike этапа облака `dask-gateway` совместим с Python 3.14 + `dask 2026.8`, ставим его сразу в V1 в едином Podman-образе с Traefik+SQLite, как вы описали в H10; если `dask-gateway` не поддерживает Python 3.14 — в V1 резервный `TlsDaskProvider` на 1 VM через `distributed.security`, без смены доменного кода и контрактов!).
- **Почему:** сохраняет вашу целевую архитектуру `dask-gateway` для V1→V2, но даёт безопасный fallback, если upstream `dask-gateway` отстанет от Python 3.14.

**K5. Решение:** утверждаем `ARCHITECT.md` в корне + сокращение дублей в skills + переименование `GRAPTH → GRAPH` + 4 новых skill-файла (`SEISMIC`, `MVP`, `INSTALL`, `TESTING`). Итоговая карта: **23 чётких, непересекающихся skill-файла**, каждый со строгой зоной ответственности и ссылкой на `ARCHITECT.md` и `CONTRACTS`.

**K6. Решение:** добавляем `mypy` в `[dependency-groups].dev` и в `ci.yml`, включаем `ruff` правила `TID251` (banned-api по каталогам), `C901` (цикломатическая сложность ≤ 10 — объективный детектор нарушения KISS/SRP), `PLR0915` (короткие функции). В `review-critical`/`review-basic` добавляем явный чек-лист SOLID/KISS/DRY.

---

## F. Проект FDD `ROADMAP.md` и обновление команды агентов

### F1. Проект дерева `ROADMAP.md` (`Initiative → Epic → Feature → Issue`)

> В `ROADMAP.md` глубже уровня `Issue` не опускаемся — каждый `Issue` затем декомпозирует `plan`-агент в конкретные шаги реализации и `@github` оформляет в GitHub Issue.
> - Клиент в Initiative 0–2 (MVP и V1.0): **ведущий обработчик / владелец продукта**.
> - Клиент в Initiative 3 (V2.0): **команда из 5 обработчиков и их ИИ-ассистентов (10 источников сигнала)**.

#### Initiative 0: Подготовка к разработке (Pre-Flight)
- **Epic 0.1: Чистый фундамент и воспроизводимое окружение**
  - **Feature 0.1.1: Репозиторий, зависимости и границы модулей**
    - `Issue 0.1.1.1`: Реструктуризация `pyproject.toml` (удаление `PySide6-WebEngine`, раскладка extras, CUDA-индекс для Linux/Win, группа `worker`, `mypy`, секции `pytest`/`ruff`).
    - `Issue 0.1.1.2`: Границы импортов (`ruff` `TID251` + `C901`, удаление `core/check_engine.py`, `work/engine.py`, `__init__.py` из runtime-каталогов, сломанных UI-тестов; `LICENSE` GPLv3 + `ui/NodeGraphQt/LICENSE` + `THIRD_PARTY_NOTICES.md`).
  - **Feature 0.1.2: Системный слой, настройки, логи и i18n**
    - `Issue 0.1.2.1`: `data_root` / `project_root` (`platformdirs`), `SystemFacts` (`dataclass(frozen=True, slots=True)`, удаление `config/sys/system.json` из git) и безопасный Qt platform bootstrap.
    - `Issue 0.1.2.2`: Единый загрузчик настроек (`system.settings`: pydantic + глубокое слияние + `% от максимума`), удаление дубликатов ридеров.
    - `Issue 0.1.2.3`: Неблокирующее JSON-логирование (`QueueHandler`, `ContextVar("correlation_id")`, `SecretMaskingFilter`) и рабочий конвейер i18n (`lang/translator.py`, `update_translations.py`, `seisflow_ru`/`seisflow_en`).
  - **Feature 0.1.3: Честный CI и кроссплатформенный установщик бинарников**
    - `Issue 0.1.3.1`: Замена `.sh`/`.ps1` на Python CLI `seisflow --install` (`install_app/binaries.json` с SHA-256 для `nats-server`).
    - `Issue 0.1.3.2`: Рабочие workflows `ci.yml` (push `dev` → Linux: `ruff`, `mypy`, `pytest --strict-markers`; PR `main`/nightly → 3 ОС) и `install.yml` на `github.sha`.

#### Initiative 1: MVP — Доказательство архитектуры и первые метрики
- **Epic 1.1: Минимальные контракты и доменное ядро (CORE + NATS)**
  - **Feature 1.1.1: Версионированные контракты v0.1 и канонические hashes**
    - `Issue 1.1.1.1`: Pydantic-модели `Envelope`, `ErrorPayload`, `Branch`, `WorkGraph`, `GroupSpec`, `GraphPatch`, `Layout`, `ExecutionSpec` (ссылочная передача), `DatasetRef`, `NodeResult`, `NodeTypeDescriptor`, `ViewerMandate` + экспортёр JSON Schema (`core.contracts.export`).
    - `Issue 1.1.1.2`: RFC 8785 `canonical_json`, `node_hash` (`implementation_digest` ноды + `device_sensitive`) и `graph_hash` + golden vectors.
  - **Feature 1.1.2: Project DB, актор мутаций и JetStream**
    - `Issue 1.1.2.1`: SQLAlchemy + Alembic схема Project DB (`projects`, `branches`, `graph_revisions`, `layouts`, `jobs`, `execution_specs`, `inbox`, `outbox`, `outbox_dead`, `snapshot_leases`) с DB-level CAS и транзакционным outbox.
    - `Issue 1.1.2.2`: `KernelActor` (bounded queue, `BACKPRESSURE`, чистый валидатор DAG, машина состояний заданий, `RunGraph` с закреплением `snapshot_id`).
    - `Issue 1.1.2.3`: NATS JetStream (`EVENTS`, `WORK`, `STATUS`, `DLQ`), outbox publisher с защитой от блокировки головы (`outbox_dead`), `nats.micro` read/write API и супервизор локальных процессов.
- **Epic 1.2: Слой данных, вычислительный конвейер и 6+2 нод (STORAGE + WORK + MANAGER)**
  - **Feature 1.2.1: Адаптер MDIO ↔ Icechunk и тестовые профили**
    - `Issue 1.2.1.1`: Адаптер Icechunk/MDIO (создание репозитория, `readonly_session(snapshot_id)`, кооперативный `to_icechunk`, проверка бинарного round-trip `V240`/structured headers, мандат Local).
    - `Issue 1.2.1.2`: Детерминированный генератор синтетического профиля `synth_segy.py` (`synth_small` ~190 МБ + `--stress` ~2,4 ГБ) и адаптер подключения реального профиля (`F1000R1.SGY`).
  - **Feature 1.2.2: Реестр нод, среда воркеров и базовые ноды MVP**
    - `Issue 1.2.2.1`: Python-реестр нод (`NodeRegistration`, `BuildContext`, `TaskContext`, `ArrayBackend` CPU/GPU с явным `DEVICE_FALLBACK`, статическая проверка чистоты нод).
    - `Issue 1.2.2.2`: Ноды I/O и структурирования: `IMPORT` (`SEGY_TO_MDIO` со staging в `MVP_decision.md`), `IN`, `OUT`, `TRANSFER` (Local), `SORT`, `EXPORT` (`MDIO_TO_SEGY` напрямую из Icechunk без staging).
    - `Issue 1.2.2.3`: Вычислительные ноды MVP (CPU + GPU): `MATH` (`+`, `-`, `* scalar`), `FFT` (1D и 2D), `BPFILTER` (аналитические эталоны + пропуск `live_mask`).
  - **Feature 1.2.3: Компилятор MANAGER и Dask `LocalCluster`**
    - `Issue 1.2.3.1`: Компилятор `ExecutionSpec` (раскрытие групп, ancestor culling, `node_hash`-кэш, адаптивный чанкинг по `%` RAM/VRAM, small-data fast path `< 2 чанков`, разделение `CPU ↔ GPU` сегментов без deadlock).
    - `Issue 1.2.3.2`: Execution journal `manager.sqlite`, `LocalCluster(processes=True, memory_limit=...)`, кооперативный commit Icechunk на сегмент, публикация `NodeResult`, отмена и recovery.
- **Epic 1.3: Минимальный UI, PyQtGraph VIEWER, MLflow и базовые бенчмарки**
  - **Feature 1.3.1: Минимальный сквозной UI и VIEWER на PyQtGraph**
    - `Issue 1.3.1.1`: `CoreClient` (выделенный `QThread` + `asyncio`), адаптер `WorkGraphView ↔ NodeGraphQt` (плоский граф, `main`, поля ввода без `QSlider`), минимальная таблица `Data/SEIS` (4 колонки) и запуск `RunGraph`.
    - `Issue 1.3.1.2`: Процесс `seisflow-viewer` с разделением `viewer/session` (мандат по NATS, `readonly_session(snapshot_id)`) и `viewer/render` (`PyQtGraphRenderer`, grey-палитра).
  - **Feature 1.3.2: In-process MLflow projector и доказательная база MVP**
    - `Issue 1.3.2.1`: Минимальный `MLflow projector` (SQLite, `MLFLOW_ENABLE_WORKSPACES=true`, slug `<project>-<branch>`, parent/child runs, деградация при отключении).
    - `Issue 1.3.2.2`: Сквозной прогон `IMPORT/IN → SORT → BPFILTER → OUT → VIEWER → EXPORT` на синтетическом и реальном профиле; отчёт `develop/benchmarks/mvp_baseline.md` (RSS, latency, CPU vs GPU, сетка чанков) + финализированный `MVP_decision.md`.

#### Initiative 2: V1.0 — Промышленный однопользовательский продукт
- **Epic 2.1: Закрытие долга MVP и полная модель версий**
  - **Feature 2.1.1: Потоковый инжестор SEG-Y и очистка `MVP_decision.md`**
    - `Issue 2.1.1.1`: Потоковый инжестор `IMPORT_SGY` прямо в Icechunk (без 2× диска) + закрытие всех хардкодов из `MVP_decision.md`.
    - `Issue 2.1.1.2`: Поддержка оптимизированных access patterns `fast_<dim>` поверх Icechunk (Blosc/Zstd lossless + опциональный ZFP).
  - **Feature 2.1.2: Ветки, слияние, вложенные группы и управление проектом**
    - `Issue 2.1.2.1`: Полный цикл `Branch` (`CreateBranch`, `SwitchBranch`, `ArchiveBranch`, `MergeBranch` с 3-way semantic diff по нодам и Icechunk zero-copy/keep-тегами), `GroupSpec`/`SubGraph` с exposures и fan-out.
    - `Issue 2.1.2.2`: Шаблоны `/proj`, манифест `project.json`, теги, экспорт/импорт проекта архивом, автоматический SQLite Online Backup и GC кэша с арендой снапшотов (`cache.json`).
  - **Feature 2.1.3: Табличные объекты (`TableObject`) и метаданные**
    - `Issue 2.1.3.1`: Агрегат `TableObject` в Project DB (`VEL`, `MUTE`, `PICK`, `OTHER`) с неизменяемыми ревизиями, CAS и закреплением в `ExecutionSpec`, импорт/экспорт CSV и XLSX.
- **Epic 2.2: Промышленный UI, независимый Monitoring и VTK VIEWER**
  - **Feature 2.2.1: Полноценная оболочка QtAds и UX**
    - `Issue 2.2.1.1`: 4 базовых дока (`Data`, `Graph` с переключателем веток и вкладками графов, `Manager`, `Chat`-заглушка), perspectives, системный трей + диалог при закрытии, OS clipboard, шорткаты, темы (следует ОС), окно «Настройки» (`% от максимума`).
    - `Issue 2.2.1.2`: Исправление открытых UI-проблем: стабилизация холста NodeGraphQt при взаимодействии с доками QtAds (G3) и финализация поведения плавающих доков (BUG-001 / G10); редактор `GroupNode`/`SubGraph`, инспектор lineage `SEIS`, палитра команд.
  - **Feature 2.2.2: Независимое окно Monitoring**
    - `Issue 2.2.2.1`: Read-only сервис `seisflow-monitoring` (Local-lite из CORE + Dask `scheduler_info()` + MLflow API; опциональный режим Prometheus + NATS exporter с жёстким бюджетом кардинальности).
    - `Issue 2.2.2.2`: Окно `Monitoring` (прогресс/ETA, память/spill/диск, CPU/GPU/очередь, метрики MLflow, независимый `SourceHealth`, `NOT_CONFIGURED` вместо ложных нулей).
  - **Feature 2.2.3: Промышленный VTK 2D/3D VIEWER и интерактивный режим**
    - `Issue 2.2.3.1`: `VtkRenderer` (wiggle / variable area / плотность, палитры grey/seismic/viridis, 3 ортогональных среза в 3D + опциональный volume raycast, LOD-пирамиды при `OUT`, кэш и бюджет GPU, выгрузка неактивных окон, экспорт PNG, спектры на PyQtGraph, сравнение «до/после»).
    - `Issue 2.2.3.2`: Интерактивный «мир» VIEWER: команды `core.cmd.table.*` (пикировка/мьюты) и класс заданий `PREVIEW` (`core.cmd.interact.*`, scratch-ветка Icechunk, бюджет p95 ≤ 2 с, без мусора в ревизиях/MLflow).
- **Epic 2.3: Библиотека геофизических процедур V1 (под управлением владельца)**
  - **Feature 2.3.1: Импорт форматов геометрии и полевых данных**
    - `Issue 2.3.1.1`: Расширение `SEG-D` поверх потокового инжестора Icechunk; парсеры геометрии `SPS` и `P1/90`, присвоение геометрии и `HEADER_MATH`.
  - **Feature 2.3.2: Базовый граф обработки V1**
    - `Issue 2.3.2.1`: Амплитуды и преобразования: `AGC`, сферическое расхождение, `FK`, `FX`, `t-p`, `DECONVOLUTION`.
    - `Issue 2.3.2.2`: Кинематика и суммирование: `MUTE` (верхний и хирургический по `TableObject`), `NMO` (по `TableObject` или кубу), `STACK`, сквозная проверка сценария A6 на морской (stress) и нерегулярной наземной съёмке.
- **Epic 2.4: Облако, безопасность, надёжность и выпуск V1.0**
  - **Feature 2.4.1: Облачный контур Selectel и Podman**
    - `Issue 2.4.1.1`: Адаптер Selectel S3 (проверка STS и conditional writes, lease одного писателя, `TRANSFER` Local ↔ S3, read-only мандат VIEWER).
    - `Issue 2.4.1.2`: Образ воркера `/work/Containerfile` (`--only-group worker`) и `ClusterProvider` для облачной VM (`dask-gateway + Traefik + SQLite` в Podman rootless либо `TlsDaskProvider` по результатам проверки Python 3.14, бюджеты расчёта).
  - **Feature 2.4.2: Безопасность V1 и отказоустойчивость**
    - `Issue 2.4.2.1`: NATS nkeys и ACL на каждый процесс (`core`, `manager`, `ui`, `viewer`), карточка пользователя первого старта, `keyring`, TLS облака, журнал аудита.
    - `Issue 2.4.2.2`: Хаос- и нагрузочные тесты (все 10+ сценариев RELIABILITY + outbox poison + GC/lease + 30 ГБ 3D и 1–2 ТБ out-of-core), проверка бэкапа и восстановления.
  - **Feature 2.4.3: Обновление и финализация V1.0**
    - `Issue 2.4.3.1`: CLI `seisflow --install` / `seisflow --update` (бэкап БД + Alembic-миграция + runbook отката + докачка extras по кнопке из UI), Podman-дистрибутив release-ветки, руководство пользователя и выпуск `v1.0.0`.

#### Initiative 3: V2.0 — Корпоративный контур, многопользовательский режим и ИИ
- **Epic 3.1: Многопользовательский режим (5 людей + 5 ИИ) и корпоративный контур**
  - **Feature 3.1.1: Серверный CORE на PostgreSQL и корпоративная инфраструктура**
    - `Issue 3.1.1.1`: Миграция и матрица совместимости SQLite ↔ PostgreSQL (`FOR UPDATE`, `SKIP LOCKED` outbox, CAS при 10 конкурентных писателях).
    - `Issue 3.1.1.2`: Корпоративная СХД (S3/Ceph с conditional writes), корпоративный `dask-gateway` на Kubernetes/серверах с квотами, OIDC/JWT, TLS/mTLS, project-level ACL и межпроектное чтение с подтверждением.
- **Epic 3.2: ИИ-ассистент (MCP, `ai-<user>`, HITL, MLflow GenAI)**
  - **Feature 3.2.1: MCP-сервер и песочница `ai-<user>`**
    - `Issue 3.2.1.1`: Процесс `seisflow-ai` (генерация MCP tools из реестра контрактов, строгий allowlist, запрет кода/удаления/экспорта наружу, изоляция ветки `ai-<user>`).
    - `Issue 3.2.1.2`: HITL-одобрение (`human-approval-channel`: UI + Telegram-шлюз с уведомлениями, semantic diff, защита от spoofing/bypass), экспорт отчётов VIEWER в PPTX/PDF/HTML.
  - **Feature 3.2.2: MLflow GenAI, RAG и автоподбор параметров Optuna**
    - `Issue 3.2.2.1`: `ResponsesAgent`, AI Gateway, Prompt Registry, tracing и feedback/evaluation из одобрений.
    - `Issue 3.2.2.2`: RAG по документации (`sqlite-vec`/`pgvector`) и `param_autosearch` (Optuna trials в `ai-<user>` + HITL).
- **Epic 3.3: Расширение процедур и мини-IDE пользовательских нод**
  - **Feature 3.3.1: Промышленные процедуры и расширяемость**
    - `Issue 3.3.1.1`: Партии промышленных процедур (включая PS-данные 3D, миграции и расширенную геометрию) с эталонами и CPU/GPU эквивалентностью.
    - `Issue 3.3.1.2`: Мини-IDE виджет для пользовательских нод с изолированной проверкой контрактов и политикой безопасности, выпуск `v2.0.0`.

---

### F2. Новый стандарт `ПРИЁМКА` для независимого агента `accept`

Человеческая приёмка из `ROADMAP.md` убирается. Каждый Epic получает обязательный **машинно-проверяемый шлюз `ПРИЁМКА`** из 5 секций:

1. **Автоматические проверки (запускает сам `accept` на чистом `git diff main...dev`):**
   - `uv sync --locked`
   - `uv run ruff format --check && uv run ruff check` (включая `TID251` и `C901`)
   - `uv run mypy`
   - `uv run python -m core.contracts.export --check` (начиная с Initiative 1)
   - `uv run pytest --strict-markers -m "<маркеры Epic>"` (+ в V1 `pylint >= 8/10`)
2. **Доказательства функционала и цифр:** конкретные артефакты и пороги (например: `mvp_baseline.md` содержит RSS каждого процесса, `rtol <= 1e-4` CPU vs GPU на `BPFILTER`/`FFT`, время `GraphPatch` p95 < 300 мс).
3. **Негативный и fault-тест-лист:** конкретные сценарии, которые **обязаны** завершаться заданным `error_code` (`GRAPH_CYCLE`, `RevisionConflict`, `BACKPRESSURE`, `DEVICE_UNAVAILABLE`, `SPEC_TOO_LARGE`, обход HITL, краш на границе commit/publish/ack).
4. **Архитектурный аудит:** отсутствие обходов `ARCHITECT.md`, отсутствие заглушек/пропущенных тестов без маркировки, проверка чистоты SOLID/KISS/DRY, проверка актуальности `MVP_decision.md` (в Initiative 2 — 0 незакрытых пунктов!).
5. **Бинарный вердикт:** `ACCEPTED` или `REJECTED` с таблицей `Критерий | Команда/Файл | PASS/FAIL | Причина`. Никаких условных «принято с замечаниями».

### F3. Конфигурация моделей агентов

- Критические зоны (`CORE`, `CONTRACTS`, `MANAGER`, `RELIABILITY`, `STORAGE`):
  - `plan-critical`: `opencode-go/gemini-4-argon`
  - `build-critical`: `provod/claude-sonnet-5.5`
  - `review-critical`: `opencode-go/gpt-6-luna`
- Базовые зоны (`UI`, `VIEWER`, утилиты, `doc`, `github`): текущие модели (`glm-5.3`, `minimax-m3`, `qwen3.8-flash-next`).
- **`accept` (независимая приёмка):** рекомендую **`opencode-go/gpt-6-luna`** (другое семейство, чем у `plan-critical` = Gemini, `plan-basic` = GLM и `build-critical` = Claude — максимальная независимость!).
- Все промпты в `.opencode/agents/*.md` переводятся на FDD (`Initiative → Epic → Feature → Issue`), а в `plan-*.md` и `AGENTS.md` добавляется правило: вопросы к владельцу формулируются на стратегическом/продуктовом уровне, без мелкого технического микроменеджмента.

### F4. Решение

Заносим оба UI-дефекта (`G3` — подвижка холста NodeGraphQt при изменении доков QtAds; `G10` — пересмотр BUG-001 для плавающих доков) как явные `Issue 2.2.1.2` в **Initiative 2 (V1.0)**, не блокируя ими **Initiative 1 (MVP)**.

---

## Что будет создано/обновлено сразу после ваших ответов на `Questions_v2.md`

1. **`ARCHITECT.md` (новый, в корне)** — единая финальная архитектура: процессная модель (MVP / V1 Local-lite / V1 Cloud / V2 Corp), модель данных и версий (`Project → Branch → Graph → Group → Node`, `Layout`, `TableObject`), 3-уровневая политика контрактов, матрица стыков (`MDIO + Icechunk + Dask + MLflow`), границы импорта, модель угроз, принципы SOLID/KISS/DRY.
2. **`AGENTS.md` (финализирован)** — синхронизирован с `ARCHITECT.md`, иерархия правил (L1), 4 дока + 2 окна, `data_root`, GPLv3, SOLID/KISS/DRY/YAGNI(MVP), русский язык разработки, стратегический формат вопросов владельцу.
3. **`ROADMAP.md` (полностью переписан в FDD)** — 4 Initiatives (`0. Подготовка`, `1. MVP`, `2. V1.0`, `3. V2.0`), `Epic → Feature → Issue`, жёсткие машинные шлюзы `ПРИЁМКА` без человеческой приёмки.
4. **Skills (`/develop/skills/`)**:
   - переименование `GRAPTH → GRAPH`, удаление копий контрактов и противоречий во всех 19 skills;
   - создание 4 новых skills: `SEISMIC/SKILL.md`, `MVP/SKILL.md`, `INSTALL/SKILL.md`, `TESTING/SKILL.md`;
   - обновление `SKILLS.md` с иерархией приоритетов (L1) и точными связками.
5. **`.opencode/` и `README.md`** — `opencode.json` (суженные права `uv run`, профили `-basic`/`-critical`, модель `accept`), FDD-промпты агентов, обновлённый `README.md` (`seisflow --install`, `uv sync --locked`, GPLv3, `data_root`).
