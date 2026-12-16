# ADR: экспорт SEG-Y из Icechunk без промежуточной копии MDIO

- **Статус:** proposed
- **Дата:** 2026-12-16
- **Принятие:** переводится в `accepted` агентом `doc` после вердикта `ACCEPTED` приёмки Initiative 0
- **Решение:** результат спайка Issue 0.2.1.2; вывод go/no-go ниже
- **Зона:** STORAGE (Icechunk/MDIO, адаптер экспорта), WORK (`EXPORT` / `MDIO_TO_SEGY`)
- **Потребители:** Issue 1.2.2.2 (`EXPORT`, `MDIO_TO_SEGY`), Issue 1.2.1.1 (импорт с `segy_file_header`), `MVP_decision.md`

## Контекст

`ARCHITECT.md` §9 и §10 утверждают:

- `EXPORT_SGY` читает блоки из `readonly_session(snapshot_id)` и пишет их функцией
  `mdio.segy.blocked_io.to_segy`, принимающей ленивые массивы; склейку выполняет
  `mdio.segy.creation.concat_files`; промежуточной копии MDIO на диске нет;
- `mdio.mdio_to_segy` принимает только путь к каталогу MDIO (`UPath`) и не умеет
  открывать `IcechunkStore`; готовый конвейер собирается из её частей;
- заголовки трасс `raw_headers` (`V240`) и структурные заголовки пишутся Icechunk.

Спайк собирает конвейер из частей `mdio` без пути MDIO и измеряет его на малой
синтетике, stress-профиле ~2,1 ГБ и реальном `F1000R1.sgy`
(`users/admin/data/seis/raw_data/F1000R1.sgy`, в `.gitignore`, в репозиторий не копируется). Спайк — скрипты, не
продуктовый код: pytest-тестов и кода в `/storage`, `/work` нет; коды ошибок — строки
отчёта, типизированные коды вводит Issue 1.2.2.2.

## Окружение

Linux x86_64, Python 3.14.4, 12 логических ядер, 14 ГБ RAM. Версии из `uv.lock`
(сверены `importlib.metadata`, `results/environment.json`):

| Пакет | Версия |
| --- | --- |
| `multidimio` | 1.2.3 |
| `icechunk` | 2.3.1 |
| `zarr` | 3.4.1 |
| `xarray` | 2026.9.0 |
| `dask` / `distributed` | 2026.8.0 |
| `segy` | 0.6.2 |
| `numpy` / `scipy` | 2.5.4 / 1.18.1 |
| `psutil` | 7.2.2 |

`segyio` не установлен: эталонный ридер — `segy 0.6.2` (зависимость `mdio`). Свои
читатели в `compare_segy.py` читают байты файла напрямую и декодируют IBM float через
`segy.ibm.ibm2ieee`.

## Схема конвейера

```text
prepare.py (вне измерения):
  SEG-Y -> mdio.segy_to_mdio(MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=1, RAW_HEADERS=1)
        -> staging Zarr -> icechunk to_icechunk(mode="w") -> commit -> snapshot_id
        -> staging удаляется

export_from_icechunk.py:
  repo.readonly_session(snapshot_id)
    -> xr.open_zarr(session.store, consolidated=False, chunks={}, mask_and_scale=True)
    -> amplitude.encoding["preferred_chunks"] -> segy_export_rechunker (limit по умолчанию 300M)
    -> dataset.chunk(new_chunks)
    -> segy_file_header.attrs -> encode_segy_revision (rev1) -> make_segy_factory
    -> trace_mask.compute() -> окно isel по живым трассам (пустая маска — ошибка)
    -> project_headers_to_segy_spec(headers, spec)
    -> to_segy(samples, headers, trace_mask, factory, file_root=segy_parts/)
    -> records.compute()  [локальные потоки или LocalCluster]
    -> запись текстового и бинарного заголовков в выходной файл
    -> concat_files([output] + parts)  [каждый part удаляется после дописывания]
```

`prepare.py` повторяет MVP-импорт (`segy_to_mdio` → staging → `to_icechunk` →
удаление staging); импорт не измеряется, это только подготовка входа.

### Использованные функции mdio

Публичные (упомянуты в документации/экспортируются из подпакетов):

- `mdio.open_mdio`, `mdio.segy_to_mdio`;
- `mdio.segy.utilities.segy_export_rechunker` (вызывается без `limit`, действует значение по умолчанию mdio `"300M"`), `project_headers_to_segy_spec`;
- `mdio.segy.blocked_io.to_segy`;
- `mdio.segy.creation.make_segy_factory`, `concat_files`;
- `mdio.segy.compat.encode_segy_revision` — модуль не входит в `mdio.__all__`.

Приватные функции `mdio` **не вызывались**: `_prepare_export_revision` заменена
собственной 4-строчной обёрткой (паковка `segy_revision_major/minor` в `segy_revision`
для rev1-спецификации через `encode_segy_revision`), `_ensure_exportable_text_header`
не воспроизводится (см. ограничения). Тем не менее опора на модули `mdio.segy.*`
вне `mdio.__all__` — риск обновления `mdio`: Issue 1.2.2.2 изолирует вызовы в одном
адаптере `/storage` и закрывает их контрактным round-trip тестом (TESTING-expert).

## Критическая находка: заголовки файла при импорте

По умолчанию `mdio` **не сохраняет** текстовый и бинарный заголовки файла
(`MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=0` в `mdio/core/config.py`). После такого импорта
в наборе нет переменной `segy_file_header`, и экспорт падает с
`MDIOMissingVariableError` (`mdio.segy.creation.mdio_spec_to_segy`).

Спайк импортирует с `MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=1`; заголовки и
`binaryHeader`, и `textHeader`, и `rawBinaryHeader` переживают `to_icechunk` и чтение
из Icechunk. **Для Issue 1.2.1.1 / 1.2.2.2:** импорт `IMPORT` обязан ставить режим 1
(строгий, без молчаливого исправления текстового заголовка) и при его отсутствии
экспорт обязан возвращать типизированную ошибку (в прототипе `SEGY_HEADER_MISSING`).

## Воспроизведение

Команды — `develop/spikes/0.2.1.2/README.md`. Приложенные отчёты —
`develop/spikes/0.2.1.2/results/`: JSON по каждому запуску, сравнения
`{small,stress,real}_compare.json`, `negative_cases.json`, `environment.json`.

## Измерения

Формат входа: синтетика — `float32`, 5 % отсутствующих трасс (они становятся
`trace_mask = False` в регулярной решётке), гармоники 10 + 35 + 85 Гц;
реальный `F1000R1.sgy` — `ibm32`, 898 × 192 × 2201, 172 416 трасс.
Сэмплер опрашивал процесс и потомков и диск каждые 50 мс; пики — по всем замерам.
`threads 2` — локальный планировщик Dask с двумя потоками; `cluster` —
`LocalCluster(processes=True, n_workers=2, threads_per_worker=2, memory_limit=2GiB)`.

| Профиль | Размер SEG-Y | Запуск | Время, с | Пропускная способность, МБ/с | RSS всего, МБ | Пик RSS воркера, МБ | Пик part-файлов, МБ | Spill Dask, МБ | Пик диска, МБ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small (120×96×2000, 5 % отсутствующих трасс, 10 949 трасс) | 86,0 МБ | threads | 0,43 | 200 | 762 | — | 86 | 0 | 113 |
| small | 86,0 МБ | cluster 2GiB | 0,49 | 176 | 1605 | 800 | 86 | 0 | 156 |
| stress (1500×192×2000, 5 % отсутствующих трасс, 273 552 трассы) | 2149,7 МБ | threads | 5,54 | 388 | 1299 | — | 2109 | 0 | 2153 |
| stress | 2149,7 МБ | cluster 2GiB | 7,08 | 304 | 2876 | 1569 | 2133 | 578 | 2154 |
| real (898×192×2201, 172 416 трасс) | 1487,1 МБ | threads | 5,12 | 290 | 1987 | — | 1482 | 0 | 1490 |
| real | 1487,1 МБ | cluster 2GiB | 7,24 | 205 | 3286 | 1643 | 1475 | 575 | 1543 |

Пик RSS всего в режиме `cluster` включает процесс-родитель (~0,9–1,3 ГБ),
планировщик и воркеров; критерию `memory_limit` воркера соответствует столбец
«Пик RSS воркера».

Проверка `memory_limit` воркера на stress:

| `memory_limit` воркера | Исход |
| --- | --- |
| 2GiB (2 воркера) | успех, пик RSS воркера 1569 МБ (77 % лимита), spill 578 МБ |
| 1GiB (2 воркера) | отказ: `distributed.scheduler.KilledWorker` после перезапуска nanny при 96 % памяти |
| 64MiB (1 воркер) | нет завершения за 90 с (воркер на паузе по лимиту), процесс убит по таймауту |

Вывод по Epic 1.2 («`EXPORT_SGY` на stress укладывается в `memory_limit` воркера»):
**go** при `memory_limit` воркера не меньше ~1,6 ГБ на stress 2,1 ГБ, то есть около
0,75 МБ лимита на 1 МБ SEG-Y. Дефолты `memory_limit` (доля RAM) надо выбирать с этим
запасом; при 1GiB задача не деградирует, а падает `KilledWorker`, поэтому бюджет
формулы чанка в PERFORMANCE-expert должен учитывать пик воркера, а не среднее.

## Проверка «нет копии MDIO» (staging)

**Определение.** Staging — появление на диске каталога Zarr/MDIO (признаки `.zarray`,
`.zgroup`, `zarr.json`), являющегося копией набора. Part-файлы `to_segy` — куски
итогового SEG-Y, не копия MDIO; spill Dask — сброс оперативной памяти, не копия.
Каталог `segy_parts/` и `dask_spill/` измеряются отдельно, прочие подкаталоги
`--work-dir` (кроме репозитория Icechunk) — это staging.

Результаты всех шести прогонов (`results/*.json`): `other_dirs = 0` МБ во всех
замерах; `staging_found_after = []`; `leftover_parts_files = 0`. Контроль детектора:
подложенный Zarr-каталог `fake_staging.mdio` найден (`negative_cases.json`),
репозиторий Icechunk не считается staging.

Пик part-файлов ≈ 0,99× размера итогового SEG-Y (2133 из 2149,7 МБ на stress).
Склейка `concat_files` дописывает каждый part в выходной файл и удаляет его сразу,
поэтому пик диска **≈ 1,0× размера итогового SEG-Y** (2153–2154 МБ на stress), а не
2×: исходные опасения о двукратном пике не подтвердились. В режиме `cluster` к этому
добавляется spill до 578 МБ (27 % файла) при жёстком лимите 2GiB.

## Корректность round-trip

`compare_segy.py` по каждому файлу:

| Профиль | Заголовок текстовый | Заголовок бинарный | Заголовки трасс | Отсчёты побайтно | Отсчёты после декодирования | Итог |
| --- | --- | --- | --- | --- | --- | --- |
| small (`float32`) | равно | равно | 0 отличий | 0 отличий | — | **идентичен** |
| stress (`float32`) | равно | равно | 0 отличий | 0 отличий | — | **идентичен** (`cmp` пуст) |
| real (`ibm32`) | равно | равно | 0 отличий | 0 отличий | 0 отличий | **идентичен** (`cmp` пуст) |

Контроль детектора: порча одного байта заголовка 5-й трассы и одного байта отсчёта
7-й трассы найдена (`trace_header_bad_traces = 1`, `sample_bytes_bad_traces = 1`).
Два независимых указателя: `compare_segy.py` (код 0) и `cmp` (пустой вывод).

IBM-float реального профиля прошёл `IBM -> float32 -> IBM` **побайтно** (декодер и
энкодер `segy` согласованы; расхождений после декодирования нет).

### Мёртвые трассы

Экспорт записывает только трассы с `trace_mask = True` (и slice-окно по живым
трассам). Отсутствующие в источнике трассы не восстанавливаются:
`grid_traces = 288 000`, `live_traces = 273 552`, `exported_traces = 273 552`,
`dead_traces_dropped = 0` относительно исходного файла (в источнике этих трасс не было
изначально). Для профиля с маской round-trip «побайтно» возможен только относительно
живых трасс; правило для `MVP_decision.md`: `EXPORT_SGY` не восстанавливает мёртвые
трассы регулярной решётки, а выгружает живые в порядке решётки. Решение для Issue
1.2.2.2 — зафиксировать это поведение в `MVP_decision.md`.

## Ленивость

До `compute()` в отчёте: `samples_is_dask = true`, `headers_is_dask = true`;
граф `block_io_records` содержит 57 задач (small), 1188 (stress), 1072 (real).
Размер одного чанка после `segy_export_rechunker(limit="300M")`:
87,9 МиБ (small, весь набор одним чанком), 281,3 МиБ (stress), 283,7 МиБ (real).
`trace_mask` вычисляется заранее (`compute()`) для окна `isel` — это единственное
чтение до графа, размер маски 12 КБ (stress).

## Негативные случаи

Тексты и типы источников — `results/negative_cases.json` (входные данные для
типизированных ошибок Issue 1.2.2.2):

| Случай | Источник | Текст / тип | Предлагаемый `error_code` |
| --- | --- | --- | --- |
| Неизвестный `snapshot_id` | `icechunk` `repo.readonly_session` | `SnapshotNotFoundError: snapshot id not found` (в сообщении id нормализуется: последний символ `0`; далее контекст Rust) | `SNAPSHOT_NOT_FOUND` |
| Репозиторий отсутствует | `icechunk` `Repository.open` | `RepositoryNotFoundError: the repository doesn't exist` | `SNAPSHOT_NOT_FOUND` (или отдельный `REPOSITORY_NOT_FOUND`) |
| Нет `segy_file_header` | `mdio` (или прототип до вызова mdio) | `mdio`: `MDIOMissingVariableError: MDIO does not contain SEG-Y file headers to write to output. Call mdio.update_segy_file_headers(...) to add textHeader and binaryHeader.` (текст по исходникам `mdio.segy.creation.mdio_spec_to_segy`, проверить в Issue 1.2.2.2); прототип: `SEGY_HEADER_MISSING` | `SEGY_HEADER_MISSING` |
| Пустая `trace_mask` | `mdio.mdio_to_segy` (строка 112) | `ValueError: No traces will be written out. Live mask is empty.`; прототип поднимает то же сообщение до вызова `to_segy` | `EMPTY_TRACE_MASK` |

Контрольные проверки детекторов в `negative_cases.py`: порча байта найдена, подложенный
Zarr найден, экспорт при `memory_limit=64MiB` не завершился за 90 с (воркер на паузе) —
все три `PASS`. Запуск `negative_cases.py` — код 0.

## Ограничения

- **Выход только на локальный диск.** `to_segy`/`concat_files` пишут SEG-Y в локальную
  файловую систему; прямая выгрузка в облако не поддерживается (облако — через
  `TRANSFER`, `ARCHITECT.md` §9). В Icechunk `LocalFileSystem` предупреждает, что
  хранилище не безопасно для конкурентных коммитов: на этапе экспорта чтение только
  по `snapshot_id`, запись идёт в файлы SEG-Y.
- **Текстовый заголовок.** Прототип не вызывает приватную
  `mdio.segy.creation._ensure_exportable_text_header`: невалидный (не ASCII) текстовый
  заголовок в наборе приведёт к ошибке `create_textual_header`, а не к молчаливому
  исправлению. Для Issue 1.2.2.2: либо валидировать заголовок на импорте (режим 1),
  либо брать исправление в адаптер с тестом.
- **Опора на внутренние модули `mdio.segy.*`.** Функции вне `mdio.__all__`
  (`segy_export_rechunker`, `project_headers_to_segy_spec`, `to_segy`, `concat_files`,
  `make_segy_factory`, `encode_segy_revision`) проверяются контрактным round-trip
  тестом при обновлении `mdio`.
- **Проверено на одном профиле каждого типа** (малая и stress синтетика 2D и один
  реальный 2D-профиль). 3D-наборы и `selection_mask` не проверялись; код
  `mdio_to_segy` их поддерживает, но спайк их не покрывает.
- **Пик RSS и время** зависят от машины (12 ядер, 14 ГБ RAM); числа Dask `threads` и
  `cluster` — ориентир для бенчмарков, а не норматив.
- **`segyio` отсутствует**, сверка только с `segy 0.6.2` и `cmp`.

## Вывод go / no-go

| Утверждение `ARCHITECT.md` §9–10 | Вывод | Условие |
| --- | --- | --- |
| `EXPORT_SGY` идёт из `readonly_session(snapshot_id)` через `xr.open_zarr` и `to_segy`, без копии MDIO | **go** | `other_dirs = 0`, `staging_found_after = []` на всех прогонах; нужен `MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=1` на импорте |
| `concat_files` склеивает части без двукратного пика диска | **go** | пик диска ≈ 1,0× SEG-Y + spill Dask (до 27 % при жёстком лимите) |
| Round-trip заголовков и трасс побайтный | **go** | подтверждено на `float32` и `ibm32`; мёртвые трассы не восстанавливаются (правило в `MVP_decision.md`) |
| Экспорт укладывается в `memory_limit` воркера | **go с условием** | при `memory_limit ≥ ~1,6 ГБ` на stress 2,1 ГБ; при 1GiB — `KilledWorker` |
| Готовый `mdio_to_segy` не работает с Icechunk, нужна сборка из частей | **go** | собрана из публичных частей, без приватных функций; внутренние модули `mdio.segy.*` — риск обновления |

No-go нет. Расхождений, блокирующих Issue 1.2.2.2, нет.

## Рекомендации

Для Issue 1.2.2.2 (`EXPORT` / `MDIO_TO_SEGY`):

1. Собирать экспорт в одном адаптере `/storage` по схеме спайка; держать вызовы
   `mdio.segy.*` в одном модуле и защитить контрактным round-trip тестом (сравнение
   `float32` и `ibm32`, включая `F1000R1.sgy` локально, с маской).
2. Ошибки: `SNAPSHOT_NOT_FOUND` (или пара с `REPOSITORY_NOT_FOUND`), `SEGY_HEADER_MISSING`,
   `EMPTY_TRACE_MASK`; пользовательский текст — из каталога сообщений по `error_code`,
   технический текст источника — в лог с `correlation_id`.
3. В `IMPORT` (Issue 1.2.1.1) выставлять `MDIO__IMPORT__SAVE_SEGY_FILE_HEADER=1`
   (строго, без исправления заголовка) — иначе `EXPORT` нечем писать заголовки файла.
4. Оценивать размер чанка экспорта от `memory_limit` воркера с запасом: пик воркера на
   stress 2,1 ГБ — 1,57 ГБ при лимите 2GiB; при лимите ниже пика Dask убивает воркер.
5. `MVP_decision.md`: зафиксировать, что `EXPORT_SGY` выгружает только живые трассы
   (`trace_mask`) в порядке решётки и не восстанавливает мёртвые; побайтный round-trip
   гарантируется для профиля без отсутствующих трасс и для живых трасс с маской.
6. Выходной файл пишется локально; запись в S3 — через `TRANSFER` после экспорта.

## Следствия

- `ARCHITECT.md` менять не требуется: все утверждения §9–10 подтверждены (с двумя
  уточнениями: требование `SAVE_SEGY_FILE_HEADER` на импорте и запас `memory_limit`).
- ADR остаётся `proposed` до вердикта `ACCEPTED` приёмки Initiative 0; `doc` переводит
  его в `accepted` после вердикта.
