---
name: INSTALL-expert
description: Установка и обновление SeisFlow — Python CLI seisflow --install/--update, манифест binaries.json с SHA-256, раскладка зависимостей и extras uv, карточка первого запуска, data_root и project_root, Podman-образ воркера, бэкапы SQLite и откат по runbook. Загружать при работе в /install_app, /system, /settings и при изменении установки.
---

# INSTALL-expert

## CLI установки

Единый кроссплатформенный установщик — Python CLI. Скрипты `.sh` и `.ps1` не используются.

| Команда | Действие |
|---|---|
| `seisflow --install` | `uv sync --locked` + загрузка бинарников из манифеста |
| `seisflow --install --add <extra>` | Докачка extras (`cloud`, `corp`, `ai`) |
| `seisflow --update` | Обновление кода, бэкап БД, Alembic-миграция |

Установка требует сеть. После установки приложение работает без сети; сеть нужна облаку, установке и обновлению.

## Бинарники

- Манифест `install_app/binaries.json`: имя, версия, URL, SHA-256 для каждого бинарника (`nats-server`).
- Установщик проверяет сумму файла; несовпадение — отказ установки с типизированной ошибкой, файл не запускается.
- Бинарники кладутся в `<install_dir>/bin`; версия и путь фиксируются в манифесте.

## Зависимости

- Default-установка — локальный режим: контракты, core, storage, work, manager, UI, PyQtGraph, VTK, matplotlib, `pylops`.
- Default-установка на Linux и Windows включает `pylops[gpu-cu13]` (cupy), на macOS — обычный `pylops`; `torch` на Linux и Windows ставится из CUDA-индекса (`+cu130`), на macOS — CPU/MPS.
- Extras докачиваются командой `--add`: `[cloud]` (облачные клиенты S3, Prometheus, exporter), `[corp]` (PostgreSQL, OIDC, PyJWT, TLS). Extra `[ai]` (MCP, Optuna, sqlite-vec) добавляется в Epic 3.2.
- Группа `worker` (`--only-group worker`) — только математика, Dask, Icechunk, MDIO, `pylops`; без Qt, UI и MLflow. Используется образом воркера и запускается только на облачном сервере или кластере компании.
- `PySide6-WebEngine` не устанавливается.
- Версии всех пакетов — из `uv.lock`.

## Первый запуск

- Карточка первого запуска создаёт локальный профиль: `display_name` и выбор `data_root`. Пароль не запрашивается.
- `data_root` определяется в порядке: переменная `SEISFLOW_DATA_ROOT` → настройка пользователя → `platformdirs.user_data_dir("SeisFlow")`. Раскладка каталогов — ARCHITECT.md §2.
- `SystemFacts` каждый процесс вычисляет в памяти при старте; файла `system.json` на диске нет.
- Qt сам выбирает платформенный плагин (`windows`, `cocoa`, `wayland`, `xcb`); переменная `QT_QPA_PLATFORM` не задаётся. При сбое под Wayland процесс повторяет запуск с `xcb` (только Linux).

## Образ воркера

- `/work/Containerfile` собирает образ из `uv.lock` и группы `worker`.
- Digest образа входит в воспроизводимость задания при политике `reproducibility=strict`.
- Сборка релиза идёт только из кода репозитория (условие GPLv3).

## Бэкапы и откат

- Бэкап Project DB и MLflow DB — SQLite Online Backup по расписанию (по умолчанию раз в день) в `<data_root>/backups`; путь настраивается после первого сохранения проекта.
- Перед Alembic-миграцией `seisflow --update` сохраняет бэкап `data_root/db`.
- Откат — установка прошлой версии плюс восстановление бэкапа по runbook; runbook проверяется на копии данных.
- Миграция с повреждённой схемой прерывается, данные восстанавливаются из бэкапа.

## Тесты

- Установщик отклоняет бинарник с неверной суммой.
- `seisflow --update` сохраняет проекты, профили, данные и настройки; откат по runbook восстанавливает состояние.
- Установка → расчёт → просмотр → экспорт проходит на чистых машинах Linux, Windows и macOS.
- Первый запуск без правки реестра и без файла `system.json`.
