---
name: CI-expert
description: CI SeisFlow на GitHub Actions — uv и lockfile, матрица ОС/Python/Qt/CUDA, MPS, проверки схем контрактов, линтеры, уровни тестов (unit, contract, integration с реальными nats-server/Dask/Icechunk/MLflow, fault-injection, UI offscreen, производительность), бинарные smoke-тесты. Загружать при написании CI и запуске тестов фазы.
---

# CI-expert

## Окружение

- `astral-sh/setup-uv`, `uv sync --locked`; `uv.lock` — единственный источник версий. Обновление зависимостей — отдельный PR с полным прогоном матрицы.
- Бинарник `nats-server` — версия из `/install_app/broker/version.json`, кэшируется в `/bin` CI.

## 1. Правила

- Падение тестов не подавляется: `continue-on-error` запрещён для тестовых шагов.
- Фикстуры процессов (`nats_server`, `dask_cluster`, `icechunk_repo`, `mlflow_server`) — в `/tests/conftest.py`, каждая с изоляцией во временном каталоге и случайным портом на loopback.
- Тесты SEG-Y ingestion на Windows/macOS запускаются с методом старта `spawn`.
- Каждый commit/push автоматически собирается и проверяется. Цель — поймать поломку **сразу**, а не через неделю, когда никто не помнит, что сломало. Главный принцип: **«чинить красное — приоритет №1»**. Если CI красный, то необходимо остановиться и спросить меня о дальнейших действиях.
- **Детерминизм** — один и тот же коммит всегда даёт один и тот же результат. Всё, что зависит от внешнего мира (время, сеть, порядок файлов, «на какой машине запустили»).
- **Изоляция** — тесты не влияют друг на друга и на среду. Каждый тест ставит сам нужное состояние и убирает за собой мусор. Общий mutable state между тестами.
- **Скорость обратной связи** — чем быстрее CI, тем чаще ему верят. Профессионалы дробят: быстрый lint+тест на каждый push, тяжёлое (GPU, интеграция, деплой) — отдельными воркфлоу или по требованию.

## Матрица

- ОС: `ubuntu-latest`, `windows-latest`, `macos-latest`.
- Python: версия из `.python-version` (3.14).
- Qt: версия PySide6 из lockfile; бинарный smoke-тест импортов `PySide6QtAds`, `vtkmodules.qt`, `icechunk`, `mdio`, `torch`.
- CUDA/MPS: отдельный self-hosted runner с GPU для меток `gpu`.

## Пирамида тестирования

```python
        /     E2E   \        #медленные, хрупкие, дорогие — мало
       /       .     \
      /        .      \
     /         .       \
    /    integration    \    #проверяют связку модулей — среднее
   /      unit-tests     \   #быстрые, изолированные, много
```

Смысл пирамиды — экономика: unit-тестов много, потому что они дешёвые и быстрые; E2E мало, потому что они ломаются от любой мелочи.

## Тесты: что считается хорошим

- **AAA-структура**: Arrange (подготовка) → Act (действие) → Assert (проверка). Читается за секунду.
- **Один тест — одна проверка смысла.** Не «тест всего модуля».
- **Имена-предложения**: "говорящие" названия без чтения тела, что говорит о том, что проверяется, .
- **Тесты негативного пути** — обязательны. Хороший тест проверяет не только «работает», но и «ломается предсказуемо». Твой `test_smoke_test_rejects_wrong_result` — ровно об этом.
- **Тесты не должны знать о внутренностях** (какие-то приватные поля, порядок вызовов) — иначе любая рефакторинг ломает тесты, хотя код работает. Это называется «тесты связывают реализацию».

## Маркеры pytest

`unit`, `contract`, `integration`, `faults`, `ui`, `perf`, `gpu`. Регистрируются в `pyproject.toml`; тест без маркера не проходит проверку `--strict-markers`.

## Workflows (`/.github/workflows`)

| Файл | Триггер | Содержимое |
|---|---|---|
| `install.yml` | push, PR | `ruff format --check`, `ruff check`, `pylint` (≥ 8/10) по изменённым файлам |
| `lint.yml` | push, PR | `ruff format --check`, `ruff check`, `pylint` (≥ 8/10) по изменённым файлам |
| `contracts.yml` | push, PR | `python -m core.contracts.export` + `git diff --exit-code config/` |
| `unit.yml` | push, PR | `pytest -m unit` на матрице ОС |
| `integration.yml` | PR | `pytest -m "integration or contract"`: реальный `nats-server`, `LocalCluster`, Icechunk на временной ФС, MLflow на временной SQLite |
| `faults.yml` | PR в `main`, nightly | `pytest -m faults` — сценарии skill RELIABILITY-expert |
| `ui.yml` | PR | `pytest -m ui` с `QT_QPA_PLATFORM=offscreen` |
| `perf.yml` | nightly, ручной | `pytest -m perf`, отчёт с p50/p95/p99 как артефакт, сравнение с бюджетами |
| `smoke.yml` | release | установка из `/install_app`, старт всех процессов, импорт SEG-Y, просмотр среза |
| `podman.yml` | release | сборка образа воркера, публикация digest |