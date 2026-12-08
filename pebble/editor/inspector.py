"""Inspector panel: edits the selected object and its components."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
    QScrollArea, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from ..component_registry import component_categories
from ..components import ScriptComponent, SpriteAnimator, SpriteRenderer, Tilemap, VisualScript
from ..math2d import Color, Vec2
from ..physics import Collider
from ..scene import Component, GameObject, Property, Transform
from ..scripting import key_names
from .icons import icon
from .theme import COLORS, editor_font

__all__ = ["InspectorPanel"]

ASSET_KIND_MAP = {
    "texture": "texture", "audio": "audio", "scene": "scene",
    "prefab": "prefab", "script": "script", "any": None,
}


class Vec2Editor(QWidget):
    valueChanged = Signal(object)

    def __init__(self, value: Vec2, step: float = 0.1, decimals: int = 3,
                 minimum: float = -1e6, maximum: float = 1e6, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.x_spin = self._spin(value.x, step, decimals, minimum, maximum)
        self.y_spin = self._spin(value.y, step, decimals, minimum, maximum)
        layout.addWidget(self._axis_label("X"))
        layout.addWidget(self.x_spin, 1)
        layout.addWidget(self._axis_label("Y"))
        layout.addWidget(self.y_spin, 1)
        self.x_spin.valueChanged.connect(self._emit)
        self.y_spin.valueChanged.connect(self._emit)

    def _spin(self, value, step, decimals, minimum, maximum) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setSingleStep(step)
        spin.setKeyboardTracking(False)
        spin.setValue(float(value))
        spin.setMinimumWidth(58)
        return spin

    def _axis_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 10px;")
        return label

    def value(self) -> Vec2:
        return Vec2(self.x_spin.value(), self.y_spin.value())

    def set_value(self, value: Vec2) -> None:
        with QSignalBlocker(self.x_spin), QSignalBlocker(self.y_spin):
            self.x_spin.setValue(value.x)
            self.y_spin.setValue(value.y)

    def _emit(self) -> None:
        self.valueChanged.emit(self.value())


class ColorButton(QPushButton):
    colorChanged = Signal(object)

    def __init__(self, color: Color, parent=None):
        super().__init__(parent)
        self.color = color.copy()
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(25)
        self._refresh()
        self.clicked.connect(self._pick)

    def _refresh(self) -> None:
        hex_color = self.color.to_hex(False)
        luminance = 0.2126 * self.color.r + 0.7152 * self.color.g + 0.0722 * self.color.b
        text = "#10141a" if luminance > 0.55 else "#f2f6fb"
        alpha = int(round(self.color.a * 255))
        self.setText(f"{hex_color.upper()}   A {alpha}")
        self.setStyleSheet(
            f"QPushButton {{ background-color: {hex_color}; color: {text};"
            " border-radius: 5px; padding: 2px 8px; font-size: 11px; text-align: left; }"
        )

    def _pick(self) -> None:
        initial = QColor.fromRgbF(self.color.r, self.color.g, self.color.b, self.color.a)
        chosen = QColorDialog.getColor(initial, self, "Select Color",
                                       QColorDialog.ShowAlphaChannel)
        if chosen.isValid():
            self.set_color(Color(chosen.redF(), chosen.greenF(), chosen.blueF(), chosen.alphaF()))

    def set_color(self, color: Color) -> None:
        self.color = color.copy()
        self._refresh()

    def value(self) -> Color:
        return self.color.copy()


class AssetPicker(QWidget):
    valueChanged = Signal(str)

    def __init__(self, document, kind: str, value: str, parent=None):
        super().__init__(parent)
        self.document = document
        self.kind = kind
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.combo = QComboBox()
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(8)
        self.browse = QToolButton()
        self.browse.setText("...")
        self.browse.setToolTip("Import an asset")
        layout.addWidget(self.combo, 1)
        layout.addWidget(self.browse)
        self._populate(value)
        self.combo.currentIndexChanged.connect(self._emit)
        self.browse.clicked.connect(self._browse)

    def _populate(self, value: str) -> None:
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("(None)", "")
        wanted = ASSET_KIND_MAP.get(self.kind)
        seen = {""}
        try:
            assets = self.document.assets.scan()
        except Exception:
            assets = []
        for asset in assets:
            if wanted and asset.kind != wanted:
                continue
            self.combo.addItem(icon(
                {"texture": "image", "audio": "audio", "script": "script",
                 "prefab": "prefab", "scene": "scene"}.get(asset.kind, "file"),
                COLORS["text_dim"], 32), asset.rel, asset.rel)
            seen.add(asset.rel)
        if value and value not in seen:
            self.combo.addItem(icon("warning", COLORS["red"], 32), f"Missing: {value}", value)
        index = self.combo.findData(value)
        self.combo.setCurrentIndex(max(0, index))
        self.combo.blockSignals(False)

    def value(self) -> str:
        return str(self.combo.currentData() or "")

    def _emit(self) -> None:
        self.valueChanged.emit(self.value())

    def _browse(self) -> None:
        filters = {
            "texture": "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
            "audio": "Audio (*.wav *.ogg *.mp3 *.flac)",
            "script": "Python (*.py)",
            "scene": "Scenes (*.pebblescene)",
            "prefab": "Prefabs (*.pebbleprefab)",
        }
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Asset", "", filters.get(self.kind, "All Files (*)")
        )
        if not path:
            return
        try:
            sub = "scripts" if path.lower().endswith(".py") else "assets"
            rel = self.document.assets.import_file(path, sub)
        except Exception as exc:
            self.document.log_message.emit("error", f"Import failed: {exc}")
            return
        self.document.assets.invalidate()
        current = self.value()
        self._populate(rel)
        self.valueChanged.emit(rel)
        self.document.project_changed.emit()


class ObjectPicker(QComboBox):
    def __init__(self, document, value: Optional[GameObject], parent=None):
        super().__init__(parent)
        self.document = document
        self.addItem("(None)", "")
        for obj in document.display_scene.iter_objects():
            self.addItem(icon("scene", COLORS["text_dim"], 32), obj.name, obj.id)
        index = self.findData(value.id if value is not None else "")
        self.setCurrentIndex(max(0, index))

    def object_value(self) -> Optional[GameObject]:
        object_id = str(self.currentData() or "")
        return self.document.display_scene.find_by_id(object_id) if object_id else None


class InspectorPanel(QWidget):
    open_graph = Signal(object)
    edit_animation = Signal(object)
    edit_tiles = Signal(object)
    edit_collider = Signal(object)
    open_script = Signal(str)
    create_script = Signal()

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self._building = False
        self.setObjectName("DockBody")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("DockBody")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(10, 4, 10, 14)
        self.content_layout.setSpacing(9)
        self.content_layout.addStretch(1)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)

        document.selection_changed.connect(self.rebuild)
        document.scene_replaced.connect(self.rebuild)
        document.play_state_changed.connect(lambda _s: self.rebuild())
        document.project_changed.connect(self.rebuild)
        self.rebuild()

    # -- helpers --------------------------------------------------------------
    def _clear(self) -> None:
        while self.content_layout.count() > 1:
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _label(self, text: str, dim: bool = False) -> QLabel:
        label = QLabel(text)
        if dim:
            label.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 11px;")
        return label

    def _row(self, layout: QVBoxLayout, label_text: str, widget: QWidget,
             tooltip: str = "") -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(label_text)
        label.setFixedWidth(104)
        label.setStyleSheet(f"color: {COLORS['text_dim']};")
        if tooltip:
            label.setToolTip(tooltip)
        row.addWidget(label)
        row.addWidget(widget, 1)
        layout.addLayout(row)

    def _separator(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("HSeparator")
        frame.setFixedHeight(1)
        return frame

    def _playing(self) -> bool:
        return self.document.is_playing

    # -- build ----------------------------------------------------------------
    def rebuild(self) -> None:
        if not self:
            return
        self._building = True
        try:
            self._clear()
            if self._playing():
                badge = QLabel("PLAY MODE  \u2022  changes are temporary")
                badge.setStyleSheet(
                    f"background: {COLORS['green']}22; color: {COLORS['green']};"
                    "border: 1px solid #67d39155; border-radius: 6px; padding: 6px 9px; font-weight: 600;"
                )
                self.content_layout.insertWidget(self.content_layout.count() - 1, badge)
            objects = self.document.selected_objects()
            if not objects:
                empty = QLabel("Nothing selected\n\nSelect an object in the scene or hierarchy "
                               "to inspect its components.")
                empty.setStyleSheet(f"color: {COLORS['text_faint']}; padding: 18px 8px;")
                empty.setWordWrap(True)
                empty.setAlignment(Qt.AlignCenter)
                self.content_layout.insertWidget(self.content_layout.count() - 1, empty)
                return
            obj = objects[0]
            if len(objects) > 1:
                note = self._label(f"{len(objects)} objects selected \u2014 editing {obj.name}", True)
                self.content_layout.insertWidget(self.content_layout.count() - 1, note)
            self._build_header(obj)
            for component in list(obj.components):
                if isinstance(component, Transform):
                    self._build_component_card(obj, component, transform=True)
                else:
                    self._build_component_card(obj, component)
            self._build_add_component(obj)
        finally:
            self._building = False

    def _build_header(self, obj: GameObject) -> None:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(7)
        top = QHBoxLayout()
        name_edit = QLineEdit(obj.name)
        name_edit.setReadOnly(self._playing())
        name_edit.setStyleSheet("font-weight: 600;")
        name_edit.editingFinished.connect(lambda: self._rename(obj, name_edit))
        top.addWidget(name_edit, 1)
        active = QCheckBox("Active")
        active.setChecked(bool(obj.active))
        active.setEnabled(not self._playing())
        active.toggled.connect(lambda checked: self._set_active(obj, checked))
        top.addWidget(active)
        layout.addLayout(top)

        badge = QLabel(f"ID {obj.id}   \u2022   {len(obj.components)} components")
        badge.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 10px;")
        layout.addWidget(badge)

        row = QHBoxLayout()
        tag_edit = QLineEdit(obj.tag or "Untagged")
        tag_edit.setReadOnly(self._playing())
        tag_edit.editingFinished.connect(lambda: self._set_tag(obj, tag_edit.text()))
        tag_label = QLabel("Tag")
        tag_label.setFixedWidth(36)
        tag_label.setStyleSheet(f"color: {COLORS['text_dim']};")
        row.addWidget(tag_label)
        row.addWidget(tag_edit, 1)
        layer_label = QLabel("Layer")
        layer_label.setStyleSheet(f"color: {COLORS['text_dim']};")
        layer = QSpinBox()
        layer.setRange(0, 31)
        layer.setValue(int(obj.layer))
        layer.setEnabled(not self._playing())
        layer.valueChanged.connect(lambda value: self._set_layer(obj, value))
        row.addWidget(layer_label)
        row.addWidget(layer)
        layout.addLayout(row)
        self.content_layout.insertWidget(self.content_layout.count() - 1, card)

    def _rename(self, obj: GameObject, field: QLineEdit) -> None:
        if self._building:
            return
        self.document.rename_object(obj, field.text().strip())

    def _set_active(self, obj: GameObject, checked: bool) -> None:
        if self._building:
            return
        self.document.set_object_active(obj, checked)

    def _set_tag(self, obj: GameObject, tag: str) -> None:
        if self._building or self._playing():
            return
        tag = tag.strip() or "Untagged"
        if tag == obj.tag:
            return
        self.document.begin_edit("Change Tag")
        obj.tag = tag
        self.document.touch("tag", hierarchy=True)

    def _set_layer(self, obj: GameObject, value: int) -> None:
        if self._building or self._playing():
            return
        if value == obj.layer:
            return
        self.document.begin_edit("Change Layer")
        obj.layer = int(value)
        self.document.touch("layer", hierarchy=True)

    def _build_component_card(self, obj: GameObject, comp: Component,
                              transform: bool = False) -> None:
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 8)
        card_layout.setSpacing(6)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)
        toggle = QToolButton()
        toggle.setObjectName("CardToggle")
        toggle.setCheckable(True)
        toggle.setChecked(True)
        toggle.setIcon(icon("chevron_down", COLORS["text_dim"], 32))
        toggle.setAutoRaise(True)
        header_layout.addWidget(toggle)

        glyph = icon(getattr(comp, "icon", "component"), COLORS["accent"], 36)
        icon_label = QLabel()
        icon_label.setPixmap(glyph.pixmap(16, 16))
        header_layout.addWidget(icon_label)

        title = QLabel(comp.label)
        title.setStyleSheet("font-weight: 600;")
        header_layout.addWidget(title)
        header_layout.addStretch(1)

        if not transform:
            enabled = QCheckBox()
            enabled.setToolTip("Component enabled")
            enabled.setChecked(bool(comp.enabled))
            enabled.setEnabled(not self._playing())
            enabled.toggled.connect(lambda checked, c=comp: self._toggle_enabled(c, checked))
            header_layout.addWidget(enabled)

        menu_button = QToolButton()
        menu_button.setText("\u22ef")
        menu_button.setAutoRaise(True)
        menu = QMenu(menu_button)
        menu.addAction("Reset Component", lambda: self._reset_component(comp))
        remove = menu.addAction("Remove Component",
                                lambda: self.document.remove_component(comp))
        remove.setEnabled(comp.removable and not self._playing() and not transform)
        menu_button.setMenu(menu)
        menu_button.setPopupMode(QToolButton.InstantPopup)
        header_layout.addWidget(menu_button)
        card_layout.addWidget(header)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(2, 2, 2, 2)
        body_layout.setSpacing(6)
        card_layout.addWidget(body)
        toggle.toggled.connect(body.setVisible)

        self._build_rows(obj, comp, body_layout, transform)
        self.content_layout.insertWidget(self.content_layout.count() - 1, card)

    def _toggle_enabled(self, comp: Component, checked: bool) -> None:
        if self._building:
            return
        self.document.begin_edit("Toggle Component")
        comp.enabled = bool(checked)
        self.document.touch("component", inspector=True)

    def _reset_component(self, comp: Component) -> None:
        if self._playing():
            return
        self.document.begin_edit("Reset Component")
        comp.reset()
        self.document.touch("component", inspector=True)

    def _build_rows(self, obj: GameObject, comp: Component, layout: QVBoxLayout,
                    transform: bool) -> None:
        if not comp.PROPS and not isinstance(comp, (VisualScript, ScriptComponent)):
            note = self._label("This component has no editable properties.", True)
            layout.addWidget(note)

        animator = comp if isinstance(comp, SpriteAnimator) else None

        for prop in comp.PROPS:
            value = getattr(comp, prop.name, prop.default)
            if isinstance(comp, SpriteAnimator) and prop.name == "clip":
                options = comp.clip_names()
                self._add_enum_row(layout, comp, prop, value, options or [str(value)])
                continue
            if prop.kind == "button":
                button = QPushButton(prop.label)
                button.clicked.connect(lambda _=False, p=prop: getattr(comp, p.name, lambda: None)())
                layout.addWidget(button)
                continue
            if prop.kind == "float":
                spin = QDoubleSpinBox()
                spin.setDecimals(3)
                spin.setRange(prop.min if prop.min is not None else -1e6,
                              prop.max if prop.max is not None else 1e6)
                spin.setSingleStep(prop.step or 0.1)
                spin.setKeyboardTracking(False)
                spin.setSuffix(prop.suffix)
                spin.setValue(float(value or 0.0))
                spin.valueChanged.connect(
                    lambda v, c=comp, p=prop: self._apply(c, p, float(v)))
                self._row(layout, prop.label, spin, prop.tooltip)
            elif prop.kind == "int":
                spin = QSpinBox()
                spin.setRange(int(prop.min if prop.min is not None else -1_000_000),
                              int(prop.max if prop.max is not None else 1_000_000))
                spin.setKeyboardTracking(False)
                spin.setValue(int(value or 0))
                spin.valueChanged.connect(
                    lambda v, c=comp, p=prop: self._apply(c, p, int(v)))
                self._row(layout, prop.label, spin, prop.tooltip)
            elif prop.kind == "bool":
                check = QCheckBox()
                check.setChecked(bool(value))
                check.toggled.connect(
                    lambda v, c=comp, p=prop: self._apply(c, p, bool(v)))
                self._row(layout, prop.label, check, prop.tooltip)
            elif prop.kind == "str":
                field = QLineEdit(str(value or ""))
                field.setReadOnly(self._playing())
                field.editingFinished.connect(
                    lambda c=comp, p=prop, f=field: self._apply(c, p, f.text()))
                self._row(layout, prop.label, field, prop.tooltip)
            elif prop.kind == "text":
                field = QPlainTextEdit(str(value or ""))
                field.setFixedHeight(70)
                field.setReadOnly(self._playing())
                field.textChanged.connect(
                    lambda c=comp, p=prop, f=field: self._apply(c, p, f.toPlainText(), coalesce=True))
                self._row(layout, prop.label, field, prop.tooltip)
            elif prop.kind == "color":
                button = ColorButton(value if isinstance(value, Color) else Color.white())
                button.setEnabled(not self._playing())
                button.colorChanged.connect(
                    lambda color, c=comp, p=prop: self._apply(c, p, color, coalesce=True))
                self._row(layout, prop.label, button, prop.tooltip)
            elif prop.kind == "vec2":
                editor = Vec2Editor(value if isinstance(value, Vec2) else Vec2(),
                                    step=prop.step or 0.1,
                                    minimum=prop.min if prop.min is not None else -1e6,
                                    maximum=prop.max if prop.max is not None else 1e6)
                editor.setEnabled(not self._playing())
                editor.valueChanged.connect(
                    lambda vec, c=comp, p=prop: self._apply(c, p, vec, coalesce=True))
                self._row(layout, prop.label, editor, prop.tooltip)
            elif prop.kind == "enum":
                self._add_enum_row(layout, comp, prop, value,
                                   [str(o) for o in prop.options])
            elif prop.kind == "asset":
                picker = AssetPicker(self.document, prop.asset_type, str(value or ""))
                picker.setEnabled(not self._playing())
                picker.valueChanged.connect(
                    lambda rel, c=comp, p=prop: self._apply(c, p, rel))
                self._row(layout, prop.label, picker, prop.tooltip)
            elif prop.kind == "object":
                combo = ObjectPicker(self.document, value if isinstance(value, GameObject) else None)
                combo.setEnabled(not self._playing())
                combo.currentIndexChanged.connect(
                    lambda _i, c=comp, p=prop, cb=combo: self._apply(c, p, cb.object_value()))
                self._row(layout, prop.label, combo, prop.tooltip)

        if animator is not None:
            manage = QPushButton("Manage Animation Clips...")
            manage.setEnabled(not self._playing())
            manage.clicked.connect(lambda: self.edit_animation.emit(animator))
            layout.addWidget(manage)
        if isinstance(comp, Collider):
            self._build_collider_tools(obj, comp, layout)
        if isinstance(comp, Tilemap):
            edit = QPushButton("Edit Tilemap...")
            edit.setEnabled(not self._playing())
            edit.clicked.connect(lambda: self.edit_tiles.emit(comp))
            layout.addWidget(edit)
            note = self._label(f"Grid: {comp.columns} x {comp.rows} tiles", True)
            layout.addWidget(note)
        if isinstance(comp, VisualScript):
            count = len(comp.graph.get("nodes", [])) if isinstance(comp.graph, dict) else 0
            note = self._label(f"{count} nodes in graph", True)
            layout.addWidget(note)
            button = QPushButton("Open Visual Script Editor")
            button.setObjectName("Primary")
            button.setEnabled(not self._playing())
            button.clicked.connect(lambda: self.open_graph.emit(comp))
            layout.addWidget(button)
        if isinstance(comp, ScriptComponent):
            open_button = QPushButton("Open Code Editor")
            open_button.setEnabled(not self._playing() and bool(comp.script))
            open_button.clicked.connect(lambda: self.open_script.emit(comp.script))
            layout.addWidget(open_button)
            self._build_script_properties(comp, layout)

    def _build_collider_tools(self, obj: GameObject, comp: Collider,
                             layout: QVBoxLayout) -> None:
        size = comp.size_vec()
        note = QLabel(f"World size: {size.x:.2f} x {size.y:.2f} units")
        note.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 10px;")
        layout.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(6)
        edit = QPushButton("Edit Shape in Scene")
        edit.setToolTip("Drag the collider handles in the Scene view. Esc finishes.")
        edit.setEnabled(not self._playing())
        edit.clicked.connect(lambda: self.edit_collider.emit(comp))
        row.addWidget(edit)
        fit = QPushButton("Fit to Sprite")
        fit.setToolTip("Resize the collider to the sprite art. The sprite itself does not change.")
        fit.setEnabled(not self._playing() and obj.get_component(SpriteRenderer) is not None)
        fit.clicked.connect(lambda: self.document.fit_collider_to_sprite(comp))
        row.addWidget(fit)
        layout.addLayout(row)

    def _build_script_properties(self, comp: ScriptComponent, layout: QVBoxLayout) -> None:
        layout.addWidget(self._separator())
        title = QLabel("SCRIPT PROPERTIES")
        title.setStyleSheet(
            f"color: {COLORS['text_faint']}; font-size: 10px; font-weight: 700; letter-spacing: 1px;"
        )
        layout.addWidget(title)
        if not comp.script:
            layout.addWidget(self._label("Choose a script to expose its properties.", True))
            return
        try:
            from ..scripting import peek_script_class

            cls = peek_script_class(comp.script, self.document.project.root)
        except Exception:
            cls = None
        declared = getattr(cls, "properties", None) if cls is not None else None
        if not isinstance(declared, dict) or not declared:
            layout.addWidget(self._label("This script declares no properties. Add a "
                                         "'properties = {\"speed\": 5.0}' dict to expose values.", True))
            return
        for name, default in declared.items():
            if isinstance(default, bool):
                prop = Property(name, "bool", default)
            elif isinstance(default, int):
                prop = Property(name, "int", default)
            elif isinstance(default, float):
                prop = Property(name, "float", default, step=0.1)
            elif isinstance(default, Color):
                prop = Property(name, "color", default)
            elif isinstance(default, Vec2):
                prop = Property(name, "vec2", default)
            else:
                prop = Property(name, "str", str(default))
            value = comp.values.get(name, prop.default)
            widget = None
            if prop.kind == "float":
                widget = QDoubleSpinBox()
                widget.setRange(-1e6, 1e6)
                widget.setDecimals(3)
                widget.setSingleStep(0.1)
                widget.setKeyboardTracking(False)
                widget.setValue(float(value))
                widget.valueChanged.connect(
                    lambda v, c=comp, n=name: self._apply_script(c, n, float(v)))
            elif prop.kind == "int":
                widget = QSpinBox()
                widget.setRange(-1_000_000, 1_000_000)
                widget.setKeyboardTracking(False)
                widget.setValue(int(value))
                widget.valueChanged.connect(
                    lambda v, c=comp, n=name: self._apply_script(c, n, int(v)))
            elif prop.kind == "bool":
                widget = QCheckBox()
                widget.setChecked(bool(value))
                widget.toggled.connect(
                    lambda v, c=comp, n=name: self._apply_script(c, n, bool(v)))
            elif prop.kind == "color":
                widget = ColorButton(value if isinstance(value, Color) else Color.white())
                widget.colorChanged.connect(
                    lambda v, c=comp, n=name: self._apply_script(c, n, v, coalesce=True))
            elif prop.kind == "vec2":
                widget = Vec2Editor(value if isinstance(value, Vec2) else Vec2())
                widget.valueChanged.connect(
                    lambda v, c=comp, n=name: self._apply_script(c, n, v, coalesce=True))
            else:
                widget = QLineEdit(str(value))
                widget.editingFinished.connect(
                    lambda c=comp, n=name, f=widget: self._apply_script(c, n, f.text()))
            if widget is not None:
                widget.setEnabled(not self._playing())
                self._row(layout, prop.label, widget, f"Script property '{name}'")
        if self._playing():
            return

    def _add_enum_row(self, layout: QVBoxLayout, comp: Component, prop: Property,
                      value, options) -> None:
        combo = QComboBox()
        for option in options:
            combo.addItem(str(option), option)
        index = combo.findData(value)
        if index < 0:
            combo.addItem(str(value), value)
            index = combo.count() - 1
        combo.setCurrentIndex(index)
        combo.setEnabled(not self._playing())
        combo.currentIndexChanged.connect(
            lambda _i, c=comp, p=prop, cb=combo: self._apply(c, p, cb.currentData()))
        self._row(layout, prop.label, combo, prop.tooltip)

    def _apply(self, comp: Component, prop: Property, value,
               coalesce: bool = False) -> None:
        if self._building or self._playing():
            return
        label = f"Set {comp.label} {prop.label}"
        self.document.set_property(comp, prop.name, value, label=label, coalesce=coalesce)
        if isinstance(comp, (SpriteAnimator, Tilemap, VisualScript)):
            pass

    def _apply_script(self, comp: ScriptComponent, name: str, value,
                      coalesce: bool = False) -> None:
        if self._building or self._playing():
            return
        self.document.set_script_value(comp, name, value, coalesce=coalesce)

    # -- add component --------------------------------------------------------
    def _build_add_component(self, obj: GameObject) -> None:
        button = QPushButton("+  Add Component")
        button.setObjectName("Primary")
        button.setEnabled(not self._playing())
        menu = QMenu(button)
        for category, classes in sorted(component_categories().items()):
            if category == "Core":
                classes = [c for c in classes if c is not Transform]
            if not classes:
                continue
            submenu = menu.addMenu(category)
            for cls in classes:
                action = submenu.addAction(cls.label)
                action.triggered.connect(
                    lambda _checked=False, c=cls: self._add_component(obj, c))
        button.setMenu(menu)
        self.content_layout.insertWidget(self.content_layout.count() - 1, button)

    def _add_component(self, obj: GameObject, cls) -> None:
        if self._playing():
            return
        self.document.add_component(obj, cls)
