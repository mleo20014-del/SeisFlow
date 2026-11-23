"""Тесты главного окна, раскладки доков, темы и слияния токенов (offscreen)."""

from __future__ import annotations

import json

import PySide6QtAds as QtAds
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication
from ui.shape.main_window import MainWindow

from ui.theme.seisflow_style import SeisFlowStyle
from ui.theme.theme_manager import ThemeManager, merge_tokens


def _build(app: QApplication) -> tuple[MainWindow, ThemeManager]:
    """Создаёт тему, стиль и главное окно как в app_bootstrap."""
    theme = ThemeManager()
    app.setStyle(SeisFlowStyle(theme))
    app.setPalette(theme.palette())
    window = MainWindow(theme)
    window.show()
    app.processEvents()
    return window, theme


def _docks(window: MainWindow) -> dict[str, QtAds.CDockWidget]:
    """Доки главного окна по objectName."""
    return {d.objectName(): d for d in window.findChildren(QtAds.CDockWidget)}


def test_main_window_has_fixed_and_canvas_docks() -> None:
    """Фиксированные доки и холст flow 1 создаются по умолчанию."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    names = set(_docks(window))
    assert {"dock.data", "dock.manager", "dock.ai", "dock.canvas.1"} <= names
    window.close()


def test_data_tabs_are_fixed() -> None:
    """Вкладки панели Data нельзя закрыть или переставить."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    widget = _docks(window)["dock.data"].widget()
    assert widget.count() == 5
    assert not widget.tabsClosable()
    assert not widget.isMovable()
    window.close()


def test_new_canvas_increments_counter() -> None:
    """Меню File → New flow создаёт холст с новым номером."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    window.new_canvas()
    app.processEvents()
    assert "dock.canvas.2" in _docks(window)
    window.close()


def test_layout_follows_sketch() -> None:
    """AI под MANAGER, Data под холстом, колонки разделены вертикальной линией."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    docks = _docks(window)

    def origin(dock: QtAds.CDockWidget) -> tuple[int, int]:
        """Глобальная координата левого верхнего угла содержимого дока."""
        widget = dock.widget()
        point = widget.mapToGlobal(widget.rect().topLeft())
        return point.x(), point.y()

    canvas = origin(docks["dock.canvas.1"])
    manager = origin(docks["dock.manager"])
    ai = origin(docks["dock.ai"])
    data = origin(docks["dock.data"])

    # Правая колонка: MANAGER и AI выровнены по X, AI ниже.
    assert ai[0] == manager[0]
    assert ai[1] > manager[1]
    # Левая колонка: Data под холстом.
    assert data[0] == canvas[0]
    assert data[1] > canvas[1]
    # Вертикальная линия одна: правая колонка правее левой.
    assert manager[0] > canvas[0]
    window.close()


def test_right_column_ratio_is_sixty_forty() -> None:
    """Правая колонка делится в пропорции токена: MANAGER сверху, AI снизу."""
    app = QApplication.instance() or QApplication([])
    window, theme = _build(app)
    docks = _docks(window)
    manager_height = docks["dock.manager"].widget().height()
    ai_height = docks["dock.ai"].widget().height()
    ratio = manager_height / (manager_height + ai_height)
    expected = float(theme.value("rightColumnManagerRatio"))
    assert abs(ratio - expected) < 0.06
    window.close()


def test_closing_canvas_hides_it_and_keeps_dock_alive() -> None:
    """Закрытие холста скрывает док, но не удаляет его (BUG-001)."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    actions = window._actions
    host = window._host
    spec = actions.create()
    app.processEvents()
    dock = host.docks[spec.cid]
    assert dock.isVisible()

    actions.close(spec.cid)
    app.processEvents()

    assert spec.cid not in host.docks
    assert not dock.isVisible()
    assert "dock.canvas.2" in _docks(window)
    window.close()


def test_reused_canvas_gets_new_id_and_object_name() -> None:
    """Холст из пула получает новый id, имя и objectName."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    actions = window._actions
    host = window._host

    first = actions.create()
    actions.close(first.cid)
    app.processEvents()

    second = actions.create()
    app.processEvents()

    assert second.cid != first.cid
    assert host.docks[second.cid].objectName() == f"dock.canvas.{second.cid}"
    window.close()


def test_canvas_rename_rejects_empty_and_duplicate() -> None:
    """Пустое имя и дубликат отклоняются, objectName не меняется."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    actions = window._actions

    ok, _ = actions.rename(1, "seis-main")
    assert ok
    assert window._host.docks[1].objectName() == "dock.canvas.1"

    assert actions.rename(1, "   ") == (False, "empty name")
    window.new_canvas()
    app.processEvents()
    assert actions.rename(2, "seis-main") == (False, "duplicate name")
    window.close()


def test_spacers_use_palette_not_qss() -> None:
    """Спейсеры QtAds заливаются цветом панели через палитру (BUG-002)."""
    app = QApplication.instance() or QApplication([])
    window, theme = _build(app)
    spacers = window.find_spacers()
    assert spacers
    expected = theme.color("panelBackground")
    for spacer in spacers:
        assert spacer.autoFillBackground()
        assert spacer.palette().color(QPalette.ColorRole.Window) == expected
    window.close()


def test_theme_switch_changes_palette_and_emits() -> None:
    """Переключение темы меняет палитру и испускает themeChanged."""
    app = QApplication.instance() or QApplication([])
    _, theme = _build(app)
    received: list[str] = []
    theme.themeChanged.connect(received.append)
    role = QPalette.ColorRole.Window
    before = app.palette().color(role).name()
    theme.set_theme("light")
    after = app.palette().color(role).name()
    assert received == ["light"]
    assert before != after


def test_merge_tokens_user_wins() -> None:
    """Пользовательский токен выигрывает, остальные берутся по умолчанию."""
    defaults = {
        "themes": {"dark": {"accent": "#007ACC"}},
        "common": {"separatorWidth": 3},
    }
    user = {
        "themes": {"dark": {"accent": "#FF0000"}},
        "common": {"separatorWidth": 5},
    }
    merged = merge_tokens(defaults, user)
    assert merged["themes"]["dark"]["accent"] == "#FF0000"
    assert merged["common"]["separatorWidth"] == 5


def test_merge_tokens_empty_user_keeps_defaults() -> None:
    """Без пользовательского файла значения по умолчанию не меняются."""
    defaults = {
        "themes": {"dark": {"accent": "#007ACC"}},
        "common": {"radius": 4},
    }
    assert merge_tokens(defaults, {}) == {
        "themes": {"dark": {"accent": "#007ACC"}},
        "common": {"radius": 4},
    }
    assert json.dumps(merge_tokens(defaults, {}))
