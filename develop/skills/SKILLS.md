# Индекс skill-файлов SeisFlow

Загружать skill при работе в его области. При затрагивании нескольких областей загружать все соответствующие skills; изменение межпроцессного контракта обязательно включает CONTRACTS-keeper и ADR.

Порядок старшинства при расхождении — `AGENTS.md` §1. Каждое правило определено в одном месте: поля и семантика контрактов — только в CONTRACTS-keeper, остальные skills ссылаются на них; числовые бюджеты и лимиты — в PERFORMANCE-expert и `/settings`; численные допуски и сейсмические инварианты — в SEISMIC-expert.

| Skill | Файл | Область ответственности |
|---|---|---|
| CONTRACTS-keeper | `/develop/skills/CONTRACTS/SKILL.md` | Pydantic/JSON Schema, envelope, WorkGraph/GraphPatch/Layout/ExecutionSpec, DatasetRef, NodeResult, canonical hashes и monitoring contracts |
| CORE-builder | `/develop/skills/CORE/SKILL.md` | Kernel-актор, политики, машина состояний, Project DB, JetStream, backpressure, read API и recovery |
| GRAPH-builder | `/develop/skills/GRAPH/SKILL.md` | NodeGraphQt↔WorkGraph, GroupSpec/SubGraph, GraphPatch, revisions/hashes, validation, компиляция MANAGER и UI/AI parity |
| MANAGER-builder | `/develop/skills/MANAGER/SKILL.md` | Dask Client, компиляция графа, сегменты и стадии, ресурсы, journal, отмена и recovery |
| WORK-builder | `/develop/skills/WORK/SKILL.md` | Чистые ленивые ноды, pylops и устройства, среда Dask-воркеров, ограниченные метрики и образ вычислителя |
| SEISMIC-expert | `/develop/skills/SEISMIC/SKILL.md` | Единицы и скаляры, live_mask, сортировка, границы чанков, эталоны и допуски процедур |
| STORAGE-manager | `/develop/skills/STORAGE/SKILL.md` | Icechunk/MDIO, снапшоты и commit на сегмент, мандаты VIEWER, площадки хранения и retention |
| UI-style | `/develop/skills/UI/SKILL.md` | PySide6/QtAds, MVVM, четыре дока, стиль, HiDPI и perspectives |
| VIEWER-builder | `/develop/skills/VIEWER/SKILL.md` | Процесс просмотра, сеансы по snapshot_id, рендереры PyQtGraph/VTK и спектры |
| MONITORING-expert | `/develop/skills/MONITORING/SKILL.md` | Read-only агрегация CORE/MLflow/Prometheus, NATS/Dask/host telemetry, freshness, alerts и service discovery |
| TRACKING-expert | `/develop/skills/TRACKING/SKILL.md` | MLflow workspaces и runs, projector событий, bindings, lineage и деградация Tracking |
| RELIABILITY-expert | `/develop/skills/RELIABILITY/SKILL.md` | Идемпотентность, attempt, recovery, dead-letter и fault injection |
| PERFORMANCE-expert | `/develop/skills/PERFORMANCE/SKILL.md` | Бюджеты, чанкинг, конкурентность, параллелизм заданий и benchmarks |
| PROJECT-expert | `/develop/skills/PROJECT/SKILL.md` | Проекты, ветки и теги, манифест, экспорт/импорт и бэкапы |
| MVP-expert | `/develop/skills/MVP/SKILL.md` | Правила стадии MVP: YAGNI, MVP_decision.md, эталонные профили, бенчмарки |
| TESTING-expert | `/develop/skills/TESTING/SKILL.md` | Маркеры, уровни тестов, fault-injection, CPU/GPU parity и протокол ПРИЁМКА |
| CI-expert | `/develop/skills/CI/SKILL.md` | Workflows GitHub Actions, матрица ОС, обязательные проверки и запуск тестов Issue |
| INSTALL-expert | `/develop/skills/INSTALL/SKILL.md` | CLI `seisflow --install/--update`, binaries.json, extras, data_root, бэкапы и откат |
| LOGGING-expert | `/develop/skills/LOGGING/SKILL.md` | Логирование, correlation_id, журнал пользователя и ротация |
| LANG-expert | `/develop/skills/I18N_L10N/SKILL.md` | Интернационализация, RU/EN-ресурсы и локализация ошибок |
| Security-expert | `/develop/skills/SECURITY/SKILL.md` | Модель угроз, keyring, TLS, права NATS, мандаты и аудит |
| MCP-builder | `/develop/skills/MCP/SKILL.md` | MCP tools, схемы и подключение LLM-помощника |
| AI-control-manager | `/develop/skills/AI/SKILL.md` | AI Proposal, ветка `ai-<user_id>`, HITL, MLflow GenAI и качество агента |

## Обязательные связки

| Задача | Skills |
|---|---|
| Изменение WorkGraph, GroupSpec, GraphPatch, Layout, hashes или ExecutionSpec | GRAPH-builder + CONTRACTS-keeper + CORE-builder + MANAGER-builder + UI-style |
| Изменение раскрытия групп, сегментации или компиляции Dask | GRAPH-builder + MANAGER-builder + WORK-builder + RELIABILITY-expert |
| Изменение graph/job lineage в MLflow | GRAPH-builder + TRACKING-expert + CONTRACTS-keeper + CORE-builder |
| Добавление graph operation в MCP | GRAPH-builder + MCP-builder + CONTRACTS-keeper + CORE-builder + UI-style |
| Новая или изменённая процедура обработки | WORK-builder + SEISMIC-expert + TESTING-expert + GRAPH-builder |
| Изменение MonitoringQuery/Snapshot или telemetry binding | MONITORING-expert + CONTRACTS-keeper + CORE-builder + UI-style |
| Добавление метрики ноды | WORK-builder + MANAGER-builder + TRACKING-expert + MONITORING-expert |
| Добавление инфраструктурной метрики | MONITORING-expert + PERFORMANCE-expert + Security-expert |
| Изменение статуса по наблюдению или alert | Запрещено; управляющий сценарий оформляется через CORE-builder и Proposal/Command |
| Добавление фиксированного QtAds-дока | UI-style + LANG-expert + CI-expert |
| Работа в Initiative 1 (MVP) | MVP-expert + skills зоны Issue + TESTING-expert |
| Установка, обновление, extras или образ воркера | INSTALL-expert + CI-expert |
| Приёмка Epic агентом accept | TESTING-expert + CI-expert + skills зон Epic |
| Cloud/Corp telemetry | MONITORING-expert + MANAGER-builder + Security-expert + RELIABILITY-expert |
