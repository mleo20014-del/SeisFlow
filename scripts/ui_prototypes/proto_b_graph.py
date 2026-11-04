"""Прототип B: NodeGraphQt (SKILL.md раздел 13.3, пункт B).

Режимы запуска (из корня проекта):
  uv run python scripts/ui_prototypes/proto_b_graph.py theme
  uv run python scripts/ui_prototypes/proto_b_graph.py perf --nodes 200
  uv run python scripts/ui_prototypes/proto_b_graph.py task
  uv run python scripts/ui_prototypes/proto_b_graph.py resize
  uv run python scripts/ui_prototypes/proto_b_graph.py scale   (сам запускает 1.0/1.5/2.0)

Все результаты печатаются JSON-строкой с префиксом RESULT. Снимки: /tmp/opencode/proto_b/.
Замеры в offscreen-режиме ОРИЕНТИРОВОЧНЫЕ: реального вывода на экран нет.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import QElapsedTimer, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QSplitter, QWidget

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(ROOT / "ui")
)  # пакет форка лежит в ui/NodeGraphQt, импорт как NodeGraphQt

import NodeGraphQt as NGQ
from NodeGraphQt.nodes.base_node import BaseNode

TOKENS = json.loads(
    (ROOT / "settings" / "ui" / "tokens.json").read_text(encoding="utf-8")
)
OUT_DIR = Path("/tmp/opencode/proto_b")


def rgb(hex_color: str) -> tuple[int, int, int]:
    """Переводит #RRGGBB в кортеж целых (r, g, b)."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


class ProtoNode(BaseNode):
    """Нода с одним входом и одним выходом, чтобы проверить порты и связи."""

    __identifier__ = "proto"
    NODE_NAME = "proto node"

    def __init__(self) -> None:
        super().__init__()
        self.add_input("in")
        self.add_output("out")


def apply_theme(graph: NGQ.NodeGraph, theme_name: str) -> None:
    """Применяет токены темы к фону, сетке, узлам и связям графа."""
    theme = TOKENS["themes"][theme_name]
    graph.set_background_color(*rgb(theme["editorBackground"]))
    graph.set_grid_color(*rgb(theme["border"]))
    for node in graph.all_nodes():
        node.set_color(*rgb(theme["panelBackground"]))
        node.view.text_color = (*rgb(theme["textPrimary"]), 255)
        node.view.border_color = (*rgb(theme["border"]), 255)
    for pipe in graph.viewer().all_pipes():
        pipe.set_pipe_styling((*rgb(theme["accent"]), 255), width=2, style=0)


def build_graph(count: int) -> tuple[NGQ.NodeGraph, list]:
    """Создаёт граф с count нодами и цепочкой связей между соседними нодами."""
    graph = NGQ.NodeGraph()
    graph.register_node(ProtoNode)
    nodes = []
    columns = max(1, int(count**0.5))
    for i in range(count):
        node = graph.create_node(
            ProtoNode.type_,
            name=f"n{i}",
            pos=((i % columns) * 220, (i // columns) * 140),
        )
        nodes.append(node)
    for a, b in itertools.pairwise(nodes):
        a.set_output(0, b.input_ports()[0])
    return graph, nodes


def make_window(graph: NGQ.NodeGraph) -> QWidget:
    """Корневой виджет с граф-виджетом и боковой панелью в QSplitter (без setCentralWidget)."""
    from PySide6.QtWidgets import QHBoxLayout, QLabel

    root = QWidget()
    root.resize(1200, 800)
    splitter = QSplitter(Qt.Orientation.Horizontal)
    splitter.addWidget(graph.widget)
    splitter.addWidget(QLabel("side"))
    layout = QHBoxLayout(root)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(splitter)
    root.show()
    return root


def run_theme() -> dict:
    """Тема переключается без перезапуска; цвета узлов и связей меняются."""
    app = QApplication.instance() or QApplication(sys.argv)
    graph, nodes = build_graph(20)
    window = make_window(graph)
    apply_theme(graph, "dark")
    app.processEvents()
    graph.widget.grab().save(str(OUT_DIR / "graph-dark.png"))
    dark_node = nodes[0].color()
    apply_theme(graph, "light")
    app.processEvents()
    graph.widget.grab().save(str(OUT_DIR / "graph-light.png"))
    light_node = nodes[0].color()
    window.close()
    return {
        "node_color_dark": list(dark_node),
        "node_color_light": list(light_node),
        "node_color_changed": dark_node != light_node,
    }


def run_perf(count: int, frames: int = 60) -> dict:
    """Замер времени кадра при панорамировании и масштабировании (ориентировочно)."""
    app = QApplication.instance() or QApplication(sys.argv)
    graph, _nodes = build_graph(count)
    window = make_window(graph)
    apply_theme(graph, "dark")
    viewer = graph.viewer()
    app.processEvents()
    viewer.fitInView(viewer.scene().itemsBoundingRect())
    app.processEvents()

    frame_ms: list[float] = []
    timer = QElapsedTimer()
    for i in range(frames):
        timer.start()
        if i % 2 == 0:
            viewer.set_zoom(0.4 if i % 4 == 0 else -0.4)  # масштабирование
        else:
            viewer.centerOn(
                viewer.mapToScene(40 + (i * 13) % 300, 40 + (i * 7) % 200)
            )  # панорама
        viewer.viewport().repaint()
        app.processEvents()
        frame_ms.append(timer.nsecsElapsed() / 1e6)
    window.close()
    return {
        "nodes": count,
        "edges": max(0, count - 1),
        "frames": frames,
        "avg_ms": round(float(np.mean(frame_ms)), 2),
        "worst_ms": round(float(np.max(frame_ms)), 2),
        "p95_ms": round(float(np.percentile(frame_ms, 95)), 2),
        "note": "offscreen, ориентировочно",
    }


class _Task(QThread):
    """Фоновая задача: numpy-нагрузка около 2 секунд в отдельном потоке (QThread.run)."""

    done = Signal()

    def run(self) -> None:
        """Выполняет вычисления, пока не пройдёт около 2 секунд."""
        start = time.perf_counter()
        data = np.random.default_rng(0).random(4_000_000)
        while time.perf_counter() - start < 2.0:
            np.sort(data)
        self.done.emit()


def run_task() -> dict:
    """Фоновая задача 2 с не замораживает окно: максимальный разрыв между тиками таймера."""
    app = QApplication.instance() or QApplication(sys.argv)
    graph, _ = build_graph(200)
    window = make_window(graph)
    ticks: list[float] = []
    clock = QElapsedTimer()
    clock.start()
    timer = QTimer()
    timer.setInterval(16)
    timer.timeout.connect(lambda: ticks.append(clock.nsecsElapsed() / 1e6))
    timer.start()

    task = _Task()
    finished = {"flag": False}
    task.done.connect(lambda: finished.update(flag=True))
    task.start()
    while not finished["flag"]:
        app.processEvents()
    task.wait()
    timer.stop()
    window.close()
    gaps = np.diff(ticks) if len(ticks) > 1 else np.array([0.0])
    return {
        "ticks": len(ticks),
        "max_gap_ms": round(float(gaps.max()), 2),
        "avg_gap_ms": round(float(gaps.mean()), 2),
        "note": "блокировка GUI = max_gap_ms; норма ~16 мс",
    }


def run_resize() -> dict:
    """Изменение размера окна и сплиттера не вызывает исключений; граф перестраивает вид."""
    app = QApplication.instance() or QApplication(sys.argv)
    graph, _ = build_graph(200)
    window = make_window(graph)
    errors: list[str] = []
    for w, h in ((800, 600), (1920, 1080), (640, 480), (1440, 900)):
        try:
            window.resize(w, h)
            app.processEvents()
            graph.viewer().fitInView(graph.viewer().scene().itemsBoundingRect())
            app.processEvents()
        except Exception as exc:  # noqa: BLE001 — прототип фиксирует любую ошибку
            errors.append(f"{w}x{h}: {exc!r}")
    window.close()
    return {"errors": errors, "passed": not errors}


def run_scale_once() -> dict:
    """Один процесс: отчёт о devicePixelRatio и размере виджета графа при текущем QT_SCALE_FACTOR."""
    app = QApplication.instance() or QApplication(sys.argv)
    graph, _ = build_graph(20)
    window = make_window(graph)
    app.processEvents()
    widget = graph.widget
    image = widget.grab()
    image.save(str(OUT_DIR / f"scale-{os.environ.get('QT_SCALE_FACTOR', '1')}.png"))
    result = {
        "scale_env": os.environ.get("QT_SCALE_FACTOR", "unset"),
        "device_pixel_ratio": widget.devicePixelRatioF(),
        "logical_size": [widget.width(), widget.height()],
        "physical_size": [image.width(), image.height()],
        "screen_dpr": app.primaryScreen().devicePixelRatio(),
    }
    window.close()
    return result


def run_scale() -> dict:
    """Запускает run_scale_once в отдельных процессах для 1.0, 1.5 и 2.0."""
    out = []
    for factor in ("1.0", "1.5", "2.0"):
        env = {**os.environ, "QT_SCALE_FACTOR": factor}
        proc = subprocess.run(
            [sys.executable, __file__, "scale-once"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        line = next(
            (ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None
        )
        out.append(
            json.loads(line[len("RESULT ") :])
            if line
            else {"scale_env": factor, "error": proc.stderr[-400:]}
        )
    return {"runs": out}


def main() -> int:
    """Разбирает режим и печатает результат строкой RESULT."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=["theme", "perf", "task", "resize", "scale", "scale-once"]
    )
    parser.add_argument("--nodes", type=int, default=200)
    args = parser.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.mode == "scale":
        result = run_scale()
    elif args.mode == "scale-once":
        result = run_scale_once()
    elif args.mode == "perf":
        QApplication.instance() or QApplication(sys.argv)
        result = run_perf(args.nodes)
    else:
        QApplication.instance() or QApplication(sys.argv)
        result = {"theme": run_theme, "task": run_task, "resize": run_resize}[
            args.mode
        ]()
    print("RESULT " + json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
