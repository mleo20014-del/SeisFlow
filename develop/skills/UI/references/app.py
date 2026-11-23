import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

import PySide6QtAds as QtAds
from NodeGraphQt import NodeGraph
from NodeGraphQt.nodes.base_node import BaseNode
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QCloseEvent, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ui.theme.seisflow_style import SeisFlowStyle
from ui.theme.theme_manager import ThemeManager

# ---------------------------------------------------------------------------
# Ноды-заглушки для демонстрации
# ---------------------------------------------------------------------------

class InNode(BaseNode):
    """Источник данных (IN)."""
    __identifier__ = "seisflow.nodes"
    NODE_NAME = "IN"

    def __init__(self):
        super().__init__()
        self.add_output("out")


class OutNode(BaseNode):
    """Приёмник данных (OUT)."""
    __identifier__ = "seisflow.nodes"
    NODE_NAME = "OUT"

    def __init__(self):
        super().__init__()
        self.add_input("in")


class TransferNode(BaseNode):
    """Перенос данных (TRANSFER)."""
    __identifier__ = "seisflow.nodes"
    NODE_NAME = "TRANSFER"

    def __init__(self):
        super().__init__()
        self.add_input("in")
        self.add_output("out")


# ---------------------------------------------------------------------------
# Тема графа (простая inline-версия apply_theme_to_graph)
# ---------------------------------------------------------------------------

def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def apply_theme_to_graph(graph: NodeGraph, theme: ThemeManager) -> None:
    """Перекрашивает граф токенами активной темы."""
    colors = theme._theme_colors()
    if not colors:
        return

    bg = colors.get("editorBackground", "#1E1E1E")
    border = colors.get("border", "#454545")
    panel = colors.get("panelBackground", "#252526")
    text = colors.get("textPrimary", "#CCCCCC")
    accent = colors.get("accent", "#007ACC")

    graph.set_background_color(*_hex_to_rgb(bg))
    graph.set_grid_color(*_hex_to_rgb(border))

    for node in graph.all_nodes():
        node.set_color(*_hex_to_rgb(panel))
        if hasattr(node.view, "text_color"):
            node.view.text_color = (*_hex_to_rgb(text), 255)
        if hasattr(node.view, "border_color"):
            node.view.border_color = (*_hex_to_rgb(border), 255)

    viewer = graph.viewer()
    if viewer is not None:
        for pipe in viewer.all_pipes():
            pipe.set_pipe_styling((*_hex_to_rgb(accent), 255), width=2, style=0)


# ---------------------------------------------------------------------------
# Главное окно
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("SeisFlow — NodeGraph QtAds Prototype")
        self.resize(1440, 900)

        # Тема и стиль приложения.
        self._theme = ThemeManager()
        app = QApplication.instance()
        app.setStyle(SeisFlowStyle(self._theme))
        app.setPalette(self._theme.palette())

        # Флаги QtAds до создания CDockManager.
        QtAds.CDockManager.setConfigFlag(QtAds.CDockManager.eConfigFlag.OpaqueSplitterResize, True)
        QtAds.CDockManager.setConfigFlag(QtAds.CDockManager.eConfigFlag.FocusHighlighting, True)
        self.dock_manager = QtAds.CDockManager(self)

        # ===================================================================
        # Центральная область: NodeGraphQt (полотно, заполняет всё доступное место)
        # ===================================================================
        self._graph = NodeGraph()
        self._graph.register_node(InNode)
        self._graph.register_node(OutNode)
        self._graph.register_node(TransferNode)

        graph_widget = self._graph.widget

        # Expanding — полотно заполняет всё доступное центральное пространство.
        # Минимальный размер pequeño — чтобы не сжималось слишком сильно.
        graph_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        graph_widget.setMinimumSize(200, 200)

        apply_theme_to_graph(self._graph, self._theme)

        central_dock = QtAds.CDockWidget(self.dock_manager, "NodeGraph")
        central_dock.setObjectName("dock.nodegraph")
        central_dock.setWidget(graph_widget)
        central_dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        central_area = self.dock_manager.setCentralWidget(central_dock)
        central_area.setAllowedAreas(QtAds.OuterDockAreas)

        # Контекстное меню ПКМ на полотне — создание нод.
        graph_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        graph_widget.customContextMenuRequested.connect(self._on_graph_context_menu)

        # ===================================================================
        # Правая область: AI (текстовое поле)
        # ===================================================================
        self._ai_edit = QPlainTextEdit()
        self._ai_edit.setPlaceholderText("Введите свой запрос...")
        ai_dock = QtAds.CDockWidget(self.dock_manager, "AI")
        ai_dock.setObjectName("dock.ai")
        ai_dock.setWidget(self._ai_edit)
        ai_dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        self.dock_manager.addDockWidget(
            QtAds.RightDockWidgetArea, ai_dock, central_area
        )
        self.menuBar().addAction(ai_dock.toggleViewAction())

        # ===================================================================
        # Правая область: Manager (QTableView, растягивается на весь док)
        # ===================================================================
        manager_widget = QWidget()
        manager_layout = QVBoxLayout(manager_widget)
        manager_layout.setContentsMargins(0, 0, 0, 0)
        manager_table = QTableView()
        manager_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        manager_model = QStandardItemModel(5, 3)
        manager_model.setHorizontalHeaderLabels(["Имя", "Тип", "Статус"])
        manager_table.setModel(manager_model)
        for r in range(5):
            manager_model.setItem(r, 0, QStandardItem(f"профиль {r + 1}"))
            manager_model.setItem(r, 1, QStandardItem("LOCAL"))
            manager_model.setItem(r, 2, QStandardItem("Активен"))
        manager_layout.addWidget(manager_table)

        manager_dock = QtAds.CDockWidget(self.dock_manager, "MANAGER")
        manager_dock.setObjectName("dock.manager")
        manager_dock.setWidget(manager_widget)
        manager_dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        self.dock_manager.addDockWidget(
            QtAds.RightDockWidgetArea, manager_dock, central_area
        )
        self.menuBar().addAction(manager_dock.toggleViewAction())

        # ===================================================================
        # Нижняя область: таблица данных (QTableView, растягивается на весь док)
        # ===================================================================
        data_table = QTableView()
        data_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        data_model = QStandardItemModel(5, 3)
        data_model.setHorizontalHeaderLabels(["id", "name", "source"])
        data_table.setModel(data_model)
        for r in range(5):
            data_model.setItem(r, 0, QStandardItem(str(r + 1)))
            data_model.setItem(r, 1, QStandardItem(f"запись {r + 1}"))
            data_model.setItem(r, 2, QStandardItem("LOCAL"))

        data_dock = QtAds.CDockWidget(self.dock_manager, "Data")
        data_dock.setObjectName("dock.data")
        data_dock.setWidget(data_table)
        data_dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
        )
        self.dock_manager.addDockWidget(
            QtAds.BottomDockWidgetArea, data_dock, central_area
        )
        self.menuBar().addAction(data_dock.toggleViewAction())

    # ------------------------------------------------------------------
    # Контекстное меню ПКМ на полотне графа
    # ------------------------------------------------------------------
    def _on_graph_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setTitle("Создать ноду")

        node_types = [
            ("IN", InNode),
            ("OUT", OutNode),
            ("TRANSFER", TransferNode),
        ]

        for title, node_class in node_types:
            action = QAction(title, self)
            action.triggered.connect(
                lambda _checked, cls=node_class: self._create_node_at(cls, pos)
            )
            menu.addAction(action)

        menu.exec(self._graph.widget.mapToGlobal(pos))

    def _create_node_at(self, node_class: type[BaseNode], pos: QPoint) -> None:
        """Создаёт ноду-заглушку в позиции курсора на полотне."""
        viewer = self._graph.viewer()
        graph_pos = viewer.mapToScene(pos)
        x = int(graph_pos.x())
        y = int(graph_pos.y())

        self._graph.create_node(
            node_class.type_,
            name=node_class.NODE_NAME,
            pos=(x, y),
            push_undo=True,
        )

    def closeEvent(self, event: QCloseEvent):
        self.dock_manager.deleteLater()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    app.exec()
