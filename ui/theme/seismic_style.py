"""SeismicStyle: единый QProxyStyle поверх Fusion (SKILL.md раздел 10.5). QSS не используется.

Стиль рисует те элементы, которые раньше оформлялись QSS в форке NodeGraphQt:
меню, вкладки, поля ввода и кнопки. Цвета и размеры берутся из токенов темы.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QProxyStyle, QStyle, QStyleFactory, QStyleOption

from ui.theme.theme_manager import ThemeManager


class SeismicStyle(QProxyStyle):
    """Рисует виджеты токенами активной темы. Читает токены при каждой отрисовке."""

    def __init__(self, theme: ThemeManager) -> None:
        super().__init__(QStyleFactory.create("Fusion"))
        self._theme = theme

    # --- метрики -------------------------------------------------------------

    def pixelMetric(self, metric, option=None, widget=None):
        """Метрики из токенов: разделитель, поля меню, высота вкладки."""
        if metric == QStyle.PixelMetric.PM_SplitterWidth:
            return int(self._theme.value("separatorWidth"))
        if metric == QStyle.PixelMetric.PM_MenuHMargin:
            return int(self._theme.value("paddingMedium"))
        if metric == QStyle.PixelMetric.PM_MenuVMargin:
            return int(self._theme.value("paddingSmall"))
        return super().pixelMetric(metric, option, widget)

    def sizeFromContents(self, ct, option, contents, widget=None):
        """Добавляет отступы пунктов меню из токенов."""
        size = super().sizeFromContents(ct, option, contents, widget)
        if ct == QStyle.ContentsType.CT_MenuItem:
            size.setWidth(
                size.width()
                + int(self._theme.value("menuItemPaddingHorizontal"))
                + int(self._theme.value("paddingMedium"))
            )
            size.setHeight(
                size.height()
                + int(self._theme.value("menuItemPaddingTop"))
                + int(self._theme.value("menuItemPaddingBottom"))
            )
        return size

    # --- примитивы ------------------------------------------------------------

    def drawPrimitive(self, element, option, painter, widget=None):
        """Рамка фокуса, панель меню, поле ввода и кнопка."""
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            self._draw_focus_rect(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelMenu:
            self._draw_menu_panel(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelLineEdit:
            self._draw_input_frame(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelButtonCommand:
            self._draw_button_panel(option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    def _draw_focus_rect(self, option, painter) -> None:
        """Рисует прямоугольник фокуса без заливки."""
        painter.save()
        painter.setPen(QPen(self._theme.color("accent"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        painter.restore()

    def _draw_menu_panel(self, option, painter) -> None:
        """Панель меню: фон панели и скруглённая рамка."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            option.rect.adjusted(0, 0, -1, -1),
            float(self._theme.value("radius")),
            float(self._theme.value("radius")),
        )
        painter.fillPath(path, QBrush(self._theme.color("panelBackground")))
        painter.setPen(QPen(self._theme.color("border"), 1))
        painter.drawPath(path)
        painter.restore()

    def _draw_input_frame(self, option, painter) -> None:
        """Поле ввода: фон inputBackground и скруглённая рамка."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            option.rect.adjusted(0, 0, -1, -1),
            float(self._theme.value("radius")),
            float(self._theme.value("radius")),
        )
        painter.fillPath(path, QBrush(self._theme.color("inputBackground")))
        painter.setPen(QPen(self._theme.color("border"), 1))
        painter.drawPath(path)
        painter.restore()

    def _draw_button_panel(self, option, painter) -> None:
        """Кнопка: фон по состоянию (обычное, наведение, нажатие)."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            option.rect.adjusted(0, 0, -1, -1),
            float(self._theme.value("radius")),
            float(self._theme.value("radius")),
        )
        painter.fillPath(path, QBrush(self._button_color(option)))
        painter.setPen(QPen(self._theme.color("border"), 1))
        painter.drawPath(path)
        painter.restore()

    def _button_color(self, option) -> QColor:
        """Цвет кнопки по состоянию."""
        if option.state & QStyle.StateFlag.State_Sunken:
            return self._theme.color("tabBarBackground").darker(110)
        if option.state & QStyle.StateFlag.State_MouseOver:
            return self._theme.color("accentHover")
        return self._theme.color("tabBarBackground")

    # --- элементы управления -------------------------------------------------

    def drawControl(self, element, option, painter, widget=None):
        """Меню, вкладки и подпись кнопки."""
        if element == QStyle.ControlElement.CE_MenuItem:
            self._draw_menu_item(option, painter)
            return
        if element == QStyle.ControlElement.CE_TabBarTab:
            self._draw_tab(option, painter)
            return
        if element == QStyle.ControlElement.CE_PushButton:
            self._draw_button_label(option, painter, widget)
            return
        super().drawControl(element, option, painter, widget)

    def _draw_menu_item(self, option, painter) -> None:
        """Пункт меню: подложка выделения и текст по состоянию."""
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QBrush(self._theme.color("accent")))
        text_color = self._theme.color("textPrimary")
        if not option.state & QStyle.StateFlag.State_Enabled:
            text_color = self._theme.color("textSecondary")
        elif option.state & QStyle.StateFlag.State_Selected:
            text_color = self._theme.color("textActive")
        painter.save()
        painter.setPen(QPen(text_color))
        text_rect = option.rect.adjusted(
            int(self._theme.value("menuItemPaddingHorizontal")),
            int(self._theme.value("menuItemPaddingTop")),
            -int(self._theme.value("paddingSmall")),
            -int(self._theme.value("menuItemPaddingBottom")),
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
        color = self._theme.color("tabBarBackground")
        text_color = self._theme.color("textSecondary")
        if option.state & QStyle.StateFlag.State_Selected:
            color = self._theme.color("editorBackground")
            text_color = self._theme.color("textPrimary")
        painter.fillRect(option.rect, QBrush(color))
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(QPen(self._theme.color("accent"), 2))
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

    def _draw_button_label(self, option, painter, widget=None) -> None:
        """Подпись кнопки: цвет текста по состоянию."""
        text_color = self._theme.color("textPrimary")
        if not option.state & QStyle.StateFlag.State_Enabled:
            text_color = self._theme.color("textSecondary")
        elif option.state & QStyle.StateFlag.State_Sunken:
            text_color = self._theme.color("textActive")
        styled = QStyleOption(option)
        styled.palette.setColor(QPalette.ColorRole.ButtonText, text_color)
        super().drawControl(
            QStyle.ControlElement.CE_PushButton, styled, painter, widget
        )
