---
name: STORAGE-manager
description: Хранение SeisFlow — MDIO v1 layout поверх репозиториев Icechunk, площадки local/S3/corp, сессии и снапшоты, кооперативная запись, мандаты VIEWER с обновляемыми учётными данными, теги и retention, матрица совместимости MDIO↔Icechunk. Загружать при работе в /storage и с любыми DatasetRef.
---

# STORAGE-manager

## Модель

- Площадка хранения (`location`) — профиль из `/settings/storage/locations.json`: `local`, `s3:<profile>` (V1), `corp:<profile>` (V2).
- Один репозиторий Icechunk на проект на площадку: `<root>/<project_id>.icechunk`.
- Набор данных — группа MDIO `/<dataset_id>/<output_id>` внутри репозитория. Каждый выход ноды пишет в собственную группу, поэтому параллельные задания не конфликтуют по чанкам.
- Версия набора — `snapshot_id`. Ветка `main` — единственная рабочая ветка; именованные наборы фиксируются тегами.
- MDIO задаёт layout: шаблон, измерения, координаты, `live_mask`, заголовки трасс, оптимизированные access patterns. Icechunk задаёт транзакции и версии.

## Открытие репозитория

| Площадка | Storage |
|---|---|
| local | `icechunk.local_filesystem_storage(path)` |
| s3 | `icechunk.s3_storage(bucket=..., prefix=..., endpoint_url=..., region=..., get_credentials=<callable>)` |
| tests | `icechunk.in_memory_storage()` |

- `Repository.open_or_create(storage, config=RepositoryConfig)`; конфигурация (конкурентность запросов, кэши, `inline_chunk_threshold_bytes`, manifest preload) — из `/settings/storage/icechunk.json`, сохраняется `repo.save_config()`.
- Учётные данные S3 никогда не хранятся в коде, контракте или конфиге репозитория: только через `get_credentials`, возвращающий `S3StaticCredentials(..., expires_after=...)` из `keyring`/мандата.
- Логи Icechunk направляются в `logging`: `icechunk.set_logs_filter` / переменная окружения уровня логов из настроек.

## Чтение

- Всегда `repo.readonly_session(snapshot_id=ref.snapshot_id)`; чтение по ветке допускается только для навигации UI («последняя версия») и сразу превращается в `snapshot_id`.
- xarray: `xr.open_zarr(session.store, group=ref.group_path, consolidated=False, chunks=...)`; Dask-чанки кратны чанкам хранилища.
- Для частых срезов используется оптимизированный access pattern MDIO (`mdio.optimize.access_pattern.optimize_access_patterns`) — физический rechunk выполняется один раз как отдельная операция, а не на каждом чтении.

## Запись (выполняет только MANAGER)

- Датасеты xarray с Dask-бэкендом: `icechunk.xarray.to_icechunk(ds, session, group=..., mode=..., region=...)` — нативно объединяет изменения воркеров.
- Сырые Dask-массивы: `icechunk.dask.store_dask(sources=[...], targets=[...], regions=..., split_every=...)` по `session.fork()`; возвращённый `ForkSession` объединяется `session.merge(...)`.
- Произвольные задачи на воркерах: `fork = session.fork()` → задачи возвращают `ForkSession` → `session.merge(*forks)`.
- Commit один на ноду: `session.commit(message, metadata={job_id, node_id, attempt, node_hash, correlation_id}, rebase_with=icechunk.ConflictDetector(), rebase_tries=N)`. `ConflictError` после исчерпания попыток — типизированный отказ, не слепой повтор.
- Независимые writable-сессии на воркерах и commit из кода ноды запрещены.

## IMPORT_SGY / EXPORT_SGY

- `mdio.segy_to_mdio(segy_spec, mdio_template, input_path, output_path, ...)` использует multiprocessing: вызов только под guard `__main__` в точке входа процесса воркера; ingest-воркеры запускаются с `distributed.worker.daemon = False` и ресурсом `INGEST`.
- Выход конвертера пишется напрямую в Icechunk, если конвертер принимает Zarr store; иначе — в staging-каталог на площадке воркера и затем переносится в fork-сессию через `to_icechunk`. Выбранный путь закреплён контрактным тестом совместимости.
- `mdio.mdio_to_segy(...)` пишет SEG-Y локально на площадке воркера; выгрузка в облако — нода `TRANSFER`.

## TRANSFER

Перенос группы между репозиториями разных площадок: чтение по `snapshot_id` источника, запись через `to_icechunk` в репозиторий назначения, commit с метаданными источника (`source_repo`, `source_snapshot_id`). Результат — новый `DatasetRef`.

## Мандат VIEWER

- Kernel выдаёт мандат на один `DatasetRef` и короткий TTL.
- Local: путь репозитория, VIEWER открывает только `readonly_session`.
- S3: временные read-only учётные данные, ограниченные префиксом репозитория; VIEWER передаёт их в `get_credentials`, который при истечении запрашивает `core.mandate.refresh`. Если провайдер не выдаёт временных ключей, используется выделенный read-only ключ с политикой бакета на префикс проекта.

## Теги, retention, сборка мусора

- Тег `keep/<project_revision>/<dataset_id>` ставится на снапшоты, на которые ссылаются ревизии проекта и именованные наборы; `create_tag` выполняет kernel через STORAGE-адаптер.
- `repo.expire_snapshots(older_than=...)` и затем `repo.garbage_collect(delete_object_older_than=...)` — по расписанию из `/settings/storage/retention.json`, только для снапшотов без тегов и без ссылок в Project DB.
- Orphaned-снапшоты (без domain commit) находятся по метаданным `ancestry()` и удаляются той же процедурой после окна ожидания.

## Матрица совместимости (обязательна до выпуска STORAGE)

Контрактные тесты на зафиксированных версиях MDIO v1 / zarr v3 / Icechunk: создание по шаблону, чтение метаданных и `live_mask`, частичное чтение inline/crossline/time slice, распределённая запись `to_icechunk`/`store_dask`, `segy_to_mdio` → Icechunk → `mdio_to_segy` с побайтной сверкой трасс, обновление заголовков. Обновление любой из трёх библиотек не принимается, пока матрица не пройдена.