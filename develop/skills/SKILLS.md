# Индекс skill-файлов SeisFlow

Загружать skill при работе в его области. При затрагивании нескольких областей загружать все соответствующие skills; изменение межпроцессного контракта обязательно включает CONTRACTS-keeper и ADR.

| Skill | Файл | Область ответственности |
|---|---|---|
| CI-expert | `/develop/skills/CI/SKILL.md` | CI pipeline, матрица совместимости, обязательные проверки и приёмка фаз |
| UI-style | `/develop/skills/UI/SKILL.md` | PySide6/QtAds, MVVM, пять базовых доков, Monitoring Dock, стиль, HiDPI и perspectives |
| CORE-builder | `/develop/skills/CORE/SKILL.md` | Kernel-актор, политики, машина состояний, Project DB, JetStream, backpressure, read API и recovery |
| CONTRACTS-keeper | `/develop/skills/CONTRACTS/SKILL.md` | Pydantic/JSON Schema, envelope, WorkGraph/GraphPatch/ExecutionSpec, DatasetRef, NodeResult, canonical hashes и monitoring contracts |
| GRAPTH-builder | `/develop/skills/GRAPTH/GRAPTH.md` | NodeGraphQt↔WorkGraph, GroupSpec/SubGraph, GraphPatch, revisions/hashes, validation, Dask compilation и UI/AI parity |
| STORAGE-manager | `/develop/skills/STORAGE/SKILL.md` | Icechunk/MDIO, snapshots, мандаты VIEWER, площадки хранения и retention |
| WORK-builder | `/develop/skills/WORK/SKILL.md` | Чистые ленивые ноды, Dask workers, ресурсы, GPU, ограниченные метрики и образ вычислителя |
| MANAGER-builder | `/develop/skills/MANAGER/SKILL.md` | Dask Client, компиляция графа, ресурсы, приоритеты, дедупликация, прогресс и telemetry targets |
| TRACKING-expert | `/develop/skills/TRACKING/SKILL.md` | MLflow runs/params/metrics/lineage, projector событий, bindings и деградация Tracking |
| MONITORING-expert | `/develop/skills/MONITORING/SKILL.md` | Read-only агрегация CORE/MLflow/Prometheus, NATS/Dask/host telemetry, freshness, alerts и service discovery |
| PROJECT-expert | `/develop/skills/PROJECT/SKILL.md` | Проекты, ревизии, ветки, теги, backup и версионирование |
| VIEWER-builder | `/develop/skills/VIEWER/SKILL.md` | VTK 2D/3D, LOD, cache, snapshot sessions и GPU-бюджеты |
| RELIABILITY-expert | `/develop/skills/RELIABILITY/SKILL.md` | Идемпотентность, retry, recovery, dead-letter и fault injection |
| PERFORMANCE-expert | `/develop/skills/PERFORMANCE/SKILL.md` | Chunking, concurrency, SLO, query/series budgets и benchmarks |
| LOGGING-expert | `/develop/skills/LOGGING/SKILL.md` | Логирование, correlation_id, журнал пользователя и ротация |
| LANG-expert | `/develop/skills/I18N_L10N/SKILL.md` | Интернационализация, RU/EN-ресурсы и локализация ошибок |
| MCP-builder | `/develop/skills/MCP/SKILL.md` | MCP tools, схемы и подключение LLM-помощника |
| AI-control-manager | `/develop/skills/AI/SKILL.md` | AI Proposal, HITL, MLflow GenAI и качество агента |
| Security-expert | `/develop/skills/SECURITY/SKILL.md` | Keyring, шифрование, TLS, авторизация, сетевая изоляция и секреты |

## Обязательные связки

| Задача | Skills |
|---|---|
| Изменение WorkGraph, GroupSpec, GraphPatch, hashes или ExecutionSpec | GRAPTH-builder + CONTRACTS-keeper + CORE-builder + MANAGER-builder + UI-style |
| Изменение раскрытия групп, сегментации или Dask compilation | GRAPTH-builder + MANAGER-builder + WORK-builder + RELIABILITY-expert |
| Изменение graph/job lineage в MLflow | GRAPTH-builder + TRACKING-expert + CONTRACTS-keeper + CORE-builder |
| Добавление graph operation в MCP | GRAPTH-builder + MCP-builder + CONTRACTS-keeper + CORE-builder + UI-style |
| Изменение MonitoringQuery/Snapshot или telemetry binding | MONITORING-expert + CONTRACTS-keeper + CORE-builder + UI-style |
| Добавление метрики ноды | WORK-builder + MANAGER-builder + TRACKING-expert + MONITORING-expert |
| Добавление инфраструктурной метрики | MONITORING-expert + PERFORMANCE-expert + Security-expert |
| Изменение статуса по наблюдению или alert | Запрещено; управляющий сценарий оформляется через CORE-builder и Proposal/Command |
| Добавление фиксированного QtAds-дока | UI-style + LANG-expert + CI-expert |
| Cloud/Corp telemetry | MONITORING-expert + MANAGER-builder + Security-expert + RELIABILITY-expert |
