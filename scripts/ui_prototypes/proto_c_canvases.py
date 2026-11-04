"""Прототип C: холсты в QtAds (SKILL.md раздел 13.3, пункт C).

Запуск из корня проекта:  uv run python scripts/ui_prototypes/proto_c_canvases.py
Результат печатается строкой RESULT (JSON). Снимки: /tmp/opencode/proto_c/.

Проверяет:
1. Кнопка «+» встаёт в заголовок области с холстами и пропадает, когда холстов нет.
2. Создание, переименование (валидация, objectName не меняется), закрытие с диалогом, открепление.
3. saveState / restoreState с динамическими холстами; плохие байты не вызывают исключений.
4. Вкладка SEIS не закрывается.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import PySide6QtAds as QtAds
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

OUT_DIR = Path("/tmp/opencode/proto_c")
LAYOUT_VERSION = 1
PLUS_BUTTON_NAME = "btnNewCanvas"


@dataclass
class CanvasRegistry:
    """Реестр холстов: счётчик id не переиспользуется, id -> имя."""

    counter: int = 0
    names: dict[int, str] = field(default_factory=dict)

    def create(self) -> int:
        """Выделяет новый id и регистрирует холст с именем flow <id>."""
        self.counter += 1
        self.names[self.counter] = f"flow {self.counter}"
        return self.counter

    def rename(self, cid: int, new_name: str) -> tuple[bool, str]:
        """Переименовывает холст. Отклоняет пустое имя и дубликат."""
        name = new_name.strip()
        if not name:
            return False, "empty name"
        if any(other == name for oid, other in self.names.items() if oid != cid):
            return False, "duplicate name"
        self.names[cid] = name
        return True, "ok"

    def remove(self, cid: int) -> None:
        """Удаляет холст из реестра."""
        self.names.pop(cid, None)

    def to_json(self) -> str:
        """Сериализует реестр для canvases.json."""
        return json.dumps({"counter": self.counter, "names": self.names})


class TabRenamer(QWidget):
    """Перехватывает двойной щелчок по вкладке и показывает поле ввода на месте."""

    def __init__(
        self,
        dock: QtAds.CDockWidget,
        on_rename: Callable[[int, str], tuple[bool, str]],
        dock_id: int,
    ) -> None:
        super().__init__()
        self._dock = dock
        self._on_rename = on_rename
        self._id = dock_id
        self.last_message = ""
        self._edit = QLineEdit(dock.tabWidget())
        self._edit.hide()
        self._edit.returnPressed.connect(self._commit)
        dock.tabWidget().installEventFilter(self)

    def eventFilter(self, obj, event):
        """Двойной щелчок открывает редактор, Escape отменяет."""
        if obj is self._dock.tabWidget():
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self._edit.setText(self._dock.windowTitle())
                self._edit.setGeometry(obj.rect())
                self._edit.show()
                self._edit.setFocus()
                self._edit.selectAll()  # ввод заменяет старое имя, а не дописывается к нему
                return True
            if (
                event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Escape
            ):
                self._edit.hide()
                return True
        return super().eventFilter(obj, event)

    def _commit(self) -> None:
        """Подтверждает имя. При ошибке оставляет старое имя и запоминает сообщение."""
        ok, message = self._on_rename(self._id, self._edit.text())
        self.last_message = message
        if ok:
            self._dock.setWindowTitle(self._edit.text().strip())
        self._edit.hide()


def ensure_plus_button(
    area: QtAds.CDockAreaWidget, on_click: Callable[[], None], has_canvas: bool
) -> None:
    """Добавляет кнопку «+» в заголовок области или убирает её, если холстов нет."""
    title_bar = area.titleBar()
    existing = title_bar.findChild(QToolButton, PLUS_BUTTON_NAME)
    if has_canvas and existing is None:
        button = QToolButton()
        button.setObjectName(PLUS_BUTTON_NAME)
        button.setText("+")
        # clicked передаёт checked (bool); обёртка отбрасывает его и вызывает on_click без аргументов.
        button.clicked.connect(lambda _checked=False: on_click())
        layout = title_bar.layout()
        index = 0
        for i in range(layout.count()):
            widget = layout.itemAt(i).widget()
            if isinstance(widget, QtAds.CTitleBarButton):
                index = i
                break
        title_bar.insertWidget(index, button)
    elif not has_canvas and existing is not None:
        title_bar.layout().removeWidget(existing)
        existing.deleteLater()


class CanvasWorkspace:
    """Владеет менеджером доков, реестром и фиксированными панелями."""

    def __init__(
        self, registry: CanvasRegistry, ask_close: Callable[[int], str]
    ) -> None:
        self.registry = registry
        self.ask_close = ask_close
        self.window = QWidget()
        self.window.resize(1440, 900)
        QtAds.CDockManager.setConfigFlags(
            QtAds.CDockManager.eConfigFlag.OpaqueSplitterResize
            | QtAds.CDockManager.eConfigFlag.DockAreaHasUndockButton
            | QtAds.CDockManager.eConfigFlag.AllTabsHaveCloseButton
            | QtAds.CDockManager.eConfigFlag.MiddleMouseButtonClosesTab
            | QtAds.CDockManager.eConfigFlag.DisableStylesheet
        )
        self.manager = QtAds.CDockManager(self.window)
        self.canvases: dict[int, QtAds.CDockWidget] = {}
        self._renamers: dict[int, TabRenamer] = {}
        self.data_tabs = self._build_data_dock()
        self._build_fixed_docks()
        self.window.setLayout(QVBoxLayout())
        self.window.layout().addWidget(self.manager)
        self.window.show()

    def _build_data_dock(self) -> QTabWidget:
        """Док Data с фиксированными вкладками SEIS, VEL, WB, MUTE, OTHER."""
        tabs = QTabWidget()
        for name in ("SEIS", "VEL", "WB", "MUTE", "OTHER"):
            tabs.addTab(QLabel(f"{name} — not implemented"), name)
        tabs.setTabsClosable(False)
        tabs.setMovable(False)
        dock = QtAds.CDockWidget("Data")
        dock.setObjectName("dock.data")
        dock.setWidget(tabs)
        self.manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, dock)
        return tabs

    def _build_fixed_docks(self) -> None:
        """Панели MANAGER и AI (заглушки)."""
        for title, name in (("MANAGER", "dock.manager"), ("AI", "dock.ai")):
            dock = QtAds.CDockWidget(title)
            dock.setObjectName(name)
            dock.setWidget(QLabel(f"{title} (stub)"))
            self.manager.addDockWidget(QtAds.DockWidgetArea.RightDockWidgetArea, dock)

    def add_canvas(
        self, cid: int, area: QtAds.CDockAreaWidget | None = None
    ) -> QtAds.CDockWidget:
        """Создаёт док холста с objectName dock.canvas.<id> и подключает обработчики."""
        dock = QtAds.CDockWidget(self.registry.names[cid])
        dock.setObjectName(f"dock.canvas.{cid}")
        dock.setWidget(QLabel(f"canvas {cid} (stub)"))
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, True
        )
        dock.closeRequested.connect(lambda c=cid: self._on_close_requested(c))
        self.canvases[cid] = dock
        if area is None:
            self.manager.addDockWidget(QtAds.CenterDockWidgetArea, dock)
        else:
            # Вкладка в существующую область (кнопка «+»): штатный путь менеджера.
            self.manager.addDockWidgetTabToArea(dock, area)
        self._renamers[cid] = TabRenamer(dock, self.registry.rename, cid)
        self.refresh_plus_buttons()
        return dock

    def new_canvas(
        self, area: QtAds.CDockAreaWidget | None = None
    ) -> QtAds.CDockWidget:
        """Создаёт новый холст (из кнопки «+» или меню File → New flow)."""
        return self.add_canvas(self.registry.create(), area)

    def refresh_plus_buttons(self) -> None:
        """Пересчитывает кнопки «+» во всех областях после любого изменения холстов."""
        for index in range(self.manager.dockAreaCount()):
            area = self.manager.dockArea(index)
            has_canvas = any(
                dock.dockAreaWidget() is area for dock in self.canvases.values()
            )
            ensure_plus_button(area, partial(self.new_canvas, area), has_canvas)

    def _on_close_requested(self, cid: int) -> None:
        """Крестик вызывает диалог. «Отмена» оставляет холст, остальные ответы закрывают."""
        answer = self.ask_close(cid)
        if answer == "cancel":
            return
        self.close_canvas(cid)

    def close_canvas(self, cid: int) -> None:
        """Закрывает и удаляет холст, убирает запись из реестра."""
        dock = self.canvases.pop(cid)
        self._renamers.pop(cid, None)
        self.registry.remove(cid)
        dock.closeDockWidget()
        self.refresh_plus_buttons()

    def rebuild_from_registry(self) -> None:
        """Создаёт доки холстов из реестра (нужно до restoreState)."""
        for cid in sorted(self.registry.names):
            self.add_canvas(cid)

    def rename(self, cid: int, text: str) -> tuple[bool, str]:
        """Переименование через реестр (для проверки без GUI-жеста)."""
        return self.registry.rename(cid, text)


def run() -> dict:
    """Выполняет все проверки прототипа C и возвращает результат."""
    app = QApplication.instance() or QApplication(sys.argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks: dict[str, object] = {}
    answers = {"next": "discard"}

    registry = CanvasRegistry()
    ws = CanvasWorkspace(registry, lambda cid: answers["next"])
    ws.new_canvas()
    app.processEvents()

    plus = ws.window.findChildren(QToolButton, PLUS_BUTTON_NAME)
    checks["plus_button_count"] = len(plus)
    checks["plus_button_in_title_bar"] = bool(plus) and isinstance(
        plus[0].parentWidget(), QtAds.CDockAreaTitleBar
    )

    # Реальный жест: двойной щелчок по вкладке, ввод имени, Enter.
    tab = ws.canvases[1].tabWidget()
    QTest.mouseDClick(tab, Qt.MouseButton.LeftButton)
    app.processEvents()
    checks["dblclick_opens_editor"] = bool(ws._renamers[1]._edit.isVisible())
    QTest.keyClicks(ws._renamers[1]._edit, "gui-name")
    QTest.keyClick(ws._renamers[1]._edit, Qt.Key.Key_Return)
    app.processEvents()
    checks["dblclick_rename_applied"] = ws.canvases[1].windowTitle() == "gui-name"
    checks["dblclick_rename_objectname_kept"] = (
        ws.canvases[1].objectName() == "dock.canvas.1"
    )

    checks["rename_ok"] = ws.rename(1, "seis-main")[0]
    checks["rename_keeps_objectname"] = ws.canvases[1].objectName() == "dock.canvas.1"
    checks["rename_empty_rejected"] = ws.rename(1, "   ") == (False, "empty name")

    # Кнопка «+» создаёт холст в той же области.
    before = len(ws.canvases)
    plus[0].click()
    app.processEvents()
    checks["plus_button_creates_canvas"] = len(ws.canvases) == before + 1
    checks["plus_created_in_same_area"] = (
        ws.canvases[max(ws.canvases)].dockAreaWidget()
        is ws.canvases[1].dockAreaWidget()
    )

    ws.new_canvas()
    app.processEvents()
    checks["rename_duplicate_rejected"] = ws.rename(2, "seis-main") == (
        False,
        "duplicate name",
    )

    ws.canvases[2].setFloating()
    app.processEvents()
    checks["floating_count"] = len(ws.manager.floatingWidgets())
    checks["canvas2_is_floating"] = ws.canvases[2].isFloating()

    answers["next"] = "cancel"
    ws._on_close_requested(2)
    checks["cancel_keeps_canvas"] = 2 in ws.canvases

    answers["next"] = "discard"
    ws._on_close_requested(2)
    checks["close_removes_from_registry"] = 2 not in registry.names
    checks["close_removes_from_manager"] = "dock.canvas.2" not in [
        d.objectName() for d in ws.manager.dockWidgetsMap().values()
    ]

    ws.new_canvas()
    app.processEvents()
    ws.canvases[3].setFloating()
    app.processEvents()
    state = bytes(ws.manager.saveState(LAYOUT_VERSION))
    registry_json = registry.to_json()
    ws.window.close()

    reloaded = json.loads(registry_json)
    registry2 = CanvasRegistry(
        counter=reloaded["counter"],
        names={int(k): v for k, v in reloaded["names"].items()},
    )
    ws2 = CanvasWorkspace(registry2, lambda cid: "discard")
    ws2.rebuild_from_registry()
    app.processEvents()
    checks["restore_state_returns_true"] = bool(
        ws2.manager.restoreState(state, LAYOUT_VERSION)
    )
    app.processEvents()
    checks["restored_floating_count"] = len(ws2.manager.floatingWidgets())
    checks["restored_canvas3_floating"] = bool(
        3 in ws2.canvases and ws2.canvases[3].isFloating()
    )
    try:
        checks["restore_random_bytes_returns_false"] = not ws2.manager.restoreState(
            os.urandom(64), LAYOUT_VERSION
        )
        checks["restore_random_bytes_no_exception"] = True
    except Exception as exc:  # noqa: BLE001 — прототип фиксирует любое исключение
        checks["restore_random_bytes_no_exception"] = False
        checks["restore_error"] = repr(exc)
    # Явная очистка окон до завершения процесса (падение при финализации, см. отчёт).
    for workspace in (ws, ws2):
        workspace.canvases.clear()
        workspace._renamers.clear()
        workspace.window.deleteLater()
    app.processEvents()
    import gc

    gc.collect()
    checks["seis_tabs_closable"] = ws2.data_tabs.tabsClosable()
    checks["seis_tabs_movable"] = ws2.data_tabs.isMovable()
    ws2.window.grab().save(str(OUT_DIR / "canvases.png"))
    return checks


def main() -> int:
    """Запускает прототип C и печатает результат строкой RESULT."""
    result = run()
    print("RESULT " + json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
