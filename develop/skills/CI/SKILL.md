---
name: CI-expert
description: CI SeisFlow на GitHub Actions — uv и lockfile, workflows ci.yml и install.yml, матрица ОС по триггерам, линтеры и mypy, уровни тестов, бинарные smoke-тесты и запуск тестов Issue. Загружать при написании CI и запуске тестов Issue.
---

# CI-expert

## Окружение

- `astral-sh/setup-uv`, `uv sync --locked`; `uv.lock` — единственный источник версий. Обновление зависимостей — отдельное изменение с полным прогоном матрицы.
- Бинарник `nats-server` — версия и SHA-256 из `/install_app/binaries.json`, кэшируется в `/bin` CI.
- Детерминизм: один и тот же коммит даёт один и тот же результат. Всё, что зависит от времени, сети и порядка файлов, изолируется временными каталогами и фиксированными сидами.

## Правила

- Падение тестов не подавляется: `continue-on-error` запрещён для тестовых шагов.
- Красный CI — приоритет номер один: работа останавливается, владельцу задаётся вопрос о дальнейших действиях.
- Фикстуры процессов (`nats_server`, `dask_cluster`, `icechunk_repo`, `mlflow_client`) — в `/tests/conftest.py`; каждая с изоляцией во временном каталоге и случайным портом на loopback.
- Тесты SEG-Y ingestion на Windows и macOS запускаются с методом старта `spawn`.
- Быстрый набор проверок идёт на каждый push; тяжёлый (GPU, интеграция, производительность) — отдельными workflows или по требованию.

## Триггеры и матрица

| Триггер | ОС | Содержимое |
|---|---|---|
| push в `dev` | Linux, Windows, macOS | `ruff format --check`, `ruff check`, `mypy`, `pytest --strict-markers` |
| PR в `main` | Linux, Windows, macOS | Тот же набор; с Initiative 1 добавляется `contracts.export --check` |
| `workflow_dispatch` | Linux, Windows, macOS | Ручной прогон полной матрицы |
| release | по тегу | Установка и smoke из `install.yml` |

Отдельного быстрого Linux-job нет: каждый запуск прогоняет полную матрицу четырёх таргетов (`ubuntu-latest`, `ubuntu-24.04-arm`, `windows-latest`, `macos-latest`) на GitHub-hosted runner'ах; `macos-15-intel` временно исключён (`ADR_CI.md`). Тесты одинаковы на всех ОС: пропуск по ОС не используется, вывод подпроцессов декодируется явно (`encoding="utf-8"`). `install.yml` запускается на тех же событиях (`push dev`, PR, ручной запуск) и на `release: published`.

GPU-тесты (`pytest -m gpu`) запускаются вручную на машине с GPU; результат прикладывается к приёмке. Self-hosted GPU-раннер — к облаку (Initiative 2).

## Workflows (`/.github/workflows`)

| Файл | Назначение |
|---|---|
| `ci.yml` | Набор проверок по триггерам из таблицы выше; матрица ОС по триггеру |
| `install.yml` | Установка из `github.sha`: `seisflow --install`, проверка SHA-256 бинарников, старт процессов, импорт SEG-Y, просмотр среза |
| `podman.yml` | Release: сборка образа воркера (`--only-group worker`), публикация digest |

## Пирамида тестирования

```text
        /     E2E   \        # медленные, дорогие — мало
       /       .     \
      /        .      \
     /    integration    \   # связки модулей — средне
    /      unit-tests     \  # быстрые, изолированные — много
```

Экономика пирамиды: unit-тестов много, потому что они дешёвые; E2E мало, потому что они ломаются от любой мелочи.

## Тесты: что считается хорошим

- Структура AAA: Arrange (подготовка) → Act (действие) → Assert (проверка).
- Один тест — одна проверка смысла; имя говорит, что проверяется, без чтения тела.
- Негативный путь обязателен: хороший тест проверяет и предсказуемый отказ.
- Тесты не проверяют приватные детали реализации; иначе рефакторинг ломает тесты при работающем коде.

## Маркеры pytest

Набор закрыт: `unit`, `contract`, `integration`, `faults`, `ui`, `perf`, `gpu`. Маркеры регистрируются в `pytest.ini`; тест без маркера не проходит `--strict-markers`.

- Тесты реального профиля имеют маркер `integration` и пропускаются без переменной `SEISFLOW_REAL_SEGY` (правило — TESTING-expert).
- Тесты UI запускаются с `QT_QPA_PLATFORM=offscreen`.
- `pylint` (не ниже 8/10) входит в набор с Initiative 2.

## Уровни тестов

| Маркер | Содержимое |
|---|---|
| `unit` | Изолированные функции и валидаторы |
| `contract` | Round-trip моделей, схемы, лимиты, отказы unknown enum/type |
| `integration` | Реальные `nats-server`, `LocalCluster`, Icechunk на временной ФС, MLflow на временной SQLite; реальный профиль по `SEISFLOW_REAL_SEGY` |
| `faults` | Сценарии skill RELIABILITY-expert |
| `ui` | Виджеты и доки в offscreen |
| `perf` | Бюджеты skill PERFORMANCE-expert, отчёт p50/p95/p99 как артефакт |
| `gpu` | Вычисления на GPU-устройстве |
