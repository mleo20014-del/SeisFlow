"""Тесты панелей MANAGER/AI/SQLite, кнопки «+» и меню Panels (offscreen)."""

from __future__ import annotations

import PySide6QtAds as QtAds
from PySide6.QtWidgets import QApplication, QToolButton

from ui.shape.main_window import MainWindow
from ui.shape.plus_button import PLUS_OBJECT_NAME
from ui.theme.seismic_style import SeismicStyle
from ui.theme.theme_manager import ThemeManager


def _build(app: QApplication) -> tuple[MainWindow, ThemeManager]:
    """Создаёт тему, стиль и главное окно как в app_bootstrap."""
    theme = ThemeManager()
    app.setStyle(SeismicStyle(theme))
    app.setPalette(theme.palette())
    window = MainWindow(theme)
    window.show()
    app.processEvents()
    return window, theme


def _docks(window: MainWindow) -> dict[str, QtAds.CDockWidget]:
    """Доки главного окна по objectName."""
    return {d.objectName(): d for d in window.findChildren(QtAds.CDockWidget)}


def test_default_panels_exist() -> None:
    """Стартовые MANAGER и AI создаются как панели и попадают в меню Panels."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    names = set(_docks(window))
    assert {"dock.manager", "dock.ai"} <= names
    titles = {title for title, _ in window._panels.toggle_actions()}
    assert {"MANAGER", "AI"} <= titles
    window.close()


def test_plus_button_installed_in_every_area() -> None:
    """В заголовке каждой док-области есть кнопка «+»."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    bars = window._manager.findChildren(QtAds.CDockAreaTitleBar)
    assert bars
    for bar in bars:
        assert bar.findChild(QToolButton, PLUS_OBJECT_NAME) is not None
    window.close()


def test_new_panel_is_created_in_area() -> None:
    """Кнопка «+» создаёт новую панель выбранного типа в своей области."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    area = window._host.home_area
    window._create_panel("SQLite", area)
    app.processEvents()
    names = set(_docks(window))
    assert "dock.panel.sqlite.1" in names
    assert window._panels.panels["dock.panel.sqlite.1"].dockAreaWidget() is area
    window.close()


def test_multiple_instances_get_numbered_titles() -> None:
    """Несколько экземпляров одного типа получают номера в заголовке."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    area = window._host.home_area
    window._create_panel("SQLite", area)
    window._create_panel("SQLite", area)
    app.processEvents()
    titles = [title for title, _ in window._panels.toggle_actions()]
    assert "SQLite" in titles
    assert "SQLite 2" in titles
    assert len(window._panels.panels) == 5
    window.close()


def test_panels_menu_lists_panels_with_checkboxes() -> None:
    """Меню Panels содержит проверяемые пункты панелей и подменю создания."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    window._fill_panels_menu()
    menu = window._panels_menu
    actions = menu.actions()
    checkable = [a for a in actions if a.isCheckable()]
    assert len(checkable) == len(window._panels.panels)
    assert any(a.menu() is not None for a in actions)
    window.close()


def test_panel_checkbox_hides_and_restores_panel() -> None:
    """Чекбокс в меню Panels скрывает панель и возвращает её обратно."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    dock = window._panels.panels["dock.manager"]
    action = dock.toggleViewAction()
    action.trigger()
    app.processEvents()
    assert not dock.isVisible()
    action.trigger()
    app.processEvents()
    assert dock.isVisible()
    window.close()


def test_data_panel_is_restorable_through_panels_menu() -> None:
    """Панель Data тоже скрывается и восстанавливается чекбоксом меню Panels."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    assert "dock.data" in window._panels.panels
    dock = window._panels.panels["dock.data"]
    action = dock.toggleViewAction()
    action.trigger()
    app.processEvents()
    assert not dock.isVisible()
    action.trigger()
    app.processEvents()
    assert dock.isVisible()
    window.close()


def test_closing_panel_by_cross_keeps_dock_alive() -> None:
    """Крестик панели закрывает док, но не удаляет его: панель восстанавливается."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    dock = window._panels.panels["dock.ai"]
    dock.closeRequested.emit()
    app.processEvents()
    assert not dock.isVisible()
    assert "dock.ai" in _docks(window)
    dock.toggleViewAction().trigger()
    app.processEvents()
    assert dock.isVisible()
    window.close()


def test_new_flow_becomes_tab_in_canvas_area() -> None:
    """Новый flow добавляется вкладкой в область холстов, а не отдельным элементом."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    host = window._host
    first_area = host.docks[1].dockAreaWidget()
    window.new_canvas()
    app.processEvents()
    assert host.docks[2].dockAreaWidget() is first_area
    assert first_area.dockWidgetsCount() == 2
    window.close()


def test_closing_flow_by_cross_hides_it_and_keeps_dock() -> None:
    """Крестик холста отправляет его в пул: док скрыт, но жив и переиспользуем."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    host = window._host
    dock = host.docks[1]
    dock.closeRequested.emit()
    app.processEvents()
    assert 1 not in host.docks
    assert not dock.isVisible()
    assert "dock.canvas.1" in _docks(window)
    window.new_canvas()
    app.processEvents()
    assert host.docks[2].isVisible()
    window.close()


def test_panels_menu_is_in_menu_bar() -> None:
    """В строке меню есть пункт Panels."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    titles = [action.text() for action in window.menuBar().actions()]
    assert any("Panels" in title for title in titles)
    window.close()


def test_plus_menu_offers_all_panel_types() -> None:
    """Меню кнопки «+» предлагает все типы панелей."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    menu = window._build_plus_menu()
    labels = {action.text() for action in menu.actions()}
    assert {"MANAGER", "AI", "SQLite"} <= labels
    window.close()


def test_plus_menu_in_canvas_area_offers_new_flow() -> None:
    """В области холстов кнопка «+» предлагает новый flow."""
    app = QApplication.instance() or QApplication([])
    window, _ = _build(app)
    window._plus_area = window._host.home_area
    menu = window._build_plus_menu()
    labels = {action.text() for action in menu.actions()}
    assert "New flow" in labels
    assert {"MANAGER", "AI", "SQLite"} <= labels
    window.close()
