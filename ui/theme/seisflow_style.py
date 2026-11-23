"""SeisFlowStyle: единый QProxyStyle поверх Fusion (SKILL.md раздел 10.5). QSS не используется.

Стиль рисует те элементы, которые раньше оформлялись QSS в форке NodeGraphQt:
меню, вкладки и поля ввода. Кнопки оставлены Fusion: собственная отрисовка
кнопок ломала подпись (тип QStyleOption терялся при копировании, BUG-011).

Цвета и размеры берутся из токенов темы и кешируются: токены перечитываются
только при смене темы, а не на каждой отрисовке.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QProxyStyle, QStyle, QStyleFactory

from ui.theme.theme_manager import ThemeManager


class SeisFlowStyle(QProxyStyle):
    """Рисует виджеты токенами активной темы. Токены кешируются до смены темы."""

    def __init__(self, theme: ThemeManager) -> None:
        super().__init__(QStyleFactory.create("Fusion"))
        self._theme = theme
        self._colors: dict[str, object] = {}
        self._values: dict[str, object] = {}
        theme.themeChanged.connect(self._invalidate_cache)

    def _invalidate_cache(self, _name: str) -> None:
        """Сбрасывает кеш токенов при смене темы."""
        self._colors.clear()
        self._values.clear()

    def _color(self, token: str):
        """Цвет токена из кеша."""
        cached = self._colors.get(token)
        if cached is None:
            cached = self._theme.color(token)
            self._colors[token] = cached
        return cached

    def _value(self, token: str):
        """Числовой токен из кеша."""
        cached = self._values.get(token)
        if cached is None:
            cached = self._theme.value(token)
            self._values[token] = cached
        return cached

    # --- метрики -------------------------------------------------------------

    def pixelMetric(self, metric, option=None, widget=None):
        """Метрики из токенов: разделитель, поля меню, высота вкладки."""
        if metric == QStyle.PixelMetric.PM_SplitterWidth:
            return int(self._value("separatorWidth"))
        if metric == QStyle.PixelMetric.PM_MenuHMargin:
            return int(self._value("paddingMedium"))
        if metric == QStyle.PixelMetric.PM_MenuVMargin:
            return int(self._value("paddingSmall"))
        return super().pixelMetric(metric, option, widget)

    def sizeFromContents(self, ct, option, contents, widget=None):
        """Добавляет отступы пунктов меню из токенов."""
        size = super().sizeFromContents(ct, option, contents, widget)
        if ct == QStyle.ContentsType.CT_MenuItem:
            size.setWidth(
                size.width()
                + int(self._value("menuItemPaddingHorizontal"))
                + int(self._value("paddingMedium"))
            )
            size.setHeight(
                size.height()
                + int(self._value("menuItemPaddingTop"))
                + int(self._value("menuItemPaddingBottom"))
            )
        return size

    # --- примитивы ------------------------------------------------------------

    def drawPrimitive(self, element, option, painter, widget=None):
        """Рамка фокуса, панель меню и поле ввода."""
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            self._draw_focus_rect(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelMenu:
            self._draw_menu_panel(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelLineEdit:
            self._draw_input_frame(option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    def _draw_focus_rect(self, option, painter) -> None:
        """Рисует прямоугольник фокуса без заливки."""
        painter.save()
        painter.setPen(QPen(self._color("accent"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        painter.restore()

    def _draw_menu_panel(self, option, painter) -> None:
        """Панель меню: фон панели и скруглённую рамку."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            option.rect.adjusted(0, 0, -1, -1),
            float(self._value("radius")),
            float(self._value("radius")),
        )
        painter.fillPath(path, QBrush(self._color("panelBackground")))
        painter.setPen(QPen(self._color("border"), 1))
        painter.drawPath(path)
        painter.restore()

    def _draw_input_frame(self, option, painter) -> None:
        """Поле ввода: фон inputBackground и скруглённую рамку."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            option.rect.adjusted(0, 0, -1, -1),
            float(self._value("radius")),
            float(self._value("radius")),
        )
        painter.fillPath(path, QBrush(self._color("inputBackground")))
        painter.setPen(QPen(self._color("border"), 1))
        painter.drawPath(path)
        painter.restore()

    # --- элементы управления -------------------------------------------------

    def drawControl(self, element, option, painter, widget=None):
        """Пункты меню и вкладки."""
        if element == QStyle.ControlElement.CE_MenuItem:
            self._draw_menu_item(option, painter)
            return
        if element == QStyle.ControlElement.CE_TabBarTab:
            self._draw_tab(option, painter)
            return
        super().drawControl(element, option, painter, widget)

    def _draw_menu_item(self, option, painter) -> None:
        """Пункт меню: подложка выделения и текст по состоянию."""
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QBrush(self._color("accent")))
        text_color = self._color("textPrimary")
        if not option.state & QStyle.StateFlag.State_Enabled:
            text_color = self._color("textSecondary")
        elif option.state & QStyle.StateFlag.State_Selected:
            text_color = self._color("textActive")
        painter.setPen(QPen(text_color))
        text_rect = option.rect.adjusted(
            int(self._value("menuItemPaddingHorizontal")),
            int(self._value("menuItemPaddingTop")),
            -int(self._value("paddingSmall")),
            -int(self._value("menuItemPaddingBottom")),
        )
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            option.text,
        )
        painter.restore()

    def _draw_tab(self, option, painter) -> None:
        """Вкладка: фон по состоянию, верхняя линия выделения и подпись.

        Fusion рисует подпись вкладки внутри CE_TabBarTab, поэтому текст выводим здесь.
        """
        painter.save()
        color = self._color("tabBarBackground")
        text_color = self._color("textSecondary")
        if option.state & QStyle.StateFlag.State_Selected:
            color = self._color("editorBackground")
            text_color = self._color("textPrimary")
        painter.fillRect(option.rect, QBrush(color))
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(QPen(self._color("accent"), 2))
            painter.drawLine(
                option.rect.left(),
                option.rect.top(),
                option.rect.right(),
                option.rect.top(),
            )
        if option.text:
            painter.setPen(QPen(text_color))
            painter.drawText(
                option.rect,
                int(Qt.AlignmentFlag.AlignCenter),
                option.text,
            )
        painter.restore()
