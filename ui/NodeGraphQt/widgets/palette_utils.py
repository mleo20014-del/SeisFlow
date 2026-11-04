"""Работа с палитрой без QSS (NodeGraphQt).

Форк не знает о темах приложения: он берёт текущую палитру виджета (она наследуется
от палитры приложения) и при необходимости делает цвета полупрозрачными.
"""

from __future__ import annotations

from PySide6 import QtGui, QtWidgets


def with_alpha(color: QtGui.QColor, alpha: int) -> QtGui.QColor:
    """Возвращает копию цвета с заданной альфой."""
    result = QtGui.QColor(color)
    result.setAlpha(alpha)
    return result


def palette_with(
    widget: QtWidgets.QWidget,
    base: QtGui.QColor | None = None,
    text: QtGui.QColor | None = None,
    button: QtGui.QColor | None = None,
    button_text: QtGui.QColor | None = None,
    window: QtGui.QColor | None = None,
    highlight: QtGui.QColor | None = None,
    highlighted_text: QtGui.QColor | None = None,
) -> QtGui.QPalette:
    """Копия палитры виджета с переопределёнными ролями. None означает «оставить как есть»."""
    palette = QtGui.QPalette(widget.palette())
    if base is not None:
        palette.setColor(QtGui.QPalette.Base, base)
    if text is not None:
        palette.setColor(QtGui.QPalette.Text, text)
    if button is not None:
        palette.setColor(QtGui.QPalette.Button, button)
    if button_text is not None:
        palette.setColor(QtGui.QPalette.ButtonText, button_text)
    if window is not None:
        palette.setColor(QtGui.QPalette.Window, window)
    if highlight is not None:
        palette.setColor(QtGui.QPalette.Highlight, highlight)
    if highlighted_text is not None:
        palette.setColor(QtGui.QPalette.HighlightedText, highlighted_text)
    return palette


def current(widget: QtWidgets.QWidget) -> QtGui.QPalette:
    """Текущая палитра виджета."""
    return widget.palette()
