# ROADMAP

---

Дорожная карта SeisFlow для последовательного выполнения. Документ поддерживается актуальным, остаётся привязанным к `AGENTS.md` и изменяется через ADR при пересмотре архитектуры. Каждая завершённая фаза сопровождается коммитом в `dev`, каждый завершённый этап — push.

---

**Цикл этапа-сессии:** `plan` → `build` (фаза = подтверждение человека + коммит в `dev`) → `review` → `doc` → `accept` (независимая сессия). Приёмка этапа: CI + push в `dev`; проверка человеком: merge в `main`.

**Правила исполнения:**

- Этап — единица работы одной сессии; фаза — контрольная точка с самостоятельным результатом. Наличие кода не означает завершение без приёмки.
- Зависимости обязательны. Исключение или параллельная работа оформляются в плане этапа и не нарушают контракты.
- Каждая фаза оставляет код, тесты, документацию, commit SHA и воспроизводимые результаты проверок. `doc` выполняется до `accept`.
- Безопасность, i18n, логирование и тесты применяются с этапа 0. Этап 10 — системное усиление, а не начало этой работы.
- `accept-major/accept-std` выбирается по риску. Вердикт агента не заменяет обязательный CI и решение человека о merge.

## V1

- [ ] Этап 0: Фундамент.

    - **Цель:** получить воспроизводимую, кроссплатформенную основу, в которой последующие этапы не строятся на непроверенных предположениях.
    - **Зависимости:** нет.
    - **Результат этапа:** чистая установка проекта, единые команды проверки, базовая конфигурация, наблюдаемость и подтверждённая совместимость критичных библиотек.
    - Фаза 1: структура директорий, `uv`, ruff, pylint, pytest. **Результат:** lockfile и минимальный smoke-test запускаются из чистого checkout. **Артефакты:** `pyproject.toml`, `uv.lock`, базовые каталоги, конфигурация линтеров, `/tests`.
    - Фаза 2: CI GitHub Actions с матрицей ОС. **Результат:** одинаковые проверки выполняются на Linux, Windows и macOS; бинарные зависимости устанавливаются повторяемо. **Артефакты:** workflows, support matrix, ссылки на прогоны CI.
    - Фаза 3: `/system`, `/settings`, логирование с `correlation_id`, каркас i18n. **Результат:** настройки читаются по приоритету, ошибки имеют контекст, RU/EN-ресурсы собираются. **Артефакты:** адаптеры настроек, logging config, `/lang`, unit-тесты.
    - Фаза 4: технические spikes. **Результат:** проверены MDIO↔Icechunk, Qt/VTK, Dask `/metrics`, NATS exporter и процессный запуск; зафиксированы ограничения, reference-данные и первичные SLO. **Артефакты:** минимальные примеры, измерения, ADR и go/no-go заключения.
    - **ПРИЁМКА — агент:** на чистом checkout `uv sync --locked` и все обязательные проверки успешны; matrix CI зелёная; приоритет настроек, correlation ID, сборка переводов и результаты spikes подтверждены тестами или измерениями.
    - **ПРИЁМКА — человек:** команды установки воспроизводимы по документации; ограничения совместимости и SLO понятны; результаты этапа и merge в `main` утверждены.

- [ ] Этап 1: Контракты.

    - **Цель:** до реализации процессов зафиксировать единый язык взаимодействия UI, CORE, MANAGER, WORK, VIEWER и MONITORING.
    - **Зависимости:** этап 0.
    - **Результат этапа:** версионированные контракты, генерируемые схемы, единая доменная модель вложенного графа, канонические hashes и типизированные ошибки.
    - Фаза 1: pydantic-модели всех контрактов с `schema_version`. **Результат:** envelope, PROJECT, MANAGER, `WorkGraph`, `GroupSpec`, `GraphPatch`, `WorkGraphView`, `ExecutionSpec`, `DatasetRef`, `NodeResult`, `NodeMetricBatch`, `JobTelemetryBinding`, MonitoringQuery/Snapshot и viewer mandate валидируются одинаково; wire payloads не содержат Python classes. **Артефакты:** `/core/contracts`, golden messages, contract tests.
    - Фаза 2: экспорт JSON Schema, canonical JSON, `graph_hash/node_hash`, типизированные ошибки. **Результат:** схемы генерируются одной командой; RFC 8785 и hash projections имеют golden vectors; node hash учитывает параметры, реализацию, resource estimator и входные bindings; ошибки содержат `error_code` и `correlation_id`. **Артефакты:** `/config/contracts`, `/config/proc`, exporter, canonicalizer, compatibility/hash tests, ADR.
    - **ПРИЁМКА — агент:** round-trip и негативные тесты проходят; повторный export не создаёт незапланированного diff; GroupSpec и ExecutionSpec сохраняют стабильные IDs и pinned snapshots; UI metadata не меняет semantic hashes; частичный MonitoringSnapshot различает `STALE`, `UNAVAILABLE` и `NOT_CONFIGURED`; несовместимые изменения обнаруживаются.
    - **ПРИЁМКА — человек:** владельцы полей и правила совместимости согласованы; контракты не содержат секретов, сейсмических массивов и инфраструктурных high-cardinality labels; ADR и merge утверждены.

- [ ] Этап 2: CORE.

    - **Цель:** создать единый durable владелец доменного состояния, независимый от Qt и доступности внешних проекций.
    - **Зависимости:** этапы 0–1.
    - **Результат этапа:** команды, ревизии и задания переживают повторную доставку, конфликты и перезапуск процессов без двойных эффектов.
    - Фаза 1: Project DB (SQLAlchemy, Alembic, inbox/outbox). **Результат:** доменное изменение и outbox фиксируются одной транзакцией; immutable `WorkGraphRevision` и `ExecutionSpec` хранятся без перезаписи; bindings задания с run/cluster доступны read-only. **Артефакты:** `/core/state`, миграции, репозитории, DB-тесты.
    - Фаза 2: kernel-актор, graph validator, машина состояний, политики, идемпотентность. **Результат:** только kernel меняет состояние; atomic GraphPatch и frozen RunGraph проходят CAS; вложенный DAG, exposures, ports и params валидируются; bounded queue возвращает `BACKPRESSURE`; watchdog изолирует зависшую validation/транзакцию; поддержан `WAITING_FOR_HUMAN`. **Артефакты:** `/core/kernel`, graph validator, state-machine, nested-graph/backpressure/fault-injection tests, ADR.
    - Фаза 3: JetStream, dead-letter, супервизор, восстановление и read API. **Результат:** ack следует после durable outcome; poison messages получают историю попыток; recovery сверяет DB, NATS и фактические задания; UI использует snapshot+cursor; MONITORING получает `JobTelemetryBinding`. **Артефакты:** `/core/broker`, stream configs, recovery/read API tests.
    - **ПРИЁМКА — агент:** повтор команды не создаёт второй эффект; неверная `expected_revision` возвращает конфликт; patch применяется атомарно, cross-group cycles отклоняются, RunSpec не меняется после commit; переполнение очереди и зависание БД/validator наблюдаемы; падения на границах DB/NATS не теряют команду; восстановление не зависит от UI и telemetry.
    - **ПРИЁМКА — человек:** duplicate, conflict, backpressure, crash и restart продемонстрированы; поведение понятно по журналу; критические находки закрыты, merge утверждён.

- [ ] Этап 3: STORAGE и WORK.

    - **Цель:** доказать корректность data path и получить минимальную библиотеку ленивых нод без собственных транзакционных протоколов.
    - **Зависимости:** этапы 0–2.
    - **Результат этапа:** MDIO-наборы версионируются snapshots Icechunk, ноды возвращают ленивые результаты без commit, ресурсы и метрики ограничены контрактами.
    - Фаза 1: адаптеры Icechunk/MDIO, read-only мандаты. **Результат:** создание, commit и pinned-read работают локально; доступ VIEWER ограничен чтением конкретного репозитория и snapshot. **Артефакты:** `/storage`, adapters, metadata/live-mask и security tests.
    - Фаза 2: реестр нод `IN`, `OUT`, `TRANSFER`, `IMPORT_SGY`, `EXPORT_SGY`. **Результат:** ноды чисты и ленивы; Python registry отделён от wire descriptors; `BuildContext` собирает граф без worker, `TaskContext` создаётся на worker; регистратор блокирует запрещённые side effects; resource estimator учитывает входы; `report_metric` имеет allowlist и bounded aggregation. **Артефакты:** `/proc`, `/work`, схемы, context/numerical/resource/metric-cardinality tests.
    - **ПРИЁМКА — агент:** на SEG-Y fixtures сохраняются samples в tolerance, заголовки, координаты и live mask; snapshot pinning, cluster-boundary materialization, чистота нод и запрет worker commits проверены; RuntimeSpec сериализуется без device/session/client; per-block metrics отсутствуют.
    - **ПРИЁМКА — человек:** round-trip проверен на представительных данных; необратимые преобразования и numerical tolerance явно приняты; merge утверждён.

- [ ] Этап 4: MANAGER — сквозной расчёт без UI.

    - **Цель:** выполнить граф через нативный Dask и вернуть в CORE только небольшие воспроизводимые результаты и ограниченные метрики.
    - **Зависимости:** этапы 1–3.
    - **Результат этапа:** консольный запуск импортирует данные, выполняет граф, создаёт snapshot и восстанавливается после сбоев без двойного запуска.
    - Фаза 1: адаптер Dask, graph compiler, execution journal, ресурсы и приоритеты. **Результат:** GroupSpec раскрывается до leaf DAG; ancestor closure и cache substitution применяются до сборки; deterministic segments соединяют ленивые collections; execution identity отделена от `node_hash`; redelivery дедуплицируется журналом до Dask-эффекта; MANAGER предоставляет telemetry targets. **Артефакты:** `/manager`, compiler, `/db/manager.sqlite` schema, cluster profiles, target registry, compile golden/integration tests.
    - Фаза 2: кооперативный commit, `NodeResult`, `NodeMetricBatch`, прогресс, отмена. **Результат:** `to_icechunk`/`store_dask` завершаются merge и одним commit MANAGER; output refs закрепляются snapshot_id; статусы и metric batches идемпотентны; cancel/retry имеют явную attempt semantics; infra metrics не проходят через STATUS. **Артефакты:** Icechunk/Dask adapter, result handling, metric/progress reducers, cancellation/recovery tests.
    - **ПРИЁМКА — агент:** import→export успешен; nested fan-out/fan-in и cross-group cycles обработаны; resources сохраняются после Dask optimization; `node_hash` переиспользует допустимый результат; массивы и cross-cluster Futures отсутствуют в управляющей плоскости; crash на границах compile/submit/write/merge/commit/publish/ack, worker loss, cancel и redelivery не создают неверный статус или второй эффект.
    - **ПРИЁМКА — человек:** повторный запуск, отмена и восстановление продемонстрированы; ограничения ресурсов и метрик понятны; merge утверждён.

- [ ] Этап 5: PROJECT и Tracking.

    - **Цель:** связать пользовательские версии проекта с версиями данных и экспериментов, не смешивая источники истины.
    - **Зависимости:** этапы 2 и 4.
    - **Результат этапа:** проект создаётся, восстанавливается и откатывается; MLflow является восстанавливаемой проекцией событий с binding для MONITORING.
    - Фаза 1: шаблоны, ревизии, ветки, теги. **Результат:** Project DB хранит граф, конфигурацию и ссылки на snapshots; QtAds perspectives и MLflow runs остаются отдельными видами версий. **Артефакты:** `/proj`, миграции, manifests, lifecycle tests, ADR.
    - Фаза 2: проекция событий в MLflow, деградация без MLflow. **Результат:** parent run задания и nested runs листовых `(node_id, attempt)` связываются с graph revision/hash, group/node path и snapshots; входные datasets используют нативный MLflow API, outputs сохраняются в малый lineage manifest; `NodeMetricBatch` проецируется идемпотентно; projector возвращает `TrackingRunBound` и догоняет backlog. **Артефакты:** `/core/projections/mlflow.py`, async logging config, lineage manifests, offline/replay tests.
    - **ПРИЁМКА — агент:** проект восстанавливается после перезапуска; откат не перезаписывает историю Icechunk/MLflow; недоступность MLflow не останавливает расчёт; GroupNode и Dask task не создают runs; crash после create/log перед binding/cursor и duplicate event/batch не дублируют run или metric history.
    - **ПРИЁМКА — человек:** ветка, тег и откат выполнены; расчёт при остановленном MLflow завершён; lineage и binding проверены после восстановления сервиса.

- [ ] Этап 6: MONITORING — единый read-only контур.

    - **Цель:** объединить состояние задания, MLflow, NATS и Dask в одном задание-ориентированном API без второго владельца состояния и без нагрузки telemetry на CORE.
    - **Зависимости:** этапы 2, 4 и 5.
    - **Результат этапа:** `seisflow-monitoring` возвращает нормализованные snapshots с независимым health источников; Prometheus собирает NATS/Dask/host metrics; MLflow читается только через официальный API.
    - Фаза 1: сбор инфраструктурной телеметрии. **Результат:** Prometheus и NATS exporter запускаются супервизором; Dask targets обнаруживаются через MANAGER; retention, refresh и лимиты настраиваются; labels не содержат job/run/node/correlation identifiers. **Артефакты:** `/monitoring`, `/settings/monitoring`, scrape/file-SD configs, collector integration и cardinality tests.
    - Фаза 2: read-only query service. **Результат:** endpoints snapshot/range/targets объединяют CORE binding, MLflow params/metric history и Prometheus series; запросы имеют timeout, downsampling, лимиты и коалесцирование; SQL/Pushgateway path отсутствует. **Артефакты:** query facade, CORE/MLflow/Prometheus adapters, contract и partial-response tests.
    - Фаза 3: деградация, алерты и эксплуатационная диагностика. **Результат:** сбой одного источника не скрывает остальные; freshness и timestamps обязательны; alerts не меняют доменный статус; Grafana dashboard доступен как необязательная внешняя диагностика. **Артефакты:** alert rules, failure catalogue, optional Grafana dashboard, fault/security/performance tests.
    - **ПРИЁМКА — агент:** выбранный `job_id` связывается с run/cluster; throughput, backlog, worker memory и MLflow metric history доступны в одном snapshot; падение MLflow, Prometheus или MONITORING не влияет на расчёт; stale response и превышение лимитов обрабатываются типизированно.
    - **ПРИЁМКА — человек:** на реальном задании подтверждены понятность показателей, отсутствие ложных нулей и корректность freshness; пороги алертов и стоимость retention приняты; merge утверждён.

- [ ] Этап 7: UI.

    - **Цель:** дать пользователю полный рабочий сценарий поверх готового CORE и MONITORING, не перенося логику в Qt.
    - **Зависимости:** этапы 1, 2 и 4–6.
    - **Результат этапа:** MVVM-клиент CORE/MONITORING содержит граф, задания, метаданные, настройки и нативный Monitoring Dock.
    - Фаза 1: QtAds, пять базовых доков, токены стиля. **Результат:** Data, Graph, Manager, Monitoring и Chat имеют стабильные `objectName`; рабочее место поддерживает perspectives, несколько мониторов и mixed-DPI; используется SeisFlowStyle без QSS. **Артефакты:** `/ui/shapes`, design tokens, layout/state tests, screenshots.
    - Фаза 2: MVVM, таблица метаданных, менеджер заданий, «Настройки». **Результат:** model/view порционно загружает данные; команды идут через контроллеры; UI не обращается напрямую к SQL/MLflow/Prometheus/Dask; первый запуск создаёт runtime-профиль. **Артефакты:** `/ui/actions`, view-models, Qt smoke/integration tests.
    - Фаза 3: форк NodeGraphQt, WorkGraph adapter, GroupNode/SubGraph, параметризация нод, RU/EN. **Результат:** WorkGraphView проецируется со стабильными IDs; edit signals создают atomic GraphPatch; exposed ports поддерживают fan-out; programmatic refresh не создаёт команд; RunGraph отделён от редактирования; semantic diff и rebase работают; видимые строки переведены. **Артефакты:** `/ui/NodeGraphQt`, graph adapter/controllers, editors, `/lang`, round-trip/parity/interaction tests.
    - Фаза 4: Monitoring Dock. **Результат:** один scheduler обновляет выбранное задание; секции деградируют независимо; stale responses отбрасываются; длинные series уменьшаются до бюджета; сторонние web UI не встраиваются. **Артефакты:** monitoring widgets/view-model, fake-source и offscreen tests, screenshots RU/EN и обеих тем.
    - **ПРИЁМКА — агент:** сценарий nested graph→запуск→мониторинг работает мышью; WorkGraph→NodeGraphQt→GraphPatch сохраняет IDs/edges/exposures; одинаковый UI/AI patch даёт одинаковый результат; UI восстанавливается из CORE после reconnect; сетевой I/O не блокирует GUI; большие таблицы/графы, monitoring point budget, perspectives, HiDPI и RU/EN проверены.
    - **ПРИЁМКА — человек:** выполнен сценарий создание проекта→граф→запуск→наблюдение; интерфейс проверен на целевых мониторах и ОС; состояния ошибок и freshness понятны; UX-блокеры закрыты.

- [ ] Этап 8: VIEWER.

    - **Цель:** обеспечить быстрый 2D/3D-просмотр больших наборов без смешивания версий и влияния GPU-сбоев на UI.
    - **Зависимости:** этапы 3 и 7.
    - **Результат этапа:** отдельный VIEWER читает закреплённый snapshot напрямую из STORAGE и использует ограниченные ресурсы.
    - Фаза 1: VTK 2D/3D, закрепление `snapshot_id`. **Результат:** inline, crossline, time slice и объём открываются по read-only мандату; заданы reference datasets и бюджеты отклика. **Артефакты:** `/viewer`, snapshot session tests, visual fixtures, benchmark harness.
    - Фаза 2: LOD, отмена устаревших запросов, бюджет GPU. **Результат:** видимая область приоритетна; stale generation не отображается; cache и texture memory ограничены. **Артефакты:** tile scheduler, LOD/cache policy, cancellation и soak tests.
    - **ПРИЁМКА — агент:** бюджеты p95 и памяти выполнены на reference hardware; все запросы сеанса используют один snapshot; stale tiles отсутствуют; падение VIEWER не роняет UI/CORE/MONITORING.
    - **ПРИЁМКА — человек:** навигация и качество изображения проверены визуально; процесс VIEWER принудительно завершён и безопасно перезапущен.

- [ ] Этап 9: Облако и безопасность.

    - **Цель:** распространить доказанный локальный data path и telemetry на S3 и внешний Dask, усилив защиту всех доверенных границ.
    - **Зависимости:** этапы 4–8.
    - **Результат этапа:** гибридный Local+Cloud граф и мониторинг работают без публичных сервисов и секретов в контрактах, labels или логах.
    - Фаза 1: S3 Selectel, облачный Dask, Podman-образ. **Результат:** digest образа входит в воспроизводимость; cloud workers получают минимальный доступ; передача идёт через snapshots; внешние telemetry targets регистрируются MANAGER. **Артефакты:** storage/cluster/monitoring profiles, Containerfile, cloud integration tests.
    - Фаза 2: keyring, TLS, шифрование профиля. **Результат:** секреты хранятся в сейфе ОС; транспорт CORE, MLflow, NATS, Dask и telemetry шифруется; read-only credentials короткоживущие и ограниченные. **Артефакты:** security adapters, validated configs, threat checklist, secret/network tests.
    - **ПРИЁМКА — агент:** гибридный граф завершён; недоступность S3 и telemetry обрабатывается независимо; secrets scan чист; сервисы слушают только loopback/private network; cross-project telemetry access отклонён.
    - **ПРИЁМКА — человек:** гибридный сценарий и отказ облака проверены; сетевые правила, retention, стоимость и ограничения эксплуатации приняты.

- [ ] Этап 10: Надёжность и производительность.

    - **Цель:** доказать системные свойства на репрезентативных нагрузках и отказах.
    - **Зависимости:** этапы 0–9.
    - **Результат этапа:** зафиксированы baselines, устранены критические регрессии, проверены восстановление и совместный backup продукта.
    - Фаза 1: бенчмарки, чанкинг. **Результат:** измерены UI latency, throughput, memory, task count, storage requests, monitoring query cost и read amplification; выбраны access patterns и telemetry budgets. **Артефакты:** benchmark suites, datasets manifest, baseline reports, tuning ADR.
    - Фаза 2: хаос-тесты, ротация логов. **Результат:** process kill, redelivery, worker loss, S3/MLflow/Prometheus/MONITORING outage и soak-тесты завершатся предсказуемо; логи ограничены и не раскрывают секреты. **Артефакты:** fault/soak tests, alerts, failure catalogue.
    - Фаза 3: backup/restore. **Результат:** согласованно восстанавливаются Project DB, Icechunk, MLflow и пользовательские настройки; MONITORING заново строит cache/targets; Prometheus TSDB не требуется для доменного recovery. **Артефакты:** backup procedures, restore drill, compatibility tests.
    - **ПРИЁМКА — агент:** CI ловит заданные регрессии; все сбои дают типизированный результат; restore drill подтверждает целостность проекта, snapshots и telemetry bindings.
    - **ПРИЁМКА — человек:** отчёты производительности и отказов рассмотрены; известные ограничения приняты; восстановление выполнено по документации без авторских подсказок.

- [ ] Финализация V1 продукта и CD.

    - **Цель:** выпустить воспроизводимый продукт, который пользователь устанавливает, обновляет и эксплуатирует без команды разработки.
    - **Зависимости:** этап 10.
    - **Результат этапа:** выпущен `v1.0.0` с установщиками, обновлениями, пользовательской документацией и проверенным rollback.
    - Фаза 1: установщики для трёх ОС, обновления. **Результат:** пакеты содержат совместимые runtime dependencies и telemetry binaries; обновление сохраняет проекты, профили, данные и monitoring settings. **Артефакты:** `/install_app`, packages, migration/update tests, release checklist.
    - Фаза 2: CD по тегу, документация пользователя. **Результат:** tagged build публикует проверенные артефакты; quick start и troubleshooting повторяют реальный путь, включая деградацию мониторинга. **Артефакты:** CD workflow, README, `/docs`, checksums и release notes.
    - **ПРИЁМКА — агент:** на чистой машине каждой ОС пройдены установка→расчёт→мониторинг→просмотр→экспорт; обновление сохраняет проекты; CD не раскрывает секреты.
    - **ПРИЁМКА — человек:** release candidate принят конечным пользователем; rollback готов; владелец репозитория ставит тег `v1.0.0` и утверждает выпуск.

## V2

- [ ] Этап 11: Корпоративная среда — СХД, Dask, PostgreSQL.

    - **Цель:** перенести V1 в корпоративный контур без второй доменной модели или несовместимых контрактов.
    - **Зависимости:** V1, доступ к staging, корпоративные политики identity, сети и хранения.
    - **Результат этапа:** единая схема работает на PostgreSQL, СХД и corporate Dask с изоляцией проектов, telemetry и восстановлением после отказов.
    - Фаза 1: PostgreSQL и миграции. **Результат:** SQLAlchemy/Alembic подтверждают одинаковое поведение SQLite/PostgreSQL, включая CAS, bindings, транзакции и backup. **Артефакты:** миграции, compatibility suite, migration/rollback runbook.
    - Фаза 2: СХД и corporate Dask. **Результат:** адаптеры используют `DatasetRef`/`NodeResult`; кластерные ресурсы и quotas настраиваются без самописного scheduler; Prometheus targets изолируются по контуру. **Артефакты:** storage/cluster/monitoring adapters, Podman images, corporate integration tests.
    - Фаза 3: OIDC, TLS/mTLS и изоляция. **Результат:** identity выводится из authenticated session, права проверяет kernel, project-level ACL ограничивают события, данные и monitoring queries. **Артефакты:** security configuration, authorization matrix, audit tests.
    - **ПРИЁМКА — агент:** contract/fault-тесты проходят на PostgreSQL; corporate E2E и restore drill успешны; cross-project доступ к данным и telemetry отклонён; публичных портов нет.
    - **ПРИЁМКА — человек:** staging проверен эксплуатацией и безопасностью; миграция, rollback, quotas и ответственность утверждены.

- [ ] Этап 12: AI — MCP-сервер, HITL, MLflow GenAI.

    - **Цель:** добавить AI как второй источник Proposal без обхода авторизации, контрактов и человеческого контроля.
    - **Зависимости:** этапы 1, 2, 5 и 6; этап 11 для корпоративного развёртывания.
    - **Результат этапа:** AI выполняет только разрешённые tools, читает мониторинг через MonitoringQuery, предлагает изменения через kernel и создаёт наблюдаемые traces.
    - Фаза 1: MCP tools из pydantic-контрактов. **Результат:** схемы генерируются из тех же `WorkGraphView`, registry descriptors и `GraphPatch`, что команды UI; wire payloads не содержат Python classes; allowlist отделяет read-only monitoring от мутаций. **Артефакты:** `/ai`, generated tool schemas, schema-validity и UI/AI golden-patch tests.
    - Фаза 2: Proposal, HITL и авторизация. **Результат:** AI не исполняет произвольный код; одобрение показывает semantic diff и проверяется kernel вместе с base revision; actor не доверяется из payload; повтор Proposal идемпотентен. **Артефакты:** AI process, policy integration, HITL UI, adversarial/parity tests.
    - Фаза 3: MLflow tracing, Prompt Registry, evaluation и feedback. **Результат:** prompt/tool/trace связываются с command и approval; evaluation set формируется из подтверждённых и отклонённых предложений. **Артефакты:** tracing adapters, versioned prompts, evaluation datasets, quality report.
    - **ПРИЁМКА — агент:** schema-invalid Proposal, HITL bypass, actor spoofing и повторы отклонены; UI и AI используют идентичные GraphPatch operations и получают идентичные ошибки при одинаковой revision; monitoring tools не имеют write path; секреты и массивы отсутствуют в traces.
    - **ПРИЁМКА — человек:** разрешённые и запрещённые действия проверены вручную; объяснимость и качество пригодны; AI не получает release authority.

- [ ] Этап 13: RAG, Optuna.

    - **Цель:** улучшать качество ответов и параметров относительно измеримого baseline с контролем данных и ревизий.
    - **Зависимости:** этап 12, права на корпус документов и datasets, утверждённые метрики качества.
    - **Результат этапа:** RAG даёт проверяемые ссылки; оптимизация параметров воспроизводима и наблюдаема.
    - Фаза 1: RAG и vector search. **Результат:** документы версионируются, retrieval возвращает источники, sqlite-vec/pgvector выбираются по контуру без смены интерфейса. **Артефакты:** ingestion pipeline, indexes manifest, retrieval evaluation.
    - Фаза 2: Optuna. **Результат:** trials связаны с parent run и `base_revision`; MONITORING показывает их как часть эксперимента без high-cardinality infra labels; лучший результат проходит HITL. **Артефакты:** `param_autosearch`, study storage, concurrency/numerical/monitoring tests.
    - **ПРИЁМКА — агент:** качество сравнено с baseline; у каждого ответа есть источник или «не знаю»; trials воспроизводимы и не создают lost update; утечки данных отсутствуют.
    - **ПРИЁМКА — человек:** выигрыш качества оправдывает стоимость и сложность; происхождение данных одобрено; результаты Optuna проверены специалистом.

- [ ] Этап 14: Расширение библиотеки процедур.

    - **Цель:** добавлять промышленные алгоритмы независимыми партиями без снижения корректности, производительности и наблюдаемости.
    - **Зависимости:** стабильные этапы 3–6; этап 12 для автоматического экспорта AI tools.
    - **Результат этапа:** приоритетные процедуры имеют контракты, resource estimator, reference oracle, метрики и lineage.
    - Фаза 1: приоритизация и эталоны. **Результат:** для каждой ноды определены входы, units, dtype, граничные случаи, tolerance, resource model, allowlisted metrics и независимый эталон. **Артефакты:** node specifications, golden datasets, acceptance matrix.
    - Фаза 2: реализация CPU/GPU и регистрация. **Результат:** ноды ленивы и чисты; `node_hash` учитывает реализацию и estimator; схемы экспортируются в WORK и MCP; metrics соблюдают cardinality budget. **Артефакты:** `/proc`, `/work`, generated schemas, numerical/performance/metric tests.
    - Фаза 3: валидация и выпуск партии. **Результат:** документированы точность, ограничения, стоимость и совместимость; результаты доступны через UI/VIEWER/MONITORING. **Артефакты:** docs, benchmarks, release notes, accepted node pack.
    - **ПРИЁМКА — агент:** golden/reference, NaN/Inf, units/dtype, CPU/GPU equivalence, resources и metric limits проходят; commit остаётся за MANAGER.
    - **ПРИЁМКА — человек:** специалист подтверждает физическую корректность; приоритет и ограничения процедур приняты.

- [ ] Финализация V2.

    - **Цель:** поставить корпоративные и AI-возможности как управляемый upgrade.
    - **Зависимости:** этапы 11–14, принятые политики безопасности и качества.
    - **Результат этапа:** выпущен `v2.0.0` с миграцией V1, обновлённой документацией и откатом.
    - Фаза 1: upgrade, CD и эксплуатационная документация. **Результат:** обновление сохраняет проекты, snapshots, lineage, bindings и настройки; AI и внешняя Grafana отключаются без потери основного рабочего процесса. **Артефакты:** release workflows, migration tests, runbooks, release notes.
    - **ПРИЁМКА — агент:** upgrade V1→V2 и rollback проверены на копии реальных по структуре данных; security, quality, compatibility и monitoring degradation gates зелёные.
    - **ПРИЁМКА — человек:** владельцы продукта, эксплуатации и безопасности принимают release candidate; владелец репозитория утверждает тег `v2.0.0`.