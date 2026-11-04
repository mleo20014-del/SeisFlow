"""Построение дерева док-областей главного окна (ui/shape).

Порядок вызовов задаёт структуру разделителей (эскиз в develop/skills/UI/references/layout-map.md):
одна вертикальная линия между левой и правой частью и две независимые горизонтальные —
слева между холстом и Data, справа между MANAGER и AI.

1. Холст flow 1 в центр.
2. MANAGER справа от холста.
3. AI вниз от области MANAGER.
4. Data вниз от области холста.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtWidgets import QLabel, QTabWidget

from ui.theme.theme_manager import ThemeManager

logger = logging.getLogger(__name__)

DATA_TABS = ("SEIS", "VEL", "WB", "MUTE", "OTHER")


def build_data_dock(
    manager: QtAds.CDockManager, theme: ThemeManager
) -> QtAds.CDockWidget:
    """Док Data с фиксированными вкладками SEIS..OTHER."""
    tabs = QTabWidget()
    for name in DATA_TABS:
        tabs.addTab(QLabel(f"{name} — not implemented"), name)
    tabs.setTabsClosable(False)
    tabs.setMovable(False)
    dock = QtAds.CDockWidget("Data")
    dock.setObjectName("dock.data")
    dock.setWidget(tabs)
    manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, dock)
    return dock


def build_stub_dock(
    manager: QtAds.CDockManager, object_name: str, title: str
) -> QtAds.CDockWidget:
    """Док-заглушка фиксированной панели (MANAGER, AI)."""
    dock = QtAds.CDockWidget(title)
    dock.setObjectName(object_name)
    dock.setWidget(QLabel(f"{title} (stub)"))
    return dock


def apply_sketch_layout(
    manager: QtAds.CDockManager,
    theme: ThemeManager,
    canvas_dock: QtAds.CDockWidget,
) -> dict[str, QtAds.CDockAreaWidget]:
    """Расставляет MANAGER, AI и Data по эскизу. Возвращает области по имени роли."""
    node_area = canvas_dock.dockAreaWidget()

    manager_dock = build_stub_dock(manager, "dock.manager", "MANAGER")
    manager_area = manager.addDockWidget(
        QtAds.DockWidgetArea.RightDockWidgetArea, manager_dock
    )

    ai_dock = build_stub_dock(manager, "dock.ai", "AI")
    manager.addDockWidget(
        QtAds.DockWidgetArea.BottomDockWidgetArea, ai_dock, manager_area
    )

    data_dock = build_data_dock(manager, theme)
    manager.addDockWidget(
        QtAds.DockWidgetArea.BottomDockWidgetArea, data_dock, node_area
    )

    areas = {
        "node": node_area,
        "manager": manager_area,
        "ai": ai_dock.dockAreaWidget(),
        "data": data_dock.dockAreaWidget(),
    }
    logger.info("Раскладка доков собрана: %s", sorted(areas))
    return areas
