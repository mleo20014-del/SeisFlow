# layout-map.md

## 1. Зоны окна

| Зона | Содержимое | Токен ширины/высоты | Минимум |
|---|---|---|---|
| Верх | `QMenuBar`: `File`, `Help` слева; имя проекта по центру; toggleViewAction() для восстановления доков справа) | `menuBarHeight` | — |
| Лево | Полоса активности (аналог Activity Bar VS Code): только иконки, без подписей | `activityBarWidth`, иконка `activityBarIconSize` | фиксированная ширина, не меняется |
| Центр | Док `Graph` (`dock.graph`): холст NodeGraphQt, вкладки графов `graph_id` слева сверху, список веток `branch_id` справа сверху | — | `canvasMinWidth` × `canvasMinHeight` |
| Низ | Док-виджет `Data`: `QTabWidget` с вкладками `SEIS`, `VEL`, `MUTE`, `PICK`, `OTHER` | `bottomPanelDefaultHeight` | `bottomPanelMinHeight` |
| Право верх | Док-виджет `Manager` | `rightPanelDefaultWidth` (70% высоты правой колонки) | `rightPanelMinWidth` |
| Право низ | Док-виджет `Chat` (заглушка, поле ввода) | та же ширина, что MANAGER (30% высоты правой колонки) | `rightPanelMinWidth` |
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
| `File` | `New graph`, `New table`, `New chat`, `New data`, `Save project`, `Save project as`, `Exit app` (сохранение, безопасное завершение процессов, выход из приложения и завершение работы daemon), `Kill all processes`|
| `Help` | заглушка: в будущем будет переход в документацию проекта|

Горячие клавиши пока что не назначаются. В будущем будет реализовано.

## 6. Структура файлов UI

- `ui/shapes/` — визуальная часть: главное окно, виджеты (кроме NodeGraphQt, так как он живёт только в `/ui/NodeGraphQt`).
- `ui/actions/` — логика ui.
- `ui/theme/` — стиль, SeisFlow тема.
- `ui/icons/` — управление иконками и svg-комплекты
- `ui/hidpi/` — загрузчик HiDPI и определение платформы.