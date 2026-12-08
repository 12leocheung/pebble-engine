"""Visual scripting editor: a proper node graph with typed ports and edges."""

from __future__ import annotations

import copy
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF,
)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QGraphicsItem,
    QGraphicsObject, QGraphicsPathItem, QGraphicsProxyWidget, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QPushButton, QSizePolicy, QSpinBox, QToolBar, QVBoxLayout, QWidget,
)

from ..math2d import Color, Vec2
from ..scene import Property, new_id
from ..vscript import (
    NODE_DEFS, NodeDef, default_props, get_node_def, new_graph, node_categories,
)
from .icons import icon
from .theme import COLORS, editor_font, mono_font

__all__ = ["GraphEditorDialog"]

PORT_COLORS = {
    "number": "#63c9a8",
    "int": "#63c9a8",
    "float": "#63c9a8",
    "bool": "#e6b45e",
    "string": "#e08fb0",
    "vec2": "#7fb3e8",
    "color": "#d6a3ff",
    "object": "#c39bf0",
    "key": "#ef8aa8",
    "any": "#9aa7b8",
}


def _port_color(kind: str) -> QColor:
    return QColor(PORT_COLORS.get(kind, "#8a99ad"))


NODE_WIDTH = 232
HEADER_H = 30
ROW_H = 22
PROP_H = 27


class NodeItem(QGraphicsObject):
    def __init__(self, view: "GraphView", data: dict):
        super().__init__()
        self.view = view
        self.data = data
        self.definition: Optional[NodeDef] = get_node_def(str(data.get("type")))
        self.input_ports: List[Tuple[str, str, bool]] = []
        self.output_ports: List[Tuple[str, str, bool]] = []
        self._proxy_widgets: List[QGraphicsProxyWidget] = []
        self._build_ports()
        self._build_body()
        self.setFlags(
            QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setZValue(10)
        self._ready = False
        self.setPos(float(data.get("x", 0.0)), float(data.get("y", 0.0)))
        self._ready = True

    # -- geometry -------------------------------------------------------------
    def _build_ports(self) -> None:
        definition = self.definition
        self.input_ports = []
        self.output_ports = []
        if definition is None:
            return
        if definition.flow_in:
            self.input_ports.append(("in", "any", True))
        for port in definition.inputs:
            self.input_ports.append((port.name, port.kind, False))
        for name in definition.flow_out:
            self.output_ports.append((name, "any", True))
        for port in definition.outputs:
            self.output_ports.append((port.name, port.kind, False))

    def _port_rows(self) -> int:
        return max(len(self.input_ports), len(self.output_ports))

    def prop_height(self) -> int:
        if self.definition is None:
            return 0
        return len(self.definition.props) * PROP_H

    def node_height(self) -> int:
        if self.definition is None:
            return HEADER_H + 44
        rows = self._port_rows()
        return HEADER_H + rows * ROW_H + 10 + self.prop_height() + 8

    def boundingRect(self) -> QRectF:
        return QRectF(-10, -10, NODE_WIDTH + 20, self.node_height() + 20)

    def port_position(self, name: str, is_input: bool) -> QPointF:
        ports = self.input_ports if is_input else self.output_ports
        for index, (port_name, kind, flow) in enumerate(ports):
            if port_name == name:
                y = HEADER_H + 4 + index * ROW_H + ROW_H / 2
                return QPointF(0 if is_input else NODE_WIDTH, y)
        return QPointF(0 if is_input else NODE_WIDTH, HEADER_H)

    def port_at(self, local: QPointF):
        for is_input in (True, False):
            ports = self.input_ports if is_input else self.output_ports
            for index, (name, kind, flow) in enumerate(ports):
                y = HEADER_H + 4 + index * ROW_H + ROW_H / 2
                center = QPointF(0 if is_input else NODE_WIDTH, y)
                if abs(local.x() - center.x()) <= 10 and abs(local.y() - center.y()) <= 10:
                    return (is_input, name, kind, flow)
        return None

    # -- property widgets -----------------------------------------------------
    def _build_body(self) -> None:
        if self.definition is None:
            label = QLabel(f"Unknown node type:\n{self.data.get('type')}")
            label.setStyleSheet(f"color: {COLORS['red']}; padding: 4px;")
            label.setWordWrap(True)
            proxy = QGraphicsProxyWidget(self)
            proxy.setWidget(label)
            proxy.setPos(10, HEADER_H + 8)
            proxy.resize(NODE_WIDTH - 20, 40)
            self._proxy_widgets.append(proxy)
            return
        props = self.data.setdefault("props", {})
        for index, prop in enumerate(self.definition.props):
            value = props.get(prop.name, prop.default)
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(2, 0, 2, 0)
            layout.setSpacing(4)
            label = QLabel(prop.label)
            label.setFixedWidth(78)
            label.setStyleSheet(
                f"color: {COLORS['text_dim']}; font-size: 10px; background: transparent;"
            )
            layout.addWidget(label)
            editor = self._make_editor(prop, value, props)
            if editor is not None:
                layout.addWidget(editor, 1)
            proxy = QGraphicsProxyWidget(self)
            proxy.setWidget(row)
            proxy.setPos(8, HEADER_H + self._port_rows() * ROW_H + 10 + index * PROP_H)
            proxy.resize(NODE_WIDTH - 16, PROP_H - 3)
            self._proxy_widgets.append(proxy)

    def _make_editor(self, prop: Property, value, props: dict) -> Optional[QWidget]:
        name = prop.name

        def store(new_value) -> None:
            props[name] = new_value
            self.view.dialog.mark_changed()

        if prop.kind == "bool":
            widget = QCheckBox()
            widget.setChecked(bool(value))
            widget.toggled.connect(store)
            return widget
        if prop.kind in ("float",):
            widget = QDoubleSpinBox()
            widget.setRange(prop.min if prop.min is not None else -1e6,
                            prop.max if prop.max is not None else 1e6)
            widget.setDecimals(3)
            widget.setSingleStep(prop.step or 0.1)
            widget.setValue(float(value or 0.0))
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(lambda v: store(float(v)))
            return widget
        if prop.kind == "int":
            widget = QSpinBox()
            widget.setRange(int(prop.min if prop.min is not None else -1_000_000),
                            int(prop.max if prop.max is not None else 1_000_000))
            widget.setValue(int(value or 0))
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(lambda v: store(int(v)))
            return widget
        if prop.kind == "enum":
            widget = QComboBox()
            options = [str(o) for o in prop.options]
            widget.addItems(options)
            if str(value) not in options:
                widget.addItem(str(value))
            widget.setCurrentText(str(value))
            widget.currentTextChanged.connect(store)
            return widget
        if prop.kind == "color":
            button = QPushButton()
            color = value if isinstance(value, Color) else Color.from_hex(str(value or "#ffffff"))
            button.setFixedHeight(20)

            def refresh(c: Color) -> None:
                button.setText(c.to_hex(False).upper())
                text = "#10141a" if (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) > 0.55 else "#ffffff"
                button.setStyleSheet(
                    f"QPushButton {{ background: {c.to_hex(False)}; color: {text};"
                    " border: none; border-radius: 4px; font-size: 10px; padding: 0 4px; }}"
                )

            def pick() -> None:
                current = props.get(name, color)
                if not isinstance(current, Color):
                    current = color
                chosen = QColorDialog.getColor(
                    QColor.fromRgbF(current.r, current.g, current.b, current.a),
                    self.view, "Node Color", QColorDialog.ShowAlphaChannel,
                )
                if chosen.isValid():
                    new_color = Color(chosen.redF(), chosen.greenF(), chosen.blueF(), chosen.alphaF())
                    refresh(new_color)
                    store(new_color)

            refresh(color)
            button.clicked.connect(pick)
            return button
        if prop.kind == "vec2":
            container = QWidget()
            layout = QHBoxLayout(container)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            vec = value if isinstance(value, Vec2) else Vec2()
            sx = QDoubleSpinBox()
            sy = QDoubleSpinBox()
            for spin, component in ((sx, vec.x), (sy, vec.y)):
                spin.setRange(-1e6, 1e6)
                spin.setDecimals(2)
                spin.setKeyboardTracking(False)
                spin.setValue(component)
                layout.addWidget(spin)
            sx.valueChanged.connect(lambda _v: store(Vec2(sx.value(), sy.value())))
            sy.valueChanged.connect(lambda _v: store(Vec2(sx.value(), sy.value())))
            return container
        widget = QLineEdit(str(value if value is not None else ""))
        widget.editingFinished.connect(lambda: store(widget.text()))
        return widget

    # -- painting -------------------------------------------------------------
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.data["x"] = float(self.pos().x())
            self.data["y"] = float(self.pos().y())
            self.view.update_edges_for(self)
            if self._ready:
                self.view.dialog.mark_changed()
        elif change == QGraphicsItem.ItemSelectedHasChanged:
            self.update()
        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        height = self.node_height()
        rect = QRectF(0, 0, NODE_WIDTH, height)
        category_color = QColor(self.definition.color if self.definition else "#8a99ad")
        selected = self.isSelected()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90))
        painter.drawRoundedRect(rect.translated(0, 3), 9, 9)

        painter.setBrush(QColor(COLORS["node_bg"]))
        painter.setPen(QPen(QColor(COLORS["border_light"]), 1.3))
        painter.drawRoundedRect(rect, 9, 9)

        header = QRectF(0, 0, NODE_WIDTH, HEADER_H)
        painter.save()
        painter.setClipRect(header)
        painter.setBrush(QColor(category_color.red(), category_color.green(), category_color.blue(), 55))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(QRectF(0, 0, NODE_WIDTH, HEADER_H + 8), 9, 9)
        painter.restore()
        painter.setPen(QPen(category_color, 2.4))
        painter.drawLine(QPointF(10, HEADER_H), QPointF(NODE_WIDTH - 10, HEADER_H))
        if selected:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(COLORS["selection"]), 2.0))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 10, 10)

        painter.setPen(QColor(COLORS["text"]))
        painter.setFont(editor_font(9, 600))
        title = self.definition.title if self.definition else str(self.data.get("type"))
        metrics = painter.fontMetrics()
        elided = metrics.elidedText(title, Qt.ElideRight, NODE_WIDTH - 26)
        painter.drawText(QRectF(12, 0, NODE_WIDTH - 24, HEADER_H), Qt.AlignVCenter, elided)

        # Ports
        painter.setFont(editor_font(8))
        for ports, is_input in ((self.input_ports, True), (self.output_ports, False)):
            for index, (name, kind, flow) in enumerate(ports):
                y = HEADER_H + 4 + index * ROW_H + ROW_H / 2
                center = QPointF(0 if is_input else NODE_WIDTH, y)
                color = _port_color(kind)
                if flow:
                    color = QColor(COLORS["text_dim"])
                painter.setPen(QPen(QColor(COLORS["node_bg"]), 2))
                painter.setBrush(color)
                painter.drawEllipse(center, 5.2, 5.2)
                painter.setPen(QColor(COLORS["text_dim"]))
                if is_input:
                    label = "In" if flow else name.replace("_", " ").title()
                    painter.drawText(QRectF(11, y - 9, 80, 18), Qt.AlignVCenter, label)
                else:
                    label = name.replace("_", " ").title()
                    painter.drawText(QRectF(NODE_WIDTH - 92, y - 9, 80, 18),
                                     Qt.AlignVCenter | Qt.AlignRight, label)



class EdgeItem(QGraphicsPathItem):
    def __init__(self, view: "GraphView", edge: dict, from_item: NodeItem,
                 to_item: NodeItem):
        super().__init__()
        self.view = view
        self.edge = edge
        self.from_item = from_item
        self.to_item = to_item
        self.setZValue(1)
        # Determine kind/flow from port definitions.
        self.kind = "any"
        definition = from_item.definition
        if definition is not None:
            flow_names = set(definition.flow_out)
            data_ports = {p.name: p.kind for p in definition.outputs}
            port_name = str(edge.get("from_port"))
            self.flow = port_name in flow_names
            self.kind = data_ports.get(port_name, "any")
        else:
            self.flow = False
        self.refresh()

    def refresh(self) -> None:
        start = self.from_item.mapToScene(
            self.from_item.port_position(str(self.edge.get("from_port")), False))
        end = self.to_item.mapToScene(
            self.to_item.port_position(str(self.edge.get("to_port")), True))
        self.setPath(_bezier(start, end))
        color = QColor(COLORS["text_faint"]) if self.flow else _port_color(self.kind)
        pen = QPen(color, 2.2)
        pen.setCapStyle(Qt.RoundCap)
        self.setPen(pen)
        self.setBrush(Qt.NoBrush)

    def paint(self, painter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(self.pen())
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self.path())
        path = self.path()
        if path.elementCount() >= 2:
            end = path.pointAtPercent(1.0)
            start = path.pointAtPercent(0.94)
            direction = end - start
            if direction.manhattanLength() > 0.01:
                import math

                angle = math.atan2(direction.y(), direction.x())
                size = 7.0
                points = [
                    end,
                    end - QPointF(math.cos(angle - 0.5) * size, math.sin(angle - 0.5) * size),
                    end - QPointF(math.cos(angle + 0.5) * size, math.sin(angle + 0.5) * size),
                ]
                painter.setBrush(self.pen().color())
                painter.setPen(Qt.NoPen)
                painter.drawPolygon(QPolygonF(points))


def _bezier(start: QPointF, end: QPointF) -> QPainterPath:
    distance = max(40.0, abs(end.x() - start.x()) * 0.5)
    path = QPainterPath(start)
    path.cubicTo(QPointF(start.x() + distance, start.y()),
                 QPointF(end.x() - distance, end.y()), end)
    return path


class GraphView(QGraphicsView):
    def __init__(self, dialog: "GraphEditorDialog", parent=None):
        super().__init__(parent)
        self.dialog = dialog
        self.node_items: Dict[str, NodeItem] = {}
        self.edge_items: List[EdgeItem] = []
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self._drag_from = None
        self._preview: Optional[QGraphicsPathItem] = None
        self.rebuild()

    # -- build ----------------------------------------------------------------
    def rebuild(self) -> None:
        self._drag_from = None
        self._preview = None
        scene = self.scene()
        scene.clear()
        self.node_items = {}
        self.edge_items = []
        graph = self.dialog.graph
        for node in graph.get("nodes", []):
            if not isinstance(node, dict) or not node.get("id"):
                continue
            item = NodeItem(self, node)
            scene.addItem(item)
            self.node_items[str(node["id"])] = item
        for edge in graph.get("edges", []):
            if not isinstance(edge, dict):
                continue
            from_item = self.node_items.get(str(edge.get("from")))
            to_item = self.node_items.get(str(edge.get("to")))
            if from_item is None or to_item is None:
                continue
            edge_item = EdgeItem(self, edge, from_item, to_item)
            scene.addItem(edge_item)
            self.edge_items.append(edge_item)
        scene.setSceneRect(self._content_rect().adjusted(-300, -300, 300, 300))

    def _content_rect(self) -> QRectF:
        items = list(self.node_items.values())
        if not items:
            return QRectF(0, 0, 800, 500)
        rect = items[0].sceneBoundingRect()
        for item in items[1:]:
            rect = rect.united(item.sceneBoundingRect())
        return rect

    # -- graph edits ----------------------------------------------------------
    def add_node(self, type_name: str, position: QPointF) -> Optional[NodeItem]:
        definition = get_node_def(type_name)
        if definition is None:
            return None
        node = {
            "id": new_id(),
            "type": type_name,
            "x": float(position.x()),
            "y": float(position.y()),
            "props": default_props(type_name),
        }
        self.dialog.graph.setdefault("nodes", []).append(node)
        item = NodeItem(self, node)
        self.scene().addItem(item)
        self.node_items[node["id"]] = item
        self.dialog.mark_changed()
        self.scene().setSceneRect(self.scene().sceneRect().united(item.sceneBoundingRect()))
        return item

    def remove_node(self, node_id: str) -> None:
        item = self.node_items.pop(node_id, None)
        if item is None:
            return
        self.dialog.graph["nodes"] = [
            n for n in self.dialog.graph.get("nodes", []) if str(n.get("id")) != node_id
        ]
        self.dialog.graph["edges"] = [
            e for e in self.dialog.graph.get("edges", [])
            if str(e.get("from")) != node_id and str(e.get("to")) != node_id
        ]
        self.scene().removeItem(item)
        self.dialog.mark_changed()
        self.rebuild()

    def delete_selected(self) -> None:
        selected = [item for item in self.scene().selectedItems() if isinstance(item, NodeItem)]
        for item in list(selected):
            self.remove_node(str(item.data.get("id")))

    def duplicate_selected(self) -> None:
        selected = [item for item in self.scene().selectedItems() if isinstance(item, NodeItem)]
        for item in selected:
            data = copy.deepcopy(item.data)
            data["id"] = new_id()
            data["x"] = float(item.pos().x()) + 36
            data["y"] = float(item.pos().y()) + 36
            self.dialog.graph.setdefault("nodes", []).append(data)
            new_item = NodeItem(self, data)
            self.scene().addItem(new_item)
            self.node_items[data["id"]] = new_item
        if selected:
            self.dialog.mark_changed()

    def connect(self, from_id: str, from_port: str, to_id: str, to_port: str) -> bool:
        if from_id == to_id:
            return False
        from_node = next((n for n in self.dialog.graph.get("nodes", [])
                          if str(n.get("id")) == from_id), None)
        to_node = next((n for n in self.dialog.graph.get("nodes", [])
                        if str(n.get("id")) == to_id), None)
        if from_node is None or to_node is None:
            return False
        from_def = get_node_def(str(from_node.get("type")))
        to_def = get_node_def(str(to_node.get("type")))
        if from_def is None or to_def is None:
            return False
        out_names = list(from_def.flow_out) + [p.name for p in from_def.outputs]
        in_names = (["in"] if to_def.flow_in else []) + [p.name for p in to_def.inputs]
        if from_port not in out_names or to_port not in in_names:
            return False
        for edge in list(self.dialog.graph.get("edges", [])):
            if str(edge.get("to")) == to_id and str(edge.get("to_port")) == to_port:
                self.dialog.graph["edges"].remove(edge)
        self.dialog.graph.setdefault("edges", []).append({
            "from": from_id, "from_port": from_port, "to": to_id, "to_port": to_port,
        })
        self.dialog.mark_changed()
        self.rebuild()
        return True

    def update_edges_for(self, item: NodeItem) -> None:
        for edge in self.edge_items:
            if edge.from_item is item or edge.to_item is item:
                edge.refresh()

    # -- interaction ----------------------------------------------------------
    def _node_at(self, scene_pos: QPointF):
        for item in self.scene().items(scene_pos):
            if isinstance(item, NodeItem):
                return item
            parent = item.parentItem()
            if isinstance(parent, NodeItem):
                return parent
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            node = self._node_at(scene_pos)
            if node is not None:
                local = node.mapFromScene(scene_pos)
                hit = node.port_at(local)
                if hit is not None:
                    is_input, name, kind, flow = hit
                    self._drag_from = (node, name, is_input, kind, flow)
                    self._preview = QGraphicsPathItem()
                    self._preview.setPen(QPen(QColor(COLORS["accent"]), 2, Qt.DashLine))
                    self._preview.setZValue(5)
                    self.scene().addItem(self._preview)
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_from is not None:
            node, name, is_input, kind, flow = self._drag_from
            start = node.mapToScene(node.port_position(name, is_input))
            end = self.mapToScene(event.position().toPoint())
            self._preview.setPath(_bezier(start, end) if not is_input else _bezier(end, start))
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_from is not None and event.button() == Qt.LeftButton:
            node, name, is_input, kind, flow = self._drag_from
            scene_pos = self.mapToScene(event.position().toPoint())
            target = self._node_at(scene_pos)
            if self._preview is not None:
                self.scene().removeItem(self._preview)
                self._preview = None
            self._drag_from = None
            if target is not None and target is not node:
                hit = target.port_at(target.mapFromScene(scene_pos))
                if hit is not None:
                    t_input, t_name, t_kind, t_flow = hit
                    if t_input != is_input and t_flow == flow:
                        if flow or kind == t_kind or "any" in (kind, t_kind):
                            if is_input:
                                self.connect(str(target.data["id"]), t_name,
                                             str(node.data["id"]), name)
                            else:
                                self.connect(str(node.data["id"]), name,
                                             str(target.data["id"]), t_name)
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
        current = self.transform().m11()
        if 0.2 < current * factor < 2.6:
            self.scale(factor, factor)
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
            return
        if event.key() == Qt.Key_A and event.modifiers() & Qt.ControlModifier:
            for item in self.node_items.values():
                item.setSelected(True)
            return
        if event.key() == Qt.Key_D and event.modifiers() & Qt.ControlModifier:
            self.duplicate_selected()
            return
        if event.key() == Qt.Key_F:
            self.fit_all()
            return
        super().keyPressEvent(event)

    def fit_all(self) -> None:
        rect = self._content_rect()
        if rect.isValid():
            self.fitInView(rect.adjusted(-60, -60, 60, 60), Qt.KeepAspectRatio)
            if self.transform().m11() > 1.0:
                self.resetTransform()

    def _context_menu(self, position) -> None:
        scene_pos = self.mapToScene(position)
        menu = QMenu(self)
        menu.addAction("Add Node...", lambda: self.dialog.add_node_dialog(scene_pos))
        node = self._node_at(scene_pos)
        if node is not None:
            menu.addSeparator()
            menu.addAction("Duplicate", lambda: (node.setSelected(True), self.duplicate_selected()))
            menu.addAction("Delete", lambda: self.remove_node(str(node.data.get("id"))))
        menu.exec(self.viewport().mapToGlobal(position))

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor(COLORS["graph_bg"]))
        grid = 26.0
        left = int(rect.left()) - int(rect.left()) % int(grid)
        top = int(rect.top()) - int(rect.top()) % int(grid)
        painter.setPen(QPen(QColor(255, 255, 255, 9), 1))
        x = left
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += grid
        y = top
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += grid
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1))
        major = grid * 5
        x = int(rect.left()) - int(rect.left()) % int(major)
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += major
        y = int(rect.top()) - int(rect.top()) % int(major)
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += major


class NodeSearchDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Node")
        self.resize(560, 520)
        self.chosen: Optional[str] = None
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search nodes...  (try 'jump', 'position', 'timer')")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._accept())
        layout.addWidget(self.list, 1)
        hint = QLabel("Enter to add  \u2022  Esc to cancel")
        hint.setObjectName("Subtle")
        layout.addWidget(hint)
        for definition in sorted(NODE_DEFS.values(), key=lambda d: (d.category, d.title)):
            item = QListWidgetItem(f"{definition.category}   \u2022   {definition.title}")
            item.setData(Qt.UserRole, definition.type)
            item.setToolTip(definition.description or definition.title)
            self.list.addItem(item)
        self.search.setFocus()
        self.search.returnPressed.connect(self._accept)

    def _filter(self, text: str) -> None:
        text = text.strip().lower()
        for index in range(self.list.count()):
            item = self.list.item(index)
            definition = NODE_DEFS.get(str(item.data(Qt.UserRole)))
            haystack = item.text().lower()
            if definition is not None:
                haystack += " " + definition.keywords + " " + definition.description.lower()
            item.setHidden(bool(text) and text not in haystack)
        visible = [self.list.item(i) for i in range(self.list.count())
                   if not self.list.item(i).isHidden()]
        if visible:
            self.list.setCurrentItem(visible[0])

    def _accept(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.chosen = str(item.data(Qt.UserRole))
            self.accept()


class GraphEditorDialog(QDialog):
    def __init__(self, document, component, parent=None):
        super().__init__(parent)
        self.document = document
        self.component = component
        self._dirty = False
        graph = component.graph if isinstance(component.graph, dict) else new_graph()
        self.graph = copy.deepcopy(graph)
        self.graph.setdefault("format", "pebble.graph/1")
        self.graph.setdefault("nodes", [])
        self.graph.setdefault("edges", [])
        self.graph.setdefault("variables", {})
        obj_name = component.game_object.name if component.game_object else "Object"
        self.setWindowTitle(f"Visual Script  \u2014  {obj_name}")
        self.resize(1180, 720)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QToolBar()
        bar.setMovable(False)
        bar.addAction("+  Add Node", self._add_at_center)
        bar.addSeparator()
        bar.addAction("Frame All", lambda: self.view.fit_all())
        bar.addSeparator()
        self.node_count = QLabel("0 nodes")
        self.node_count.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 0 10px;")
        bar.addWidget(self.node_count)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar.addWidget(spacer)
        self.dirty_label = QLabel("")
        self.dirty_label.setStyleSheet(f"color: {COLORS['yellow']}; padding-right: 12px;")
        bar.addWidget(self.dirty_label)
        bar.addAction("Save", self.save_and_close)
        bar.addAction("Close", self.close)
        layout.addWidget(bar)

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.view = GraphView(self)
        body_layout.addWidget(self.view, 1)

        side = QWidget()
        side.setFixedWidth(230)
        side.setObjectName("DockBody")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(10, 10, 10, 10)
        side_layout.setSpacing(8)
        title = QLabel("QUICK GUIDE")
        title.setObjectName("PanelTitle")
        side_layout.addWidget(title)
        guide = QLabel(
            "Drag from a port to another port to connect.\n\n"
            "\u2022 Flow ports (white) run actions.\n"
            "\u2022 Coloured ports pass values.\n"
            "\u2022 Start with an event node such as On Start or On Update.\n"
            "\u2022 Right-click for more nodes.\n"
            "\u2022 Delete removes selected nodes.\n"
            "\u2022 Ctrl+D duplicates.\n"
            "\u2022 Wheel zooms, F frames all."
        )
        guide.setWordWrap(True)
        guide.setStyleSheet(f"color: {COLORS['text_dim']}; line-height: 1.4;")
        side_layout.addWidget(guide)
        side_layout.addStretch(1)
        usage = QLabel("Add an On Start event and connect actions to its Then port. "
                       "Values can be typed directly into node fields or wired from other nodes.")
        usage.setWordWrap(True)
        usage.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 11px;")
        side_layout.addWidget(usage)
        body_layout.addWidget(side)
        layout.addWidget(body, 1)

        self.view.rebuild()
        self.view.fit_all()
        self._update_count()

    # -- actions --------------------------------------------------------------
    def mark_changed(self) -> None:
        self._dirty = True
        self.dirty_label.setText("Unsaved changes")
        self._update_count()

    def _update_count(self) -> None:
        count = len(self.graph.get("nodes", []))
        edges = len(self.graph.get("edges", []))
        self.node_count.setText(f"{count} nodes  \u2022  {edges} links")

    def _add_at_center(self) -> None:
        center = self.view.mapToScene(self.view.viewport().rect().center())
        self.add_node_dialog(center)

    def add_node_dialog(self, scene_pos: QPointF) -> None:
        dialog = NodeSearchDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.chosen:
            item = self.view.add_node(dialog.chosen, scene_pos)
            if item is not None:
                self.view.scene().clearSelection()
                item.setSelected(True)

    def save_and_close(self) -> None:
        self.apply()
        self.accept()

    def apply(self) -> bool:
        if self.graph != self.component.graph:
            self.document.begin_edit("Edit Visual Script")
            self.component.graph = copy.deepcopy(self.graph)
            self.document.touch("graph", inspector=True)
            self._dirty = False
            self.document.log_message.emit("info", "Visual script saved")
            return True
        return False

    def closeEvent(self, event) -> None:
        if self._dirty:
            self.apply()
        super().closeEvent(event)

