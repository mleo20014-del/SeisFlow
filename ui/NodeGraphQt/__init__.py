#!/usr/bin/python
"""
**NodeGraphQt** is a node graph framework that can be implemented and re purposed
into applications that supports **PySide2**.

project: https://github.com/jchanvfx/NodeGraphQt
documentation: https://jchanvfx.github.io/NodeGraphQt/api/html/index.html

example code:

.. code-block:: python
    :linenos:

    from NodeGraphQt import QtWidgets, NodeGraph, BaseNode


    class MyNode(BaseNode):

        __identifier__ = 'io.github.jchanvfx'
        NODE_NAME = 'My Node'

        def __init__(self):
            super(MyNode, self).__init__()
            self.add_input('foo', color=(180, 80, 0))
            self.add_output('bar')

    if __name__ == '__main__':
        app = QtWidgets.QApplication([])
        graph = NodeGraph()

        graph.register_node(BaseNode)
        graph.register_node(BackdropNode)

        backdrop = graph.create_node('nodeGraphQt.nodes.Backdrop', name='Backdrop')
        node_a = graph.create_node('io.github.jchanvfx.MyNode', name='Node A')
        node_b = graph.create_node('io.github.jchanvfx.MyNode', name='Node B', color='#5b162f')

        node_a.set_input(0, node_b.output(0))

        viewer = graph.viewer()
        viewer.show()

        app.exec_()
"""

# node graph
from .base.graph import NodeGraph, SubGraph
from .base.menu import NodeGraphCommand, NodeGraphMenu, NodesMenu
from .base.node import NodeObject

# nodes & ports
from .base.port import Port
from .custom_widgets.nodes_palette import NodesPaletteWidget
from .custom_widgets.nodes_tree import NodesTreeWidget
from .custom_widgets.properties_bin.node_property_widgets import (
    NodePropEditorWidget,
    PropertiesBinWidget,
)
from .nodes.backdrop_node import BackdropNode
from .nodes.base_node import BaseNode
from .nodes.base_node_circle import BaseNodeCircle
from .nodes.base_node_svg import BaseNodeSVG
from .nodes.group_node import GroupNode
from .pkg_info import __license__ as LICENSE
from .pkg_info import __version__ as VERSION

# widgets
from .widgets.node_widgets import NodeBaseWidget

__version__ = VERSION
__all__ = [
    "LICENSE",
    "VERSION",
    "BackdropNode",
    "BaseNode",
    "BaseNodeCircle",
    "BaseNodeSVG",
    "GroupNode",
    "NodeBaseWidget",
    "NodeGraph",
    "NodeGraphCommand",
    "NodeGraphMenu",
    "NodeObject",
    "NodePropEditorWidget",
    "NodesMenu",
    "NodesPaletteWidget",
    "NodesTreeWidget",
    "Port",
    "PropertiesBinWidget",
    "SubGraph",
    "constants",
    "custom_widgets",
]
