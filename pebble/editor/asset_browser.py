"""Asset browser with folders, thumbnails, drag & drop and importing."""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QByteArray, QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QDrag, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QMenu, QSplitter, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..assets import Asset, KIND_COLORS
from .icons import icon
from .theme import COLORS

__all__ = ["AssetBrowser"]

ASSET_MIME = "application/x-pebble-asset"


class AssetList(QListWidget):
    open_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(52, 52))
        self.setGridSize(QSize(78, 82))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListView.Static)
        self.setWordWrap(True)
        self.setSpacing(4)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def startDrag(self, supported_actions) -> None:
        items = self.selectedItems()
        if not items:
            return
        rel = items[0].data(Qt.UserRole)
        if not rel:
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(ASSET_MIME, QByteArray(str(rel).encode("utf-8")))
        mime.setText(str(rel))
        drag.setMimeData(mime)
        pixmap = items[0].icon().pixmap(64, 64)
        if not pixmap.isNull():
            drag.setPixmap(pixmap)
            drag.setHotSpot(pixmap.rect().center())
        drag.exec(Qt.CopyAction)


class AssetBrowser(QWidget):
    open_scene = Signal(str)
    open_script = Signal(str)
    create_sprite = Signal(str)
    project_changed = Signal()

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self._folder = ""
        self._filter = ""
        self._assets: List[Asset] = []
        self.setObjectName("DockBody")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 4, 8, 4)
        self.import_button = QToolButton()
        self.import_button.setIcon(icon("plus", COLORS["text"], 48))
        self.import_button.setToolTip("Import assets...")
        self.import_button.setAutoRaise(True)
        self.import_button.clicked.connect(self.import_assets)
        header_layout.addWidget(self.import_button)
        self.new_script_button = QToolButton()
        self.new_script_button.setIcon(icon("script", COLORS["text"], 48))
        self.new_script_button.setToolTip("New Python script...")
        self.new_script_button.setAutoRaise(True)
        self.new_script_button.clicked.connect(self.create_script)
        header_layout.addWidget(self.new_script_button)
        self.refresh_button = QToolButton()
        self.refresh_button.setIcon(icon("undo", COLORS["text_dim"], 48))
        self.refresh_button.setToolTip("Refresh")
        self.refresh_button.setAutoRaise(True)
        self.refresh_button.clicked.connect(self.refresh)
        header_layout.addWidget(self.refresh_button)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search assets...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        header_layout.addWidget(self.search, 1)
        layout.addWidget(header)

        splitter = QSplitter(Qt.Horizontal)
        self.folder_tree = QTreeWidget()
        self.folder_tree.setHeaderHidden(True)
        self.folder_tree.setIndentation(12)
        self.folder_tree.setFixedWidth(138)
        self.folder_tree.itemSelectionChanged.connect(self._on_folder)
        splitter.addWidget(self.folder_tree)

        self.list = AssetList()
        self.list.itemDoubleClicked.connect(self._on_double_click)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        splitter.addWidget(self.list)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([170, 600])
        layout.addWidget(splitter, 1)

        self.status = QLabel("")
        self.status.setObjectName("Subtle")
        self.status.setContentsMargins(10, 4, 10, 6)
        layout.addWidget(self.status)

        document.project_changed.connect(self.refresh)
        document.scene_replaced.connect(self._update_status)
        self.refresh()

    # -- data -----------------------------------------------------------------
    def refresh(self) -> None:
        try:
            self._assets = self.document.assets.scan()
        except Exception:
            self._assets = []
        self._rebuild_folders()
        self._rebuild_list()
        self._update_status()

    def _rebuild_folders(self) -> None:
        current = self._folder
        self.folder_tree.blockSignals(True)
        self.folder_tree.clear()
        root = QTreeWidgetItem(self.folder_tree)
        root.setText(0, f"  {self.document.project.name}")
        root.setData(0, Qt.UserRole, "")
        root.setIcon(0, icon("folder_open", COLORS["yellow"], 40))
        folders = {}
        for asset in self._assets:
            parts = asset.rel.split("/")[:-1]
            path = ""
            parent = root
            for part in parts:
                path = f"{path}/{part}" if path else part
                key = (id(parent), part)
                if key not in folders:
                    item = QTreeWidgetItem(parent)
                    item.setText(0, part)
                    item.setData(0, Qt.UserRole, path)
                    item.setIcon(0, icon("folder", COLORS["yellow"], 40))
                    folders[key] = item
                parent = folders[key]
        root.setExpanded(True)

        def expand(item):
            item.setExpanded(True)
            for index in range(item.childCount()):
                expand(item.child(index))

        expand(root)
        if current:
            for item in self._walk():
                if item.data(0, Qt.UserRole) == current:
                    item.setSelected(True)
                    break
        else:
            root.setSelected(True)
        self.folder_tree.blockSignals(False)

    def _walk(self):
        def visit(item):
            yield item
            for index in range(item.childCount()):
                yield from visit(item.child(index))

        for index in range(self.folder_tree.topLevelItemCount()):
            yield from visit(self.folder_tree.topLevelItem(index))

    def _on_folder(self) -> None:
        items = self.folder_tree.selectedItems()
        if not items:
            self._folder = ""
        else:
            self._folder = str(items[0].data(0, Qt.UserRole) or "")
        self._rebuild_list()

    def _on_search(self, text: str) -> None:
        self._filter = text.strip().lower()
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        self.list.clear()
        for asset in self._assets:
            if self._folder and not asset.rel.startswith(self._folder + "/"):
                continue
            if self._filter and self._filter not in asset.rel.lower():
                continue
            item = QListWidgetItem(self._icon_for(asset), asset.name)
            item.setData(Qt.UserRole, asset.rel)
            item.setToolTip(f"{asset.rel}\n{asset.kind.title()}  \u2022  {asset.size // 1024} KB")
            item.setSizeHint(QSize(78, 82))
            self.list.addItem(item)

    def _icon_for(self, asset: Asset) -> QIcon:
        if asset.kind == "texture":
            pixmap = self.document.assets.texture(asset.rel)
            if not pixmap.isNull():
                scaled = pixmap.scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                canvas = QPixmap(52, 52)
                canvas.fill(Qt.transparent)
                from PySide6.QtGui import QPainter

                painter = QPainter(canvas)
                painter.drawPixmap((52 - scaled.width()) // 2, (52 - scaled.height()) // 2, scaled)
                painter.end()
                return QIcon(canvas)
        glyph = {
            "audio": "audio", "scene": "scene", "prefab": "prefab",
            "script": "script",
        }.get(asset.kind, "file")
        return icon(glyph, KIND_COLORS.get(asset.kind, COLORS["text_dim"]), 64)

    def _update_status(self) -> None:
        count = len(self._assets)
        textures = sum(1 for a in self._assets if a.kind == "texture")
        self.status.setText(f"{count} assets  \u2022  {textures} images")

    # -- actions --------------------------------------------------------------
    def import_assets(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import Assets", "",
            "Game Assets (*.png *.jpg *.jpeg *.webp *.bmp *.wav *.ogg *.mp3 *.py *.pebbleprefab);;All Files (*)",
        )
        if not files:
            return
        imported = []
        for path in files:
            try:
                sub = "scripts" if path.lower().endswith(".py") else "assets"
                imported.append(self.document.assets.import_file(path, sub))
            except Exception as exc:
                self.document.log_message.emit("error", f"Import failed: {exc}")
        if imported:
            self.document.assets.invalidate()
            self.refresh()
            self.document.log_message.emit("info", f"Imported {len(imported)} asset(s)")
            self.project_changed.emit()

    def create_script(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "New Script", "Script name:")
        if not ok or not name.strip():
            return
        stem = "".join(c for c in name.strip() if c.isalnum() or c in "_-")
        if not stem:
            return
        rel = f"scripts/{stem}.py"
        path = self.document.assets.absolute(rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            self.document.log_message.emit("warn", f"{rel} already exists")
            self.open_script.emit(rel)
            return
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                f'"""Behaviour for {stem}."""\n\n'
                "from pebble import Behaviour, Vec2\n\n\n"
                f"class {stem.capitalize()}(Behaviour):\n"
                '    properties = {"speed": 5.0}\n\n'
                "    def start(self):\n"
                "        pass\n\n"
                "    def update(self, dt):\n"
                "        pass\n"
            )
        self.document.assets.invalidate()
        self.refresh()
        self.open_script.emit(rel)
        self.document.log_message.emit("info", f"Created {rel}")

    def _on_double_click(self, item: QListWidgetItem) -> None:
        rel = item.data(Qt.UserRole)
        if not rel:
            return
        kind = os.path.splitext(rel)[1].lower()
        if kind == ".pebblescene":
            self.open_scene.emit(rel)
        elif kind == ".py":
            self.open_script.emit(rel)
        elif kind == ".pebbleprefab":
            self.document.instantiate_prefab(rel)
        else:
            self.create_sprite.emit(rel)

    def _on_context_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None:
            return
        rel = item.data(Qt.UserRole)
        kind = os.path.splitext(rel)[1].lower()
        menu = QMenu(self)
        if kind == ".pebblescene":
            menu.addAction("Open Scene", lambda: self.open_scene.emit(rel))
            menu.addAction("Set as Start Scene",
                           lambda: self.document.set_start_scene(rel))
        elif kind == ".py":
            menu.addAction("Edit Script", lambda: self.open_script.emit(rel))
            menu.addAction("Attach to Selected Object", lambda: self._attach_script(rel))
        elif kind == ".pebbleprefab":
            menu.addAction("Add to Scene", lambda: self.document.instantiate_prefab(rel))
        elif kind == "texture":
            menu.addAction("Create Sprite in Scene", lambda: self.create_sprite.emit(rel))
        menu.addSeparator()
        menu.addAction("Copy Path", lambda: self._copy_path(rel))
        menu.addAction("Show in Explorer", lambda: self._reveal(rel))
        menu.addSeparator()
        menu.addAction("Delete Asset", lambda: self._delete(rel))
        menu.exec(self.list.viewport().mapToGlobal(position))

    def _attach_script(self, rel: str) -> None:
        obj = self.document.primary_object()
        if obj is None:
            self.document.log_message.emit("warn", "Select an object first")
            return
        from ..components import ScriptComponent

        component = obj.get_component(ScriptComponent)
        if component is None:
            component = self.document.add_component(obj, ScriptComponent)
        if component is not None:
            self.document.set_property(component, "script", rel)
            self.document.log_message.emit("info", f"Attached {os.path.basename(rel)}")

    def _copy_path(self, rel: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.document.assets.absolute(rel))
        self.document.log_message.emit("info", "Asset path copied")

    def _reveal(self, rel: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = self.document.assets.absolute(rel)
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _delete(self, rel: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        answer = QMessageBox.question(
            self, "Delete Asset", f"Delete {rel}?\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        path = self.document.assets.absolute(rel)
        try:
            os.remove(path)
            self.document.assets.invalidate(rel)
            self.refresh()
            self.document.log_message.emit("info", f"Deleted {rel}")
        except Exception as exc:
            self.document.log_message.emit("error", f"Could not delete: {exc}")
