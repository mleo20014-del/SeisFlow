---
name: UI-style
description: Desktop UI SeisFlow на PySide6/QtAds — MVVM, Qt Widgets без QSS, NodeGraphQt↔WorkGraph adapter, GroupNode/SubGraph, атомарный GraphPatch, WorkGraphView и UI/AI parity, доки Data/Graph/Manager/Chat, клиент NATS вне GUI-потока, HiDPI и perspectives. Загружать при любой работе в /ui.
---

# UI-style

## Слои и владение состоянием

```text
widget (/ui/shapes) → view-model (/ui/actions/vm)
                   → controller (/ui/actions) → CoreClient
```

- Виджет отображает pydantic-проекцию и эмитит сигналы; доменной и telemetry-логики в нём нет.
- View-model — QObject с свойствами/сигналами, тестируется без окон и не выполняет сетевой I/O.
- Контроллер формирует Proposal/Command. Read-only telemetry запросы не создают Proposal.
- `CoreClient` владеет NATS-соединением и адресует команды CORE, monitoring queries — `seisflow-monitoring`. UI не подключается к MLflow, Prometheus или Dask напрямую.
- Источник доменного состояния — CORE. Мониторинг — эфемерная проекция; она не восстанавливает задание и не меняет его статус.

## Потоки

- GUI-поток содержит только виджеты и view-models.
- `CoreClient` переносится в выделенный QThread с собственным asyncio-циклом. Межпоточное взаимодействие использует queued signals/slots.
- Короткое декодирование использует ограниченный QThreadPool; тяжёлая математика выполняется только WORK.
- `wait()`, блокирующий Future, `time.sleep()` и сетевой вызов в GUI-потоке запрещены.
- Поздний ответ помечается generation/request id и отбрасывается, если пользователь уже сменил проект, задание или диапазон.

## Синхронизация

- После reconnect UI получает snapshot `PROJECTIONS` и catch-up с сохранённого cursor/revision; полный replay EVENTS не выполняется.
- Пока CORE недоступен, последняя доменная проекция помечается устаревшей. Команды не имитируют успешное применение.
- Мутация содержит `expected_revision`; `REVISION_CONFLICT` предлагает сравнить, применить поверх актуальной ревизии или отменить.
- Интерактивный ввод коалесцируется QTimer с интервалом из настроек. Прогресс обновляет модель пакетами с ограниченной частотой.

## Доки и рабочее место

Базовый набор: `Data`, `Graph`, `Manager`, `Chat`. `Graph` — центральная область: слева вкладки графов `graph_id` активной ветки, справа выпадающий список веток `branch_id`; ветку можно открыть в отдельном доке со своими вкладками графов. Остальные доки фиксированы. `Monitoring` и `VIEWER` — отдельные окна; их открывает панель активности. Chat в V1 показывает нередактируемое уведомление о появлении ИИ-помощника в V2.

| Док | `objectName` | Содержимое |
|---|---|---|
| Data | `dock.data` | Пять фиксированных вкладок-каталогов `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER` |
| Graph | `dock.graph` | Форк NodeGraphQt; вкладки `graph_id`, список веток `branch_id` |
| Manager | `dock.manager` | Задания, кластеры и профили запуска |
| Chat | `dock.ai` | Заглушка уведомления о V2 |

- Все доки создаются до `restoreState`; закрытие фиксированного дока скрывает его без удаления.
- Центральная область — док `Graph` (`CDockManager.setCentralWidget`); запрет касается `QMainWindow.setCentralWidget`.
- Кнопка «+» в заголовке области вкладок графов создаёт новый граф `graphN` той же ветки доменной командой; имя вкладки — `title` графа.
- `saveState`/`restoreState`, perspectives и геометрия хранятся в `project_root/<project>/workspace.ini`. Повреждённая раскладка заменяется default без падения.
- При добавлении фиксированного дока версия layout повышается.
- Базовые горячие клавиши (Ctrl+C/V/X/Z/Y/S/F, Del, Enter для запуска, стрелки навигации в VIEWER) настраиваются через `/settings/ui/shortcuts.json`; UI их настройки — позже.

## QtAds

- Флаги задаются `CDockManager.setConfigFlag(...)` до создания `CDockManager` и выносятся в настройки UI (выпадающий список).
- Значения по умолчанию: `FocusHighlighting` (включён), `DefaultNonOpaqueConfig` (выбран), `DoubleClickUndocksWidget` (включён), `ActiveTabHasCloseButton` (выбран).
- Флаги, которые не настраиваются из UI: `DockAreaHasCloseButton` при `DockWidgetDeleteOnClose=false`; `ActiveTabHasCloseButton` либо `AllTabsHaveCloseButton` при `DockWidgetDeleteOnClose=true`. Auto-hide — `setAutoHideConfigFlags(...)`.
- Любую вкладку дока можно открепить в плавающее окно.
- `objectName` доков стабильны: от них зависит восстановление раскладки.
- Рабочее место: `saveState()`/`restoreState()` и `addPerspective()`/`openPerspective()`; хранение — `savePerspectives(QSettings)` в `project_root/<project>/workspace.ini`. Perspectives не являются версией проекта.
- Доки, требующие ресурсов, закрываются через `CustomCloseHandling` и освобождают подписки.
- Открытая проблема: холст NodeGraphQt смещается и масштабируется при перетаскивании и докинге соседних доков QtAds; закрывается стабилизацией матрицы вида в Initiative 2.

### Вкладки внутри Data

- Вкладки `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER` — фиксированные каталоги объектов проекта; закрыть и удалить их нельзя.
- Таблица `SEIS` показывает четыре колонки: `id`, `name`, `created_at`, `storage_uri`. Происхождение набора (`job_id`, `node_id`, `snapshot_id`, `branch_id`, `shape`, `chunks`) открывается по клику в компактной панели инспектора.

### Дополнительные источники

1. Официальный [гайд по QtAds](/develop/skills/UI/user-guide.md)
2. Официальный пример реализации [DeleteOnClose](/develop/skills/UI/references/deleteonclose.py)
3. [Скриншоты главного экрана](/develop/skills/UI/references/screenshots) — справочный материал отладки раскладки

## Окно Monitoring

Состав: selector задания, time range, job status/progress, MLflow params/metrics, NATS throughput/backlog, Dask workers/memory, независимые индикаторы источников.

- Один QTimer/scheduler инициирует обновление; интервал и лимиты берутся из `/settings/monitoring`.
- Запрос содержит `MonitoringQuery`; отображается только `MonitoringSnapshot` с совпадающими job, range и generation.
- Секции обновляются независимо. `STALE` показывает последнее наблюдение, `UNAVAILABLE` — типизированную причину, `NOT_CONFIGURED` — отсутствие настройки; отсутствие данных не заменяется нулём.
- Длинные ряды нормализуются и уменьшаются до `max_points` до передачи в model. Одна перерисовка применяет пакет изменений.
- При смене задания старый запрос отменяется; скрытая панель останавливает периодический refresh.
- Кнопки управления заданием вызывают команды CORE. Alert сам по себе не меняет состояние.
- Ссылки на MLflow/Dask/Grafana открывают внешнюю диагностику. Сторонние web UI не встраиваются: `QWebEngineView` и `iframe` запрещены.
- Окно Monitoring — отдельное окно процесса `seisflow-ui`, не док. Код окна лежит в `ui/monitoring`, данные оно получает запросами `monitoring.query.*` к `seisflow-monitoring`.

## Data и NodeGraphQt

- Data использует `QAbstractTableModel`/`QTableView` и `canFetchMore`/`fetchMore`; сортировка и фильтры выполняются read-only запросом CORE.
- Прямой QSql-доступ UI к Project DB запрещён. Модель не содержит всю таблицу в памяти.
- VIEWER — отдельное независимое окно; оно не встраивается в доки.

### Проекция WorkGraphView

`CoreClient` получает `WorkGraphView` вне GUI-потока. View-model проверяет `(project_id, branch_id, graph_id, revision, generation)` и передаёт immutable snapshot в GUI-поток. Адаптер строит NodeGraphQt graph одной batch-операцией:

1. Создать `GroupNode` для каждого `GroupSpec` и листовые nodes корня/SubGraph.
2. Построить exposed ports и рёбра по `Endpoint{node_id, port_id}`.
3. Применить позиции и оформление из `Layout` отдельно от semantic params.
4. Сохранить maps `node_id ↔ NodeGraphQt node`, `group_id ↔ GroupNode`, `(node_id, port_id) ↔ port`.

Title, NodeGraphQt internal id и позиция не являются доменными IDs. Палитра, ports, defaults и editors строятся из `NodeTypeDescriptor` и JSON Schema; Python `params_model` в UI не передаётся.

`GroupNode` отображает `GroupSpec`, его `SubGraph` — `GroupSpec.subgraph`. Переход внутрь группы меняет видимый уровень холста без доменной команды. Прямая связь через границу запрещена: адаптер предлагает `ExposeGroupInput` или `ExposeGroupOutput`.

### GraphPatch и подтверждение

NodeGraphQt signal меняет только локальный draft. Контроллер создаёт типизированный `GraphPatch` с новым `command_id` и текущей `expected_revision`, затем отправляет через `CoreClient`. Доменный успех наступает только после ответа CORE и подтверждённой ревизии.

Операции добавления содержат UUID, созданный до preview. Удаление зависимых рёбер/exposures входит в тот же atomic patch. Programmatic refresh временно блокирует edit signals, чтобы применение snapshot не создало обратную команду.

Локальный `QUndoStack` хранит доменные operations; undo/redo формирует обратный patch с новым `command_id` и актуальной revision. Перетаскивание нод, цвета и свёрнутость групп не создают ревизию: контроллер коалесцирует их командой `SetLayout` (правило last-writer-wins по ключу пользователя). Позиции и оформление не входят в `graph_hash/node_hash` и не сдвигают `expected_revision`.

`RunGraph` отправляется отдельной командой с selected outputs, launch profile и `expected_revision`. UI получает статус запуска из CORE и не создаёт Dask graph самостоятельно.

NodeGraphQt session/layout допускается только как вспомогательный UI export; CORE принимает исключительно `GraphPatch`/`WorkGraph` contracts.

### Reconnect, conflict и AI approval

- После reconnect UI применяет `WorkGraphView` своего графа и catch-up events с cursor; локальный draft не перезаписывает новую ревизию молча.
- `REVISION_CONFLICT` открывает semantic diff по operations, node paths и ports. Rebase повторяет patch поверх актуальной ревизии только после выбора пользователя.
- AI Proposal отображается как тот же semantic diff, включая вложенные группы и удаляемые связи. Кнопка approval отправляет отдельную команду; actor, срок, revision и HITL проверяет CORE.
- Для одного base revision и actor policy одинаковый UI/AI `GraphPatch` даёт одинаковый результат. Специальных AI-only graph operations нет.

## Стилизация

- Используются Qt Widgets, `SeisFlowStyle(QProxyStyle)` на базе Fusion, QPalette и SVG-иконки. Стек не меняется; внешние QSS-фреймворки не подключаются.
- **Визуальные референсы:**
  - **VS Code** — цветовые палитры (`dark`/`light`), компоновка доков/Activity Bar и **инженерная плотность** рабочих зон (`Data`, `Graph`, `Manager`, `Monitoring`).
  - **QFluentWidgets (zhiyiYo)** — эстетика и визуальная чистота контролов, диалогов и карточек настроек/инспектора (`SettingCard` / `ExpandGroupSettingCard`): мягкие скругления, согласованная высота инпутов и кнопок, чёткие состояния `hover`/`pressed`/`focus`, акцентный индикатор активной вкладки/пункта. **Без** Acrylic/Mica-прозрачности и **без** микроанимаций `QPropertyAnimation`.
- Токены тем, акцентного цвета (`accent`) и DIP-размеры находятся в `/settings/ui/tokens.json`; гибкая пользовательская кастомизация (выбор темы `dark`/`light`/следовать ОС, акцентный цвет и переопределения токенов) хранится в `/users/<user>/settings/` без использования QSS.
- `ThemeManager` — единственный владелец активной темы. После `themeChanged` обновляются palette, иконки, NodeGraphQt и все top-level окна.
- QSS и `setStyleSheet` не используются. Встроенный stylesheet QtAds отключается поддерживаемым флагом `DisableStylesheet`.
- Не используйте QSS нигде
- Цвета, размеры, шрифты и необработанные видимые строки в коде не хардкодятся. Все пользовательские строки проходят i18n.
- Состояния monitoring severity используют семантические токены и текст/иконку, а не только цвет.

## Жизненный цикл

- При закрытии UI с активными заданиями пользователь выбирает отмену или продолжение. CORE не завершается автоматически.
- Скрытие/закрытие Monitoring останавливает refresh и освобождает подписки; это не влияет на задание.
- При выходе останавливаются таймеры и subscriptions, завершается asyncio-цикл CoreClient, затем корректно останавливаются QThread.

## Обязательные правила кода

- Использовать pathlib, logging с `correlation_id`, короткие функции и docstrings.
- Ошибки границ преобразовывать в типизированный результат; видимый текст строить по `error_code` через i18n.
- Секреты, signed URL и токены не хранить в view-models, perspectives и логах.
- Изменения выполнять по фазам ROADMAP с обязательными тестами и приёмкой.

## Тесты

- View-model/controller: pytest с fake CoreClient, включая GraphPatch, RunGraph, commands, conflicts и monitoring partial/stale responses.
- Graph adapter: Graph dock→WorkGraph→NodeGraphQt→GraphPatch round-trip, stable IDs, nested GroupNode/SubGraph, exposures, fan-out, удаление связей и отсутствие команд при programmatic refresh.
- Parity: одинаковый UI/AI patch и semantic diff, PENDING_APPROVAL, rebase после REVISION_CONFLICT и snapshot+cursor reconnect.
- Widgets: pytest-qt/QTest offscreen; docking, четыре базовых дока, perspectives, broken layout и reconnect.
- Monitoring: один scheduler, cancel/stale response, downsampling и независимая деградация секций.
- Performance: Data 100k+ строк, графы 200/1000/3000 nodes и заданный monitoring point budget без блокировки GUI.
- Theme/HiDPI: обе темы, semantic states, DPR 100/150/200%, смена монитора и восстановление геометрии.
- Запреты проверяются статически: QSS, `QMainWindow.setCentralWidget`, прямой SQL/MLflow/Prometheus/Dask access и сетевой I/O в GUI-потоке.

## Примерная раскладка главного окна

* [layout-map.md](/develop/skills/UI/references/layout-map.md)
