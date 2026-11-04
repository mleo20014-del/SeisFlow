#!/usr/bin/python
from NodeGraphQt.constants import Z_VAL_NODE_WIDGET
from NodeGraphQt.errors import NodeWidgetError
from NodeGraphQt.widgets.palette_utils import palette_with, with_alpha
from PySide6 import QtCore, QtGui, QtWidgets


class _NodeGroupBox(QtWidgets.QGroupBox):
    def __init__(self, label, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(1)
        self.setTitle(label)

    def setTitle(self, text):
        margin = (0, 2, 0, 0) if text else (0, 0, 0, 0)
        self.layout().setContentsMargins(*margin)
        super().setTitle(text)

    def setTitleAlign(self, align="center"):
        """Заголовок группы: плоская рамка и выравнивание. QSS не используется."""
        self.setFlat(True)
        alignment = {
            "center": QtCore.Qt.AlignHCenter,
            "left": QtCore.Qt.AlignLeft,
            "right": QtCore.Qt.AlignRight,
        }.get(align, QtCore.Qt.AlignHCenter)
        self.setAlignment(alignment | QtCore.Qt.AlignTop)

    def add_node_widget(self, widget):
        self.layout().addWidget(widget)

    def get_node_widget(self):
        return self.layout().itemAt(0).widget()


class NodeBaseWidget(QtWidgets.QGraphicsProxyWidget):
    """
    This is the main wrapper class that allows a ``QtWidgets.QWidget`` to be
    added in a :class:`NodeGraphQt.BaseNode` object.

    .. inheritance-diagram:: NodeGraphQt.NodeBaseWidget
        :parts: 1

    Args:
        parent (NodeGraphQt.BaseNode.view): parent node view.
        name (str): property name for the parent node.
        label (str): label text above the embedded widget.
    """

    value_changed = QtCore.Signal(str, object)
    """
    Signal triggered when the ``value`` attribute has changed.
    
    (This is connected to the :meth: `BaseNode.set_property` function when the 
    widget is added into the node.)

    :parameters: str, object
    :emits: property name, propety value
    """

    def __init__(self, parent=None, name=None, label=""):
        super().__init__(parent)
        self.setZValue(Z_VAL_NODE_WIDGET)
        self._name = name
        self._label = label
        self._node = None

    def setToolTip(self, tooltip):
        tooltip = tooltip.replace("\n", "<br/>")
        tooltip = f"<b>{self.get_name()}</b><br/>{tooltip}"
        super().setToolTip(tooltip)

    def on_value_changed(self, *args, **kwargs):
        """
        This is the slot function that
        Emits the widgets current :meth:`NodeBaseWidget.value` with the
        :attr:`NodeBaseWidget.value_changed` signal.

        Args:
            args: not used.
            kwargs: not used.

        Emits:
            str, object: <node_property_name>, <node_property_value>
        """
        self.value_changed.emit(self.get_name(), self.get_value())

    @property
    def type_(self):
        """
        Returns the node widget type.

        Returns:
            str: widget type.
        """
        return str(self.__class__.__name__)

    @property
    def node(self):
        """
        Returns the node object this widget is embedded in.
        (This will return ``None`` if the widget has not been added to
        the node yet.)

        Returns:
            NodeGraphQt.BaseNode: parent node.
        """
        return self._node

    def get_icon(self, name):
        """
        Returns the default icon from the Qt framework.

        Returns:
            str: icon name.
        """
        return self.style().standardIcon(QtWidgets.QStyle.StandardPixmap(name))

    def get_name(self):
        """
        Returns the parent node property name.

        Returns:
            str: property name.
        """
        return self._name

    def set_name(self, name):
        """
        Set the property name for the parent node.

        Important:
            The property name must be set before the widget is added to
            the node.

        Args:
            name (str): property name.
        """
        if not name:
            return
        if self.node:
            raise NodeWidgetError(
                "Can't set property name widget already added to a Node"
            )
        self._name = name

    def get_value(self):
        """
        Returns the widgets current value.

        You must re-implement this property to if you're using a custom widget.

        Returns:
            str: current property value.
        """
        raise NotImplementedError

    def set_value(self, text):
        """
        Sets the widgets current value.

        You must re-implement this property to if you're using a custom widget.

        Args:
            text (str): new text value.
        """
        raise NotImplementedError

    def get_custom_widget(self):
        """
        Returns the embedded QWidget used in the node.

        Returns:
            QtWidgets.QWidget: nested QWidget
        """
        widget = self.widget()
        return widget.get_node_widget()

    def set_custom_widget(self, widget):
        """
        Set the custom QWidget used in the node.

        Args:
            widget (QtWidgets.QWidget): custom.
        """
        if self.widget():
            raise NodeWidgetError("Custom node widget already set.")
        group = _NodeGroupBox(self._label)
        group.add_node_widget(widget)
        self.setWidget(group)

    def get_label(self):
        """
        Returns the label text displayed above the embedded node widget.

        Returns:
            str: label text.
        """
        return self._label

    def set_label(self, label=""):
        """
        Sets the label text above the embedded widget.

        Args:
            label (str): new label ext.
        """
        if self.widget():
            self.widget().setTitle(label)
        self._label = label


class NodeComboBox(NodeBaseWidget):
    """
    Displays as a ``QComboBox`` in a node.

    .. inheritance-diagram:: NodeGraphQt.widgets.node_widgets.NodeComboBox
        :parts: 1

    .. note::
        `To embed a` ``QComboBox`` `in a node see func:`
        :meth:`NodeGraphQt.BaseNode.add_combo_menu`
    """

    def __init__(self, parent=None, name="", label="", items=None):
        super().__init__(parent, name, label)
        self.setZValue(Z_VAL_NODE_WIDGET + 1)
        combo = QtWidgets.QComboBox()
        combo.setMinimumHeight(24)
        combo.addItems(items or [])
        combo.currentIndexChanged.connect(self.on_value_changed)
        combo.clearFocus()
        self.set_custom_widget(combo)

    @property
    def type_(self):
        return "ComboNodeWidget"

    def get_value(self):
        """
        Returns the widget current text.

        Returns:
            str: current text.
        """
        combo_widget = self.get_custom_widget()
        return str(combo_widget.currentText())

    def set_value(self, text=""):
        combo_widget = self.get_custom_widget()
        if type(text) is list:
            combo_widget.clear()
            combo_widget.addItems(text)
            return
        if text != self.get_value():
            index = combo_widget.findText(text, QtCore.Qt.MatchExactly)
            combo_widget.setCurrentIndex(index)

    def add_item(self, item):
        combo_widget = self.get_custom_widget()
        combo_widget.addItem(item)

    def add_items(self, items=None):
        if items:
            combo_widget = self.get_custom_widget()
            combo_widget.addItems(items)

    def all_items(self):
        combo_widget = self.get_custom_widget()
        return [combo_widget.itemText(i) for i in range(combo_widget.count())]

    def sort_items(self, reversed=False):
        items = sorted(self.all_items(), reverse=reversed)
        combo_widget = self.get_custom_widget()
        combo_widget.clear()
        combo_widget.addItems(items)

    def clear(self):
        combo_widget = self.get_custom_widget()
        combo_widget.clear()


class NodeLineEdit(NodeBaseWidget):
    """
    Displays as a ``QLineEdit`` in a node.

    .. inheritance-diagram:: NodeGraphQt.widgets.node_widgets.NodeLineEdit
        :parts: 1

    .. note::
        `To embed a` ``QLineEdit`` `in a node see func:`
        :meth:`NodeGraphQt.BaseNode.add_text_input`
    """

    def __init__(self, parent=None, name="", label="", text="", placeholder_text=""):
        super().__init__(parent, name, label)
        palette = palette_with(
            self,
            base=with_alpha(self.palette().color(QtGui.QPalette.Base), 20),
            text=with_alpha(self.palette().color(QtGui.QPalette.Text), 150),
        )
        ledit = QtWidgets.QLineEdit()
        ledit.setText(text)
        ledit.setPlaceholderText(placeholder_text)
        ledit.setPalette(palette)
        ledit.setAlignment(QtCore.Qt.AlignCenter)
        ledit.editingFinished.connect(self.on_value_changed)
        ledit.clearFocus()
        self.set_custom_widget(ledit)
        self.widget().setMaximumWidth(140)

    @property
    def type_(self):
        return "LineEditNodeWidget"

    def get_value(self):
        """
        Returns the widgets current text.

        Returns:
            str: current text.
        """
        return str(self.get_custom_widget().text())

    def set_value(self, text=""):
        """
        Sets the widgets current text.

        Args:
            text (str): new text.
        """
        if text != self.get_value():
            self.get_custom_widget().setText(text)
            self.on_value_changed()


class NodeSpinBox(NodeBaseWidget):
    """
    Displays as a ``QSpinBox`` in a node.

    .. inheritance-diagram:: NodeGraphQt.widgets.node_widgets.NodeSpinBox
        :parts: 1

    .. note::
        `To embed a` ``QSpinBox`` `in a node see func:`
        :meth:`NodeGraphQt.BaseNode.add_spinbox`
    """

    def __init__(
        self,
        parent=None,
        name="",
        label="",
        value=0,
        min_value=0,
        max_value=100,
        double=False,
    ):
        super().__init__(parent, name, label)
        palette = palette_with(
            self,
            base=with_alpha(self.palette().color(QtGui.QPalette.Base), 20),
            text=with_alpha(self.palette().color(QtGui.QPalette.Text), 150),
        )
        if double:
            spin_box = QtWidgets.QDoubleSpinBox()
        else:
            spin_box = QtWidgets.QSpinBox()
        spin_box.setRange(min_value, max_value)
        spin_box.setValue(value)
        spin_box.setPalette(palette)
        spin_box.setAlignment(QtCore.Qt.AlignCenter)
        spin_box.editingFinished.connect(self.on_value_changed)
        spin_box.clearFocus()
        self.set_custom_widget(spin_box)
        self.widget().setMaximumWidth(140)

    @property
    def type_(self):
        return "SpinBoxNodeWidget"

    def get_value(self):
        """
        Returns the widgets current value.

        Returns:
            str: current text.
        """
        return str(self.get_custom_widget().value())

    def set_value(self, value=0):
        """
        Sets the widgets current text.

        Args:
            text (int): new value.
        """
        if value != self.get_value():
            self.get_custom_widget().setValue(value)
            self.on_value_changed()


class NodeButton(NodeBaseWidget):
    """
    Displays as a ``QPushButton`` in a node.

    .. inheritance-diagram:: NodeGraphQt.widgets.node_widgets.NodeButton
        :parts: 1

    .. note::
        `To embed a` ``QPushButton`` `in a node, you would typically use a
        helper function like` :meth:`NodeGraphQt.BaseNode.add_button`
    """

    def __init__(self, parent=None, name="", label="", text=""):
        super().__init__(parent, name, label)

        # Create the core QPushButton widget.
        self._button = QtWidgets.QPushButton(text)

        # Оформление кнопки задаётся палитрой, QSS не используется.
        palette = palette_with(
            self,
            button=with_alpha(self.palette().color(QtGui.QPalette.Button), 200),
            button_text=with_alpha(
                self.palette().color(QtGui.QPalette.ButtonText), 150
            ),
        )
        self._button.setPalette(palette)

        # --- Signal Connection ---
        # When the button is clicked, it will trigger the base widget's
        # 'on_value_changed' method, which in turn emits the 'value_changed'
        # signal that the node can listen to.
        self._button.clicked.connect(self.on_value_changed)

        # Embed the styled button into the node widget layout.
        self.set_custom_widget(self._button)

    @property
    def type_(self):
        """
        Returns the unique type identifier for this widget.
        """
        return "ButtonNodeWidget"

    def get_value(self):
        """
        Returns the current text of the button.
        """
        return self._button.text()

    def set_value(self, text):
        """
        Sets the text displayed on the button.
        """
        self._button.setText(text)


class NodeCheckBox(NodeBaseWidget):
    """
    Displays as a ``QCheckBox`` in a node.

    .. inheritance-diagram:: NodeGraphQt.widgets.node_widgets.NodeCheckBox
        :parts: 1

    .. note::
        `To embed a` ``QCheckBox`` `in a node see func:`
        :meth:`NodeGraphQt.BaseNode.add_checkbox`
    """

    def __init__(self, parent=None, name="", label="", text="", state=False):
        super().__init__(parent, name, label)
        _cbox = QtWidgets.QCheckBox(text)
        palette = palette_with(
            self,
            text=with_alpha(self.palette().color(QtGui.QPalette.Text), 150),
        )
        _cbox.setPalette(palette)
        _cbox.setChecked(state)
        _cbox.setMinimumWidth(80)
        font = _cbox.font()
        font.setPointSize(11)
        _cbox.setFont(font)
        _cbox.stateChanged.connect(self.on_value_changed)
        self.set_custom_widget(_cbox)
        self.widget().setMaximumWidth(140)

    @property
    def type_(self):
        return "CheckboxNodeWidget"

    def get_value(self):
        """
        Returns the widget checked state.

        Returns:
            bool: checked state.
        """
        return self.get_custom_widget().isChecked()

    def set_value(self, state=False):
        """
        Sets the widget checked state.

        Args:
            state (bool): check state.
        """
        if state != self.get_value():
            self.get_custom_widget().setChecked(state)
