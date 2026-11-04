"""Адаптер темы для холста NodeGraphQt (SKILL.md раздел 11.2). Цвета только из ThemeManager."""

from __future__ import annotations

from ui.theme.theme_manager import ThemeManager


def _rgb(theme: ThemeManager, token: str) -> tuple[int, int, int]:
    """Цвет токена как кортеж (r, g, b)."""
    color = theme.color(token)
    return color.red(), color.green(), color.blue()


def apply_theme_to_graph(graph, theme: ThemeManager) -> None:
    """Фон и сетка холста. Узлы и связи перекрашиваются при создании нод."""
    graph.set_background_color(*_rgb(theme, "editorBackground"))
    graph.set_grid_color(*_rgb(theme, "border"))
