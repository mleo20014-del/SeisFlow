"""Изолированный воспроизводитель BUG-001 (QtAds, сегфолт при откреплении и закрытии холстов).

Каждый режим запускается отдельным процессом, чтобы состояние QtAds не влияло на следующий.
Результат печатается строкой RESULT (JSON). Код завершения: 0 — режим отработал, 139 — SIGSEGV.

Режимы:
  baseline    исходный сценарий: открепить холст 2, закрыть его, создать и открепить холст 3
  e1          processEvents + sendPostedEvents(DeferredDelete) между закрытием и новым откреплением
  e2          закрытие холста через QTimer.singleShot(0, ...) из обработчика closeRequested
  e3          без сильных ссылок на доки: доки берутся из менеджера по objectName
  e4          диагностика флагов содержимого и владельцев
  stress      200 циклов создать -> открепить -> закрыть в живом цикле событий
  area-close  закрытие области с двумя вкладками-холстами (DockWidgetForceCloseWithArea)

Запуск: uv run python scripts/ui_prototypes/bug001_repro.py <режим>
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import PySide6QtAds as QtAds
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

OUT_DIR = Path("/tmp/opencode/bug001")
STRESS_ITERATIONS = 200


class Harness:
    """Минимальная обвязка QtAds: менеджер доков и холсты-заглушки."""

    def __init__(
        self, app: QApplication, keep_refs: bool = True, defer_close: bool = False
    ) -> None:
        self.app = app
        self.keep_refs = keep_refs
        self.defer_close = defer_close
        self.counter = 0
        self.closed: list[int] = []
        self.window = QWidget()
        self.window.resize(1200, 800)
        QtAds.CDockManager.setConfigFlags(
            QtAds.CDockManager.eConfigFlag.OpaqueSplitterResize
            | QtAds.CDockManager.eConfigFlag.DockAreaHasUndockButton
            | QtAds.CDockManager.eConfigFlag.AllTabsHaveCloseButton
            | QtAds.CDockManager.eConfigFlag.MiddleMouseButtonClosesTab
            | QtAds.CDockManager.eConfigFlag.DisableStylesheet
        )
        self.manager = QtAds.CDockManager(self.window)
        layout = QVBoxLayout(self.window)
        layout.addWidget(self.manager)
        self.window.show()
        self.app.processEvents()
        # Только для режимов с сильными ссылками; в режиме e3 словарь пуст.
        self.docks: dict[int, QtAds.CDockWidget] = {}

    def create_canvas(self, title: str | None = None) -> QtAds.CDockWidget:
        """Создаёт док холста в центральной области."""
        self.counter += 1
        cid = self.counter
        dock = QtAds.CDockWidget(title or f"flow {cid}")
        dock.setObjectName(f"dock.canvas.{cid}")
        dock.setWidget(QLabel(f"canvas {cid}"))
        dock.setFeature(QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling, True)
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, True
        )
        dock.closeRequested.connect(lambda c=cid: self._on_close_requested(c))
        # destroyed передаёт удаляемый объект, поэтому cid фиксируем замыканием.
        dock.destroyed.connect(lambda _obj=None, c=cid: self.closed.append(c))
        self.manager.addDockWidget(QtAds.CenterDockWidgetArea, dock)
        if self.keep_refs:
            self.docks[cid] = dock
        self.app.processEvents()
        return dock

    def find_dock(self, cid: int) -> QtAds.CDockWidget | None:
        """Ищет док по objectName. Работает без хранения ссылок (режим e3)."""
        name = f"dock.canvas.{cid}"
        for dock in self.manager.dockWidgetsMap().values():
            if dock.objectName() == name:
                return dock
        return None

    def _on_close_requested(self, cid: int) -> None:
        """Обработчик крестика: закрывает док напрямую или отложенно (режим e2)."""
        if self.defer_close:
            self.close_later(cid)
            return
        self._close_now(cid)

    def close_later(self, cid: int) -> None:
        """Закрытие холста отложенно, вне текущего обработчика сигнала."""
        QTimer.singleShot(0, lambda: self._close_now(cid))

    def _close_now(self, cid: int) -> None:
        """Непосредственное закрытие дока."""
        dock = self.find_dock(cid)
        if dock is not None:
            dock.closeDockWidget()

    def floating_count(self) -> int:
        """Число плавающих контейнеров в менеджере."""
        return len(self.manager.floatingWidgets())


def mode_baseline(app: QApplication) -> dict:
    """Исходный падающий сценарий без обработки отложенных удалений."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating", f"floating={harness.floating_count()}"]
    harness._on_close_requested(2)
    steps.append("canvas2_closed")
    third = harness.create_canvas()
    steps.append("canvas3_created")
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_e1(app: QApplication) -> dict:
    """E1: принудительная обработка DeferredDelete перед новым откреплением."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating"]
    harness._on_close_requested(2)
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    steps.append("deferred_delete_processed")
    third = harness.create_canvas()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_e2(app: QApplication) -> dict:
    """E2: закрытие холста отложенно через QTimer.singleShot(0, ...)."""
    harness = Harness(app, defer_close=True)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating"]
    harness._on_close_requested(2)
    app.processEvents()
    steps.append("close_requested")
    third = harness.create_canvas()
    steps.append("canvas3_created")
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_e3(app: QApplication) -> dict:
    """E3: без сильных ссылок на доки, ссылки берутся из менеджера."""
    harness = Harness(app, keep_refs=False)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating"]
    harness._on_close_requested(2)
    app.processEvents()
    steps.append("canvas2_closed")
    third = harness.create_canvas()
    steps.append("canvas3_created")
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_e4(app: QApplication) -> dict:
    """E4: диагностика флагов содержимого дока и его владельцев."""
    harness = Harness(app)
    dock = harness.create_canvas()
    content = dock.widget()
    report = {
        "content_class": type(content).__name__,
        "content_parent": type(content.parentWidget()).__name__
        if content.parentWidget()
        else None,
        "dock_parent": type(dock.parentWidget()).__name__
        if dock.parentWidget()
        else None,
        "content_is_dock_child": content.parentWidget() is dock,
        "features": {
            "custom_close": bool(
                dock.features()
                & QtAds.CDockWidget.DockWidgetFeature.CustomCloseHandling
            ),
            "delete_on_close": bool(
                dock.features()
                & QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose
            ),
        },
    }
    report["wa_delete_on_close"] = bool(
        content.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    )
    return report


def mode_stress(app: QApplication) -> dict:
    """200 циклов создать -> открепить -> закрыть в живом цикле событий."""
    harness = Harness(app)
    state = {"iterations": 0, "done": False, "floating": 0}

    def step() -> None:
        """Один цикл: создать, открепить, закрыть. Следующий — через событие очереди."""
        if state["iterations"] >= STRESS_ITERATIONS:
            state["done"] = True
            return
        cid = harness.counter + 1
        dock = harness.create_canvas()
        dock.setFloating()
        harness._on_close_requested(cid)
        state["iterations"] += 1
        QTimer.singleShot(0, step)

    QTimer.singleShot(0, step)
    while not state["done"]:
        app.processEvents()
    return {
        "iterations": state["iterations"],
        "closed_count": len(harness.closed),
        "floating_left": harness.floating_count(),
    }


def mode_area_close(app: QApplication) -> dict:
    """Закрытие области с двумя вкладками-холстами."""
    harness = Harness(app)
    first = harness.create_canvas()
    second = harness.create_canvas("flow 2b")
    # Два дока в одной области: вторая вкладка.
    area = first.dockAreaWidget()
    harness.manager.addDockWidgetTabToArea(second, area)
    app.processEvents()
    for dock in (first, second):
        dock.setFeature(
            QtAds.CDockWidget.DockWidgetFeature.DockWidgetForceCloseWithArea, True
        )
    tabs_in_area = area.dockWidgetsCount()
    first.closeDockWidget()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    remaining = [d.objectName() for d in harness.manager.dockWidgetsMap().values()]
    return {
        "tabs_in_area": tabs_in_area,
        "remaining_after_close": remaining,
        "closed": harness.closed,
    }


def mode_float_only(app: QApplication) -> dict:
    """Только открепление, без закрытия: проверяем, достаточно ли плавающего контейнера."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    return {"floating": harness.floating_count(), "closed": harness.closed}


def mode_teardown_clean(app: QApplication) -> dict:
    """Сценарий как в baseline, но с явной очисткой объектов до разрушения приложения."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    harness._on_close_requested(2)
    app.processEvents()
    third = harness.create_canvas()
    third.setFloating()
    app.processEvents()
    # Явная очистка: закрыть окно, отпустить ссылки, обработать отложенные удаления.
    harness.docks.clear()
    harness.window.close()
    harness.window.deleteLater()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    import gc

    gc.collect()
    return {"closed": harness.closed, "cleaned": True}


def mode_teardown_delete(app: QApplication) -> dict:
    """Как teardown_clean, но окно удаляется через deleteLater без processEvents после."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    harness._on_close_requested(2)
    app.processEvents()
    third = harness.create_canvas()
    third.setFloating()
    app.processEvents()
    harness.docks.clear()
    harness.window.deleteLater()
    return {"closed": harness.closed, "cleaned": True}


def mode_unfloat_close(app: QApplication) -> dict:
    """Перед закрытием возвращаем откреплённый холст в док-область (вариант B)."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating"]
    target_area = harness.find_dock(1).dockAreaWidget()
    harness.manager.addDockWidgetTabToArea(second, target_area)
    app.processEvents()
    steps.append(f"canvas2_unfloated={not second.isFloating()}")
    harness._on_close_requested(2)
    app.processEvents()
    steps.append("canvas2_closed")
    third = harness.create_canvas()
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_hide_floating(app: QApplication) -> dict:
    """Закрываем откреплённый холст без удаления (снимаем DeleteOnClose перед закрытием)."""
    harness = Harness(app)
    harness.create_canvas()
    second = harness.create_canvas()
    second.setFloating()
    app.processEvents()
    steps = ["canvas2_floating"]
    second.setFeature(
        QtAds.CDockWidget.DockWidgetFeature.DockWidgetDeleteOnClose, False
    )
    harness._on_close_requested(2)
    app.processEvents()
    steps.append("canvas2_closed_without_delete")
    third = harness.create_canvas()
    third.setFloating()
    steps.append("canvas3_floating")
    app.processEvents()
    return {"steps": steps, "closed": harness.closed}


def mode_stress_pool(app: QApplication) -> dict:
    """Стресс пула: 200 циклов создать -> открепить -> вернуть в область -> скрыть -> переиспользовать."""
    harness = Harness(app)
    pool: list[QtAds.CDockWidget] = []
    state = {"iterations": 0, "done": False, "reused": 0, "error": None}
    # Домашний холст: остаётся на месте и служит целевой областью для возврата холстов.
    home = harness.create_canvas("home")
    home_area = home.dockAreaWidget()

    def step() -> None:
        """Один цикл пула. Следующий шаг — из очереди событий."""
        if state["iterations"] >= STRESS_ITERATIONS:
            state["done"] = True
            return
        try:
            if pool:
                dock = pool.pop()
                harness.counter += 1
                dock.setObjectName(f"dock.canvas.{harness.counter}")
                dock.setVisible(True)
                state["reused"] += 1
            else:
                dock = harness.create_canvas()
            dock.setFloating()
            app.processEvents()
            # Закрытие холста: возврат в док-область и скрытие, без удаления дока.
            harness.manager.addDockWidgetTabToArea(dock, home_area)
            app.processEvents()
            dock.setVisible(False)
            app.processEvents()
            pool.append(dock)
        except Exception as exc:  # noqa: BLE001 — диагностика фиксирует любую ошибку
            state["error"] = repr(exc)
            state["done"] = True
            return
        state["iterations"] += 1
        QTimer.singleShot(0, step)

    QTimer.singleShot(0, step)
    deadline = time.monotonic() + 90.0
    while not state["done"] and time.monotonic() < deadline:
        app.processEvents()
    return {
        "iterations": state["iterations"],
        "reused": state["reused"],
        "pool_size": len(pool),
        "floating_left": harness.floating_count(),
        "error": state["error"],
        "timed_out": not state["done"],
    }


MODES = {
    "stress-pool": mode_stress_pool,
    "unfloat-close": mode_unfloat_close,
    "hide-floating": mode_hide_floating,
    "float-only": mode_float_only,
    "teardown-clean": mode_teardown_clean,
    "teardown-delete": mode_teardown_delete,
    "baseline": mode_baseline,
    "e1": mode_e1,
    "e2": mode_e2,
    "e3": mode_e3,
    "e4": mode_e4,
    "stress": mode_stress,
    "area-close": mode_area_close,
}


def main() -> int:
    """Запускает выбранный режим и печатает результат строкой RESULT."""
    if len(sys.argv) < 2 or sys.argv[1] not in MODES:
        print("RESULT " + json.dumps({"error": "unknown mode", "modes": sorted(MODES)}))
        return 2
    mode = sys.argv[1]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    result = MODES[mode](app)
    (OUT_DIR / f"{mode}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("RESULT " + json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
