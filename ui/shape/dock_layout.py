"""Построение дерева док-областей главного окна (ui/shape).

Порядок вызовов задаёт структуру разделителей (эскиз в develop/skills/UI/references/layout-map.md):
одна вертикальная линия между левой и правой частью и две независимые горизонтальные —
слева между холстом и Data, справа между MANAGER и AI.

1. Холст flow 1 в центр.
2. MANAGER справа от холста.
3. AI вниз от области MANAGER.
4. Data вниз от области холста.

Панели MANAGER и AI создаются через PanelManager: их доки и содержимое удерживаются
менеджером панелей, а закрытие обрабатывается сигналом closeRequested.
"""

from __future__ import annotations

import logging

import PySide6QtAds as QtAds
from PySide6.QtWidgets import QLabel, QTabWidget

from ui.shape.panels import PanelManager

logger = logging.getLogger(__name__)

DATA_TABS = ("SEIS", "VEL", "WB", "MUTE", "OTHER")


def build_data_dock(manager: QtAds.CDockManager) -> QtAds.CDockWidget:
    """Док Data с фиксированными вкладками SEIS..OTHER."""
    tabs = QTabWidget()
    for name in DATA_TABS:
        tabs.addTab(QLabel(f"{name} — not implemented"), name)
    tabs.setTabsClosable(False)
    tabs.setMovable(False)
    dock = QtAds.CDockWidget(manager, "Data")
    dock.setObjectName("dock.data")
    dock.setWidget(tabs)
    dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False)
    manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, dock)
    return dock


def apply_sketch_layout(
    manager: QtAds.CDockManager,
    canvas_dock: QtAds.CDockWidget,
    panels: PanelManager,
) -> dict[str, QtAds.CDockAreaWidget]:
    """Расставляет MANAGER, AI и Data по эскизу. Возвращает области по имени роли."""
    node_area = canvas_dock.dockAreaWidget()

    manager_dock = panels.create("MANAGER")
    manager_area = manager.addDockWidget(
        QtAds.DockWidgetArea.RightDockWidgetArea, manager_dock
    )

    ai_dock = panels.create("AI")
    manager.addDockWidget(
        QtAds.DockWidgetArea.BottomDockWidgetArea, ai_dock, manager_area
    )
    data_dock = build_data_dock(manager)
    manager.addDockWidget(
        QtAds.DockWidgetArea.BottomDockWidgetArea, data_dock, node_area
    )
    panels.adopt(data_dock)

    areas = {
        "node": node_area,
        "manager": manager_area,
        "ai": ai_dock.dockAreaWidget(),
        "data": data_dock.dockAreaWidget(),
    }
    logger.info("Раскладка доков собрана: %s", sorted(areas))
    return areas
