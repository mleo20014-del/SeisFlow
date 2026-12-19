---
name: STORAGE-manager
description: Хранение SeisFlow — MDIO v1 layout поверх репозиториев Icechunk, площадки local/S3/corp, сессии и снапшоты, кооперативная запись, мандаты VIEWER с обновляемыми учётными данными, теги и retention, матрица совместимости MDIO↔Icechunk. Загружать при работе в /storage и с любыми DatasetRef.
---

# STORAGE-manager

## Модель

- Площадка хранения (`location`) — профиль из `/settings/storage/locations.json`: `local`, `s3:<profile>` (V1), `corp:<profile>` (V2).
- Один репозиторий Icechunk на проект на площадку: `<root>/<project_id>.icechunk`.
- Все данные пишутся в ветку `main` репозитория. Изоляция веток графа обеспечена пространством путей групп:

  ```text
  /<branch_id>/<dataset_id>/<job_id>/<output_id>
  ```

  Воркеры разных заданий и веток никогда не пишут в одну группу, поэтому коммиты не пересекаются. `Session.commit(rebase_with=ConflictDetector(), rebase_tries=N)` примиряет параллельные коммиты в непересекающиеся группы.
- Версия набора — `snapshot_id`. Именованные наборы фиксируются тегами; scratch-ветка `preview/<session>` служит классу `PREVIEW` и удаляется по истечении срока.
- MDIO задаёт layout: шаблон, измерения, координаты, `live_mask`, заголовки трасс. Icechunk задаёт транзакции и версии.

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
- Для частых срезов используются оптимизированные переменные `fast_<dim>`, если они есть в наборе. Читатель выбирает переменную по направлению доступа и не строит копий.

## Запись (выполняет только MANAGER)

- Датасеты xarray с Dask-бэкендом: `icechunk.xarray.to_icechunk(ds, session, group=..., mode=..., region=...)` — нативно объединяет изменения воркеров.
- Сырые Dask-массивы: `icechunk.dask.store_dask(sources=[...], targets=[...], regions=..., split_every=...)` по `session.fork()`; возвращённый `ForkSession` объединяется `session.merge(...)`.
- Произвольные задачи на воркерах: `fork = session.fork()` → задачи возвращают `ForkSession` → `session.merge(*forks)`.
- Один атомарный commit на исполняемый сегмент: все `OUT`, `TRANSFER` и LOD сегмента пишутся в свои группы до единого `commit()`. Метаданные commit: `branch_id`, `graph_id`, `job_id`, `attempt`, `segment_id`, `group_ids`, `node_ids`, `output_ports`, `correlation_id`. Сегмент без записей commit не создаёт.
- `commit(rebase_with=icechunk.ConflictDetector(), rebase_tries=N)` примиряет параллельные коммиты в непересекающиеся группы; `RebaseFailedError` после исчерпания попыток — типизированный отказ, не слепой повтор.
- Независимые writable-сессии на воркерах и commit из кода ноды запрещены.

## IMPORT_SGY / EXPORT_SGY

- `IMPORT_SGY`. `mdio.segy_to_mdio` принимает только путь `UPath` и не пишет в `IcechunkStore`. В MVP: `segy_to_mdio` → временный staging-каталог → `to_icechunk` → удаление staging (упрощение фиксируется в `develop/adr/ADR_MVP.md`). В V1: потоковый инжестор на базе `mdio.ingestion` (`SchemaResolver`, `Grid`, `build_mdio_dataset`) и `icechunk.dask.store_dask` без второй копии на диске; тот же инжестор лежит в основе расширения SEG-D.
- `segy_to_mdio` использует multiprocessing: вызов только под guard `__main__` в точке входа процесса воркера; ingest-воркеры запускаются с `distributed.worker.daemon = False` и ресурсом `INGEST`.
- `EXPORT_SGY`. Экспорт стримит напрямую из Icechunk без промежуточной копии: `readonly_session(snapshot_id)` → `xr.open_zarr` → `mdio.segy.blocked_io.to_segy` на ленивых массивах; склейку блоков в итоговый файл выполняет `mdio.segy.creation.concat_files`. Выгрузка SEG-Y в облако — нода `TRANSFER`.

## fast_<dim>

- `mdio.optimize_access_patterns` не вызывается: он мутирует обычный Zarr по пути из `dataset.encoding["source"]` и включает сжатие с потерями по умолчанию.
- Оптимизированные переменные `fast_<dim>` строятся ленивым `rechunk` в том же сегменте и записываются `to_icechunk` в тот же commit. Сжатие без потерь (Blosc или Zstd) по умолчанию; ZFP — только по явному флагу пользователя.

## TRANSFER

Перенос группы между репозиториями разных площадок: чтение по `snapshot_id` источника, запись через `to_icechunk` в репозиторий назначения, commit с метаданными источника (`source_repo`, `source_snapshot_id`). Результат — новый `DatasetRef`.

## Мандат VIEWER

- Kernel выдаёт мандат на один `DatasetRef` и короткий TTL.
- Local: путь репозитория, VIEWER открывает только `readonly_session`.
- S3: временные read-only учётные данные, ограниченные префиксом репозитория; VIEWER передаёт их в `get_credentials`, который при истечении запрашивает `core.mandate.refresh`. Если провайдер не выдаёт временных ключей, используется выделенный read-only ключ с политикой бакета на префикс проекта.

## Теги, retention, сборка мусора

- Тег `keep/<branch_id>/<dataset_id>` ставится на снапшоты, на которые ссылаются именованные наборы и результаты слияния; `create_tag` выполняет kernel через STORAGE-адаптер.
- Таблица `snapshot_leases` в Project DB защищает снапшоты активных заданий и кэша: аренда создаётся при фиксации `ExecutionSpec` и попадании в кэш, снимается при терминальном статусе задания. Сборка мусора пропускает снапшоты с арендой.
- `repo.expire_snapshots(older_than=...)` и затем `repo.garbage_collect(delete_object_older_than=...)` — по расписанию из `/settings/storage/retention.json`, только для снапшотов без тегов и без аренды. Квота кэша — `/settings/storage/cache.json` (доля свободного места).
- Orphaned-снапшоты (без domain commit) находятся по метаданным `ancestry()` и удаляются той же процедурой после окна ожидания.

## Матрица совместимости (обязательна до выпуска STORAGE)

Контрактные тесты на зафиксированных версиях MDIO v1 / zarr v3 / Icechunk: создание по шаблону, чтение метаданных и `live_mask`, частичное чтение inline/crossline/time slice, распределённая запись `to_icechunk`/`store_dask`, `segy_to_mdio` → Icechunk → `mdio_to_segy` с побайтной сверкой трасс, обновление заголовков. Обновление любой из трёх библиотек не принимается, пока матрица не пройдена.