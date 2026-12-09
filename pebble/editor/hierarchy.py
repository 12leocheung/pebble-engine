"""Hierarchy panel: scene tree with drag-reparenting, search and context menu."""

from __future__ import annotations

import os
from typing import Dict, Optional

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMenu, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..components import (
    Camera, MeshRenderer, ParticleEmitter, ScriptComponent, ShapeRenderer,
    SpriteRenderer, TextRenderer, Tilemap, VisualScript,
)
from ..scene import GameObject
from ..ui import UIButton, UIImage, UIPanel, UIText
from .icons import icon
from .theme import COLORS, editor_font

__all__ = ["HierarchyPanel"]


def is_group(obj: GameObject) -> bool:
    """True for an object that only holds children: nothing but its Transform."""
    return bool(obj.children) and all(comp.type_name == "Transform" for comp in obj.components)


def object_icon_name(obj: GameObject) -> str:
    if is_group(obj):
        # An object that only holds others is a folder, not a scene.
        return "folder"
    if obj.get_component(Camera):
        return "camera"
    if obj.get_component(MeshRenderer):
        return "cube"
    if obj.get_component(SpriteRenderer):
        return "sprite"
    if obj.get_component(TextRenderer):
        return "text"
    if obj.get_component(Tilemap):
        return "tilemap"
    if obj.get_component(ParticleEmitter):
        return "particles"
    if obj.get_component(ShapeRenderer):
        return "shape"
    if any(obj.get_component(t) for t in (UIPanel, UIImage, UIText, UIButton)):
        return "ui"
    return "scene"


# The kind filter above the tree.  Each entry is a label and the key stored on
# every item, so filtering never has to look the object up again.
FILTERS = (
    ("All objects", ""),
    ("3D meshes", "mesh"),
    ("Sprites", "sprite"),
    ("Cameras", "camera"),
    ("UI", "ui"),
    ("Particles", "particles"),
    ("Scripts", "script"),
)


def object_kinds(obj: GameObject) -> str:
    """The filter keys an object matches, joined with ``|``."""
    kinds = []
    if obj.get_component(MeshRenderer):
        kinds.append("mesh")
    if obj.get_component(SpriteRenderer):
        kinds.append("sprite")
    if obj.get_component(Camera):
        kinds.append("camera")
    if any(obj.get_component(t) for t in (UIPanel, UIImage, UIText, UIButton)):
        kinds.append("ui")
    if obj.get_component(ParticleEmitter):
        kinds.append("particles")
    if obj.get_component(ScriptComponent) or obj.get_component(VisualScript):
        kinds.append("script")
    return "|".join(kinds)


class HierarchyTree(QTreeWidget):
    reparent_requested = Signal(str, str)  # child id, parent id ("" for root)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HierarchyTree")
        self.setHeaderHidden(True)
        self.setIndentation(16)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    # -- tree drawing ---------------------------------------------------------
    @staticmethod
    def _depth(index) -> int:
        depth = 0
        parent = index.parent()
        while parent.isValid():
            depth += 1
            parent = parent.parent()
        return depth

    def _has_sibling(self, index) -> bool:
        return index.row() < index.model().rowCount(index.parent()) - 1

    def _ancestor_has_sibling(self, index, level: int) -> bool:
        node = index
        for _ in range(self._depth(index) - level):
            node = node.parent()
        return self._has_sibling(node)

    def drawBranches(self, painter, rect, index) -> None:
        """Guide lines and disclosure arrows, drawn by hand.

        The default branch is a bare triangle with nothing joining it to its
        parent.  Here every child is tied to its parent's column with an elbow
        and a short guide, and anything that can be folded gets a triangle, so
        the shape of the scene is visible at a glance.
        """
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        indent = self.indentation()
        depth = self._depth(index)
        middle = rect.top() + rect.height() // 2
        has_children = index.model().rowCount(index) > 0
        has_sibling = self._has_sibling(index)

        painter.setPen(QPen(QColor(COLORS["text_faint"]), 1))
        # Guides for the ancestors that still have rows below them.
        for level in range(max(0, depth - 1)):
            if self._ancestor_has_sibling(index, level):
                x = level * indent + indent // 2
                painter.drawLine(x, rect.top(), x, rect.bottom())

        if depth > 0:
            x_parent = (depth - 1) * indent + indent // 2
            bottom = rect.bottom() if has_sibling else middle
            painter.drawLine(x_parent, rect.top(), x_parent, bottom)
            painter.drawLine(x_parent, middle, rect.right(), middle)

        if has_children:
            x = depth * indent + indent // 2
            painter.drawLine(x, middle, x, rect.bottom())
            self._draw_arrow(painter, x, middle, self.isExpanded(index))
        painter.restore()

    @staticmethod
    def _draw_arrow(painter, x: int, y: int, expanded: bool) -> None:
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["text"]))
        path = QPainterPath(QPointF(x - 4.5, y - 5.5))
        if expanded:
            path.lineTo(QPointF(x + 4.5, y - 5.5))
            path.lineTo(QPointF(x, y + 3.5))
        else:
            path.lineTo(QPointF(x + 3.5, y))
            path.lineTo(QPointF(x - 4.5, y + 5.5))
        path.closeSubpath()
        painter.drawPath(path)
        painter.restore()

    def mousePressEvent(self, event) -> None:
        """Clicking the disclosure arrow folds the branch."""
        if event.button() == Qt.LeftButton:
            point = event.position().toPoint()
            index = self.indexAt(QPoint(self.viewport().width() - 4, point.y()))
            if index.isValid() and self.model().rowCount(index) > 0:
                arrow_x = self._depth(index) * self.indentation() + self.indentation() // 2
                if abs(point.x() - arrow_x) <= 8:
                    self.setExpanded(index, not self.isExpanded(index))
                    event.accept()
                    return
        super().mousePressEvent(event)

    def dropEvent(self, event) -> None:
        target = self.itemAt(event.position().toPoint())
        selected = self.selectedItems()
        if not selected:
            return
        parent_id = ""
        if target is not None:
            target_id = target.data(0, Qt.UserRole)
            if target_id:
                parent_id = target_id
        child_id = selected[0].data(0, Qt.UserRole)
        if child_id:
            self.reparent_requested.emit(child_id, parent_id)
            event.acceptProposedAction()
        else:
            event.ignore()


class HierarchyPanel(QWidget):
    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self._updating = False
        self._expanded: set = set()
        self._filter = ""
        self._items: Dict[str, QTreeWidgetItem] = {}
        self.setObjectName("DockBody")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 6, 8, 6)
        self.add_button = QToolButton()
        self.add_button.setIcon(icon("plus", COLORS["text"], 48))
        self.add_button.setToolTip("Create object")
        self.add_button.setAutoRaise(True)
        self.add_button.clicked.connect(self._show_create_menu)
        header_layout.addWidget(self.add_button)
        self.duplicate_button = QToolButton()
        self.duplicate_button.setIcon(icon("duplicate", COLORS["text"], 48))
        self.duplicate_button.setToolTip("Duplicate (Ctrl+D)")
        self.duplicate_button.setAutoRaise(True)
        self.duplicate_button.clicked.connect(document.duplicate_selected)
        header_layout.addWidget(self.duplicate_button)
        self.delete_button = QToolButton()
        self.delete_button.setIcon(icon("trash", COLORS["text"], 48))
        self.delete_button.setToolTip("Delete")
        self.delete_button.setAutoRaise(True)
        self.delete_button.clicked.connect(document.delete_selected)
        header_layout.addWidget(self.delete_button)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search objects...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_filter)
        header_layout.addWidget(self.search, 1)
        layout.addWidget(header)

        filter_row = QWidget()
        filter_layout = QHBoxLayout(filter_row)
        filter_layout.setContentsMargins(10, 0, 8, 6)
        filter_layout.setSpacing(6)
        self.kind_filter = QComboBox()
        self.kind_filter.addItems([label for label, _key in FILTERS])
        self.kind_filter.setToolTip("Show only one kind of object")
        self.kind_filter.currentIndexChanged.connect(lambda _index: self._apply_filter())
        filter_layout.addWidget(self.kind_filter, 1)
        layout.addWidget(filter_row)

        self.tree = HierarchyTree()
        self.tree.setIconSize(QSize(18, 18))
        self.tree.itemSelectionChanged.connect(self._on_selection)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.reparent_requested.connect(self._on_reparent)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.tree.itemExpanded.connect(self._on_expanded)
        self.tree.itemCollapsed.connect(self._on_collapsed)
        layout.addWidget(self.tree, 1)

        document.hierarchy_changed.connect(self.rebuild)
        document.scene_replaced.connect(self.rebuild)
        document.selection_changed.connect(self._sync_selection)
        document.play_state_changed.connect(lambda _s: self.rebuild())
        self.rebuild()

    # -- building -------------------------------------------------------------
    def rebuild(self) -> None:
        self._updating = True
        self.tree.clear()
        self._items = {}
        scene = self.document.display_scene
        if scene is not None:
            for root in scene.objects:
                self._add_object(self.tree, root)
        self._updating = False
        self._sync_selection()
        self._apply_filter()

    def _add_object(self, parent, obj: GameObject):
        item = QTreeWidgetItem(parent)
        item.setText(0, obj.name)
        item.setData(0, Qt.UserRole, obj.id)
        item.setData(0, Qt.UserRole + 1, object_kinds(obj))
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled | Qt.ItemIsDropEnabled)
        item.setCheckState(0, Qt.Checked if obj.active else Qt.Unchecked)
        item.setIcon(0, icon(object_icon_name(obj), COLORS["text_dim"], 48))
        if obj.tag != "Untagged":
            item.setToolTip(0, f"Tag: {obj.tag}")
        self._items[obj.id] = item
        for child in obj.children:
            self._add_object(item, child)
        # Only the branches the user opened are expanded, so a big scene opens
        # as a short list of top-level objects instead of a wall of rows.
        item.setExpanded(obj.id in self._expanded)
        return item

    def _on_expanded(self, item: QTreeWidgetItem) -> None:
        if self._updating:
            return
        object_id = item.data(0, Qt.UserRole)
        if object_id:
            self._expanded.add(object_id)

    def _on_collapsed(self, item: QTreeWidgetItem) -> None:
        if self._updating:
            return
        object_id = item.data(0, Qt.UserRole)
        if object_id:
            self._expanded.discard(object_id)

    # -- selection ------------------------------------------------------------
    def _sync_selection(self) -> None:
        if self._updating:
            return
        self._updating = True
        selected = set(self.document.selection)
        for object_id, item in self._items.items():
            item.setSelected(object_id in selected)
        primary = self.document.primary_object()
        if primary is not None and primary.id in self._items:
            item = self._items[primary.id]
            # Open the branches above it, so a selected child is never hidden
            # inside a collapsed parent.
            parent = item.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()
            self.tree.scrollToItem(item)
        self._updating = False

    def _on_selection(self) -> None:
        if self._updating:
            return
        ids = [item.data(0, Qt.UserRole) for item in self.tree.selectedItems()]
        self.document.select([i for i in ids if i])

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating:
            return
        object_id = item.data(0, Qt.UserRole)
        obj = self.document.scene.find_by_id(object_id)
        if obj is None:
            return
        active = item.checkState(0) == Qt.Checked
        if active != obj.active:
            self.document.set_object_active(obj, active)

    def _on_double_click(self, item: QTreeWidgetItem, column: int) -> None:
        object_id = item.data(0, Qt.UserRole)
        obj = self.document.scene.find_by_id(object_id)
        if obj is None:
            return
        name, ok = QInputDialog.getText(self, "Rename Object", "Name:", text=obj.name)
        if ok and name.strip():
            self.document.rename_object(obj, name.strip())

    def _on_reparent(self, child_id: str, parent_id: str) -> None:
        child = self.document.scene.find_by_id(child_id)
        parent = self.document.scene.find_by_id(parent_id) if parent_id else None
        if child is not None:
            self.document.set_parent(child, parent)
            if parent is not None:
                self._expanded.add(parent.id)
            self.rebuild()

    def _on_filter(self, text: str) -> None:
        self._filter = text.strip().lower()
        self._apply_filter()

    def _apply_filter(self) -> None:
        index = self.kind_filter.currentIndex()
        kind = FILTERS[index][1] if 0 <= index < len(FILTERS) else ""
        text = self._filter
        if not text and not kind:
            for item in self._items.values():
                item.setHidden(False)
            return

        def visit(item: QTreeWidgetItem) -> bool:
            match = True
            if text:
                # The tag counts as a name too, so "coin" finds every pickup.
                tag = item.toolTip(0)
                match = text in item.text(0).lower() or (bool(tag) and text in tag.lower())
            if match and kind:
                match = kind in str(item.data(0, Qt.UserRole + 1) or "").split("|")
            child_match = False
            for child_index in range(item.childCount()):
                child_match = visit(item.child(child_index)) or child_match
            item.setHidden(not (match or child_match))
            if child_match:
                item.setExpanded(True)
            return match or child_match

        for root_index in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(root_index))

    # -- menus ----------------------------------------------------------------
    def _show_create_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Empty Object", lambda: self.document.create_object("GameObject"))
        menu.addAction("Sprite", lambda: self._create_with("Sprite", "sprite"))
        menu.addAction("Text", lambda: self._create_with("Text", "text"))
        menu.addAction("Camera", lambda: self._create_with("Camera", "camera"))
        menu.addAction("UI Canvas", lambda: self._create_with("Canvas", "canvas"))
        menu.addAction("Particle Emitter", lambda: self._create_with("Particles", "particles"))
        menu.exec(self.add_button.mapToGlobal(self.add_button.rect().bottomLeft()))

    def _create_with(self, name: str, kind: str) -> None:
        obj = self.document.create_object(name)
        if obj is None:
            return
        from ..components import Camera, ParticleEmitter, TextRenderer
        from ..ui import Canvas

        if kind == "sprite":
            obj.add_component(SpriteRenderer)
        elif kind == "text":
            obj.add_component(TextRenderer)
        elif kind == "camera":
            obj.add_component(Camera)
        elif kind == "particles":
            obj.add_component(ParticleEmitter)
        elif kind == "canvas":
            obj.add_component(Canvas)
            obj.name = "Canvas"
        self.document.touch("create", hierarchy=True, inspector=True)

    def _on_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        menu = QMenu(self)
        if item is not None:
            object_id = item.data(0, Qt.UserRole)
            obj = self.document.scene.find_by_id(object_id)
            if obj is not None and obj.id not in self.document.selection:
                self.document.select([obj.id])
            menu.addAction("Rename", lambda: self._on_double_click(item, 0))
            menu.addAction("Duplicate", self.document.duplicate_selected)
            menu.addAction("Focus", lambda: self.window().scene_view.canvas.focus_selected()
                           if hasattr(self.window(), "scene_view") else None)
            menu.addSeparator()
            menu.addAction("Save as Prefab...", self._save_prefab)
            menu.addSeparator()
            menu.addAction("Delete", self.document.delete_selected)
        else:
            menu.addAction("Create Empty Object", lambda: self.document.create_object("GameObject"))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _save_prefab(self) -> None:
        obj = self.document.primary_object()
        if obj is None:
            return
        name, ok = QInputDialog.getText(self, "Save Prefab", "Prefab name:",
                                       text=obj.name.replace(" ", "_"))
        if ok and name.strip():
            self.document.save_prefab(obj, f"assets/{name.strip()}.pebbleprefab")
