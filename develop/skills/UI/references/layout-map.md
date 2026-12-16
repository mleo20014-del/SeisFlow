# layout-map.md

## 1. Зоны окна

| Зона | Содержимое | Токен ширины/высоты | Минимум |
|---|---|---|---|
| Верх | `QMenuBar`: `File`, `Help` слева; имя проекта по центру; toggleViewAction() для восстановления доков справа) | `menuBarHeight` | — |
| Лево | Полоса активности (аналог Activity Bar VS Code): только иконки, без подписей | `activityBarWidth`, иконка `activityBarIconSize` | фиксированная ширина, не меняется |
| Центр | Док `Graph` (`dock.graph`): холст NodeGraphQt, вкладки графов `graph_id` слева сверху, список веток `branch_id` справа сверху | — | `canvasMinWidth` × `canvasMinHeight` |
| Низ | Док-виджет `Data`: `QTabWidget` с вкладками `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER` | `bottomPanelDefaultHeight` | `bottomPanelMinHeight` |
| Право верх | Док-виджет `Manager` | `rightPanelDefaultWidth` (70% высоты правой колонки) | `rightPanelMinWidth` |
| Право низ | Док-виджет `Chat` (`dock.ai`): нередактируемое уведомление о появлении ИИ-помощника в V2 | та же ширина, что MANAGER (30% высоты правой колонки) | `rightPanelMinWidth` |
| Нижний край | `QStatusBar` | `statusBarHeight` | — |

Правая колонка (Manager + Chat) делится по высоте в пропорции 70/30 сверху вниз.

## 2. Окно целиком

| Параметр | Токен |
|---|---|
| Ширина/высота по умолчанию | `windowDefaultWidth` × `windowDefaultHeight` |
| Минимальная ширина/высота | `windowMinWidth` × `windowMinHeight` |

## 3. Полоса активности (левая)

- Содержит кнопки (svg), которые запускают отдельные виджеты приложения: `monitoring`, `viewer`, `settings`, `user` (первый набор для v1)
- Иконки только SVG, перекрашиваются токеном `textPrimary`.
- Полоса не является док-виджетом QtAds: это фиксированный виджет главного окна, как в VS Code. Она не докуется, не отделяется, не закрывается.

## 4. Полоса статусов (нижняя)

- Любое нажатие показывает сообщение в статус-баре QStatusBar через `self.tr()`, логика модулей не добавляется.

## 5. Меню

| Меню | Пункты v1 |
|---|---|
| `File` | `New graph`, `Save project` (раскладка, сброс `SetLayout`, тег по желанию), `Save project as` (ветка или копия проекта), `Остановить все службы` (супервизор останавливает kernel и дочерние процессы с подтверждением), `Exit app` |
| `Help` | переход в документацию проекта |

Базовые горячие клавиши: Ctrl+C/V/X (буфер обмена ОС), Ctrl+Z/Y (undo/redo), Ctrl+S (Save project), Ctrl+F (поиск), Del (удаление), Enter (запуск/применение), стрелки (навигация по разрезу в VIEWER). Настраиваются через `/settings/ui/shortcuts.json`.

## 6. Структура файлов UI

- `ui/shapes/` — визуальная часть: главное окно, виджеты (кроме NodeGraphQt, он живёт в `/ui/NodeGraphQt`).
- `ui/actions/` — контроллеры и view-model.
- `ui/monitoring/` — окно Monitoring (отдельное окно процесса `seisflow-ui`).
- `ui/theme/` — стиль, тема SeisFlow.
- `ui/icons/` — управление иконками и svg-комплекты.
- `ui/hidpi/` — загрузчик HiDPI и определение платформы.