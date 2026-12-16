# Спайк 0.2.1.2: экспорт SEG-Y из Icechunk без копии MDIO

Скрипты проверяют механизм `EXPORT_SGY` из `ARCHITECT.md` §9: снапшот Icechunk →
`xr.open_zarr` → `to_segy` → `concat_files`, без промежуточного каталога Zarr/MDIO.
Результаты и вывод — `develop/adr/ADR_SEGY_EXPORT.md`. Каталог `develop/` исключён из
`ruff`, `mypy`, `pytest`.

## Файлы

| Файл | Назначение |
| --- | --- |
| `common.py` | спецификация SEG-Y (оси `shot_point`/`channel`), сэмплер RSS и диска |
| `prepare.py` | создаёт SEG-Y (синтетика или `--real <путь>`) и репозиторий Icechunk c `prepare.json` |
| `export_from_icechunk.py` | экспорт из снапшота с замерами, печатает JSON-отчёт |
| `compare_segy.py` | побайтное сравнение экспорта с исходником |
| `negative_cases.py` | негативные случаи и контроль детекторов (порча байта, подложенный Zarr, малый лимит) |
| `results/` | выводы запусков, приложенные к ADR |

## Запуск

```bash
# 1. Подготовка входа (каталоги вне git: /tmp/opencode или ~/.cache)
uv run python develop/spikes/0.2.1.2/prepare.py --profile small --raw-headers --work-dir /tmp/opencode/s2/small
uv run python develop/spikes/0.2.1.2/prepare.py --profile stress --raw-headers --work-dir ~/.cache/seisflow_spike_0212/stress
uv run python develop/spikes/0.2.1.2/prepare.py --real users/admin/data/seis/raw_data/F1000R1.sgy --raw-headers \
    --work-dir ~/.cache/seisflow_spike_0212/real

# 2. Экспорт (локальный потоки и LocalCluster)
uv run python develop/spikes/0.2.1.2/export_from_icechunk.py --work-dir /tmp/opencode/s2/small --report small.json
uv run python develop/spikes/0.2.1.2/export_from_icechunk.py --work-dir ~/.cache/seisflow_spike_0212/stress \
    --cluster --n-workers 2 --threads 2 --memory-limit 2GiB --report stress_cluster.json

# 3. Сравнение с исходником (0 — побайтно идентично)
uv run python develop/spikes/0.2.1.2/compare_segy.py --source /tmp/opencode/s2/small/source.sgy \
    --exported /tmp/opencode/s2/small/export.sgy --data-format float32

# 4. Негативные случаи и контроль детекторов (0 — все PASS)
uv run python develop/spikes/0.2.1.2/negative_cases.py --work-dir /tmp/opencode/s2/neg --report neg.json
```

Для реального профиля в `compare_segy.py` указать `--data-format ibm32`.
Реальный `F1000R1.sgy` берётся из `users/admin/data/seis/raw_data/` (в `.gitignore`)
и в репозиторий не копируется.
