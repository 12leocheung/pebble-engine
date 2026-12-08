"""Modal dialogs: project hub, new project, script editor, animation,
tilemap painting, build/export, settings and about."""

from __future__ import annotations

import copy
import os
import shutil
from typing import List, Optional

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import (
    QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap,
    QSyntaxHighlighter, QTextCharFormat, QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog,
    QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter, QTextEdit,
    QToolBar, QVBoxLayout, QWidget,
)

from ..assets import TEXTURE_EXT
from ..components import SpriteAnimator, Tilemap
from ..constants import ENGINE_VERSION
from ..math2d import Color, Vec2
from ..project import Project
from ..scene import Property, new_id
from .icons import editor_logo, icon
from .theme import COLORS, editor_font, mono_font

__all__ = [
    "ProjectHubDialog", "NewProjectDialog", "ProjectSettingsDialog",
    "ScriptEditorDialog", "AnimationDialog", "TilemapDialog", "BuildDialog",
    "AboutDialog", "add_recent_project", "recent_projects",
]

RECENT_KEY = "pebble/recent_projects"


def recent_projects() -> List[str]:
    settings = QSettings("Pebble", "Editor")
    value = settings.value(RECENT_KEY, [])
    if isinstance(value, str):
        value = [value]
    return [path for path in (value or []) if path]


def add_recent_project(path: str) -> None:
    path = os.path.abspath(path)
    entries = [p for p in recent_projects() if os.path.abspath(p) != path]
    entries.insert(0, path)
    entries = entries[:12]
    QSettings("Pebble", "Editor").setValue(RECENT_KEY, entries)


# ---------------------------------------------------------------------------
# Project creation / hub
# ---------------------------------------------------------------------------

# (template id, name, description, section)
TEMPLATES = [
    ("blank", "Blank 2D", "An empty 2D scene: a camera, a background and nothing else.",
     "Blank projects"),
    ("blank3d", "Blank 3D", "An empty 3D stage: a sun, a floor and a perspective camera.",
     "Blank projects"),
    ("platformer", "Platformer", "A complete editable game: player, coins, hazards, HUD and a "
                                 "win flag.", "Presets"),
    ("depth3d", "2.5D Depth Runner", "Already in 3D mode: chase camera, parallax sky, layered "
                                     "depth, Q / E orbit.", "Presets"),
    ("world3d", "3D Blocks (Third Person)", "A lit level of solid 3D boxes, a directional sun "
                                             "and a chase camera.", "Presets"),
    ("world3d_fps", "3D Blocks (First Person)", "The same level through the player's eyes: "
                                                 "mouse look and a crosshair.", "Presets"),
]


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.created_project: Optional[Project] = None
        self.setWindowTitle("New Pebble Project")
        self.setMinimumWidth(700)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel("Create a new project")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)
        subtitle = QLabel("Pebble builds 2D and 3D games, simulations and interactive apps "
                          "with Python or visual scripting.")
        subtitle.setObjectName("Subtle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit("MyGame")
        self.name_edit.textChanged.connect(self._update_path)
        form.addRow("Project name", self.name_edit)

        location_row = QHBoxLayout()
        self.location_edit = QLineEdit(os.path.join(os.path.expanduser("~"), "PebbleProjects"))
        self.location_edit.textChanged.connect(self._update_path)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        location_row.addWidget(self.location_edit, 1)
        location_row.addWidget(browse)
        form.addRow("Location", location_row)
        self.path_label = QLabel("")
        self.path_label.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 11px;")
        form.addRow("", self.path_label)
        layout.addLayout(form)

        layout.addWidget(QLabel("Template"))
        self.template_list = QListWidget()
        self.template_list.setIconSize(QSize(28, 28))
        section = None
        default_row = 0
        for template_id, name, description, group in TEMPLATES:
            if group != section:
                section = group
                header = QListWidgetItem(group)
                header.setFlags(Qt.NoItemFlags)
                header.setForeground(QColor(COLORS["text_faint"]))
                header_font = QFont(header.font())
                header_font.setBold(True)
                header_font.setPointSizeF(8.5)
                header.setFont(header_font)
                header.setSizeHint(QSize(620, 24))
                self.template_list.addItem(header)
            item = QListWidgetItem(f"{name}\n{description}")
            item.setData(Qt.UserRole, template_id)
            icon_name = {"blank": "scene", "blank3d": "cube", "depth3d": "cube",
                         "world3d": "cube", "world3d_fps": "cube"}.get(template_id, "sprite")
            item.setIcon(icon(icon_name, COLORS["accent"], 48))
            item.setSizeHint(QSize(620, 52))
            self.template_list.addItem(item)
            if template_id == "platformer":
                default_row = self.template_list.count() - 1
        self.template_list.setCurrentRow(default_row)
        self.template_list.setFixedHeight(360)
        layout.addWidget(self.template_list)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        create = buttons.addButton("Create Project", QDialogButtonBox.AcceptRole)
        create.setObjectName("Primary")
        create.clicked.connect(self._create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_path()

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder",
                                                  self.location_edit.text())
        if folder:
            self.location_edit.setText(folder)

    def _update_path(self) -> None:
        name = self.name_edit.text().strip() or "MyGame"
        self.path_label.setText(os.path.join(self.location_edit.text().strip(), name))

    def _create(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Please name your project.")
            return
        if any(ch in name for ch in '\\/:*?"<>|'):
            QMessageBox.warning(self, "Invalid name", "The name contains characters that "
                                                      "cannot be used in a folder name.")
            return
        location = self.location_edit.text().strip()
        if not location:
            QMessageBox.warning(self, "Missing location", "Choose where to save the project.")
            return
        root = os.path.join(location, name)
        if os.path.isdir(root) and os.listdir(root):
            answer = QMessageBox.question(
                self, "Folder not empty",
                f"{root} already exists and is not empty.\nCreate the project inside anyway?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        current = self.template_list.currentItem()
        template = str(current.data(Qt.UserRole)) if current is not None else "blank"
        try:
            project = Project.create(root, name, template)
        except Exception as exc:
            QMessageBox.critical(self, "Could not create project", str(exc))
            return
        add_recent_project(project.root)
        self.created_project = project
        self.accept()


class ProjectHubDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Optional[Project] = None
        self.setWindowTitle("Pebble")
        self.resize(760, 500)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        left = QWidget()
        left.setFixedWidth(300)
        left.setStyleSheet(f"background: {COLORS['panel_alt']};")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(22, 26, 22, 22)
        left_layout.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(editor_logo(86))
        left_layout.addWidget(logo)
        title = QLabel("Pebble")
        title.setStyleSheet("font-size: 30px; font-weight: 800;")
        left_layout.addWidget(title)
        tagline = QLabel("2D & 3D game engine\nfor Windows")
        tagline.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 13px;")
        left_layout.addWidget(tagline)
        left_layout.addSpacing(18)
        for line in (
            "Python + visual scripting",
            "Real 2D physics",
            "Sprite animation & tilemaps",
            "UI, audio and particles",
            "One-click Windows export",
        ):
            item = QLabel(f"\u2022  {line}")
            item.setStyleSheet(f"color: {COLORS['text_dim']};")
            left_layout.addWidget(item)
        left_layout.addStretch(1)
        version = QLabel(f"Version {ENGINE_VERSION}")
        version.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 11px;")
        left_layout.addWidget(version)
        layout.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(26, 24, 26, 20)
        right_layout.setSpacing(10)
        heading = QLabel("Projects")
        heading.setStyleSheet("font-size: 17px; font-weight: 700;")
        right_layout.addWidget(heading)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._open_selected())
        for path in recent_projects():
            item = QListWidgetItem(os.path.basename(path))
            try:
                data = Project.open(path)
                item.setText(f"{data.name}\n{path}")
            except Exception:
                item.setText(f"{os.path.basename(path)}\n(missing or invalid)")
            item.setData(Qt.UserRole, path)
            item.setSizeHint(QSize(400, 48))
            self.list.addItem(item)
        if self.list.count() == 0:
            hint = QListWidgetItem("No recent projects \u2014 create one to get started.")
            hint.setFlags(Qt.NoItemFlags)
            self.list.addItem(hint)
        right_layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        new_button = QPushButton("New Project")
        new_button.setObjectName("Primary")
        new_button.clicked.connect(self._new_project)
        row.addWidget(new_button)
        open_button = QPushButton("Open Project...")
        open_button.clicked.connect(self._open_project)
        row.addWidget(open_button)
        row.addStretch(1)
        right_layout.addLayout(row)
        layout.addWidget(right, 1)

    def _new_project(self) -> None:
        dialog = NewProjectDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.created_project is not None:
            self.project = dialog.created_project
            self.accept()

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Pebble Project", "", "Pebble Project (project.pebble)")
        if path:
            self._open_path(path)

    def _open_selected(self) -> None:
        item = self.list.currentItem()
        if item is not None and item.data(Qt.UserRole):
            self._open_path(str(item.data(Qt.UserRole)))

    def _open_path(self, path: str) -> None:
        try:
            project = Project.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not open project", str(exc))
            return
        add_recent_project(project.root)
        self.project = project
        self.accept()


class ProjectSettingsDialog(QDialog):
    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        project = document.project
        self.setWindowTitle("Project Settings")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        form = QFormLayout()
        form.setSpacing(9)

        self.name_edit = QLineEdit(project.name)
        form.addRow("Project name", self.name_edit)
        self.company_edit = QLineEdit(str(project.data.get("company", "")))
        form.addRow("Company", self.company_edit)
        self.description_edit = QPlainTextEdit(str(project.data.get("description", "")))
        self.description_edit.setFixedHeight(60)
        form.addRow("Description", self.description_edit)

        viewport = project.viewport
        viewport_row = QHBoxLayout()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(320, 7680)
        self.width_spin.setValue(int(viewport[0]))
        self.height_spin = QSpinBox()
        self.height_spin.setRange(180, 4320)
        self.height_spin.setValue(int(viewport[1]))
        viewport_row.addWidget(self.width_spin)
        viewport_row.addWidget(QLabel("x"))
        viewport_row.addWidget(self.height_spin)
        viewport_row.addStretch(1)
        form.addRow("Game resolution", viewport_row)

        gravity = project.gravity
        gravity_row = QHBoxLayout()
        self.gravity_x = QDoubleSpinBox()
        self.gravity_x.setRange(-5000, 5000)
        self.gravity_x.setValue(gravity.x)
        self.gravity_y = QDoubleSpinBox()
        self.gravity_y.setRange(-5000, 5000)
        self.gravity_y.setValue(gravity.y)
        gravity_row.addWidget(QLabel("X"))
        gravity_row.addWidget(self.gravity_x)
        gravity_row.addWidget(QLabel("Y"))
        gravity_row.addWidget(self.gravity_y)
        gravity_row.addStretch(1)
        form.addRow("Gravity", gravity_row)

        self.start_combo = QComboBox()
        for path in project.scene_paths():
            self.start_combo.addItem(path, path)
        index = self.start_combo.findData(project.start_scene)
        self.start_combo.setCurrentIndex(max(0, index))
        form.addRow("Start scene", self.start_combo)

        self.build_name = QLineEdit(project.build_name)
        form.addRow("Executable name", self.build_name)
        layout.addLayout(form)
        hint = QLabel("Changing the resolution affects new play sessions and exported builds.")
        hint.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 11px;")
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Save)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        project = self.document.project
        project.name = self.name_edit.text().strip() or project.name
        project.data["company"] = self.company_edit.text().strip()
        project.data["description"] = self.description_edit.toPlainText().strip()
        project.viewport = (self.width_spin.value(), self.height_spin.value())
        project.gravity = Vec2(self.gravity_x.value(), self.gravity_y.value())
        start = self.start_combo.currentData()
        if start:
            project.start_scene = str(start)
        project.data.setdefault("build", {})["name"] = (
            self.build_name.text().strip() or project.name
        )
        project.save()
        self.document.project_changed.emit()
        self.document.log_message.emit("info", "Project settings saved")
        self.accept()


# ---------------------------------------------------------------------------
# Code editor
# ---------------------------------------------------------------------------

_PY_KEYWORDS = {
    "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
    "del", "elif", "else", "except", "False", "finally", "for", "from", "global",
    "if", "import", "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass",
    "raise", "return", "True", "try", "while", "with", "yield", "self",
}


class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, document: QTextDocument):
        super().__init__(document)
        self.keyword = QTextCharFormat()
        self.keyword.setForeground(QColor("#c792ea"))
        self.keyword.setFontWeight(QFont.DemiBold)
        self.string = QTextCharFormat()
        self.string.setForeground(QColor("#a5d6a7"))
        self.comment = QTextCharFormat()
        self.comment.setForeground(QColor("#6b7d90"))
        self.comment.setFontItalic(True)
        self.number = QTextCharFormat()
        self.number.setForeground(QColor("#f2c14e"))
        self.function = QTextCharFormat()
        self.function.setForeground(QColor("#82aaff"))
        import re

        self.rules = [
            (re.compile(r"\b(" + "|".join(sorted(_PY_KEYWORDS)) + r")\b"), self.keyword),
            (re.compile(r"\bdef\s+([A-Za-z_]\w*)"), self.function),
            (re.compile(r"\bclass\s+([A-Za-z_]\w*)"), self.function),
            (re.compile(r"\b\d+(\.\d+)?\b"), self.number),
        ]
        self.string_re = re.compile(r"('[^'\\]*(?:\\.[^'\\]*)*'|\"[^\"\\]*(?:\\.[^\"\\]*)*\")")
        self.comment_re = re.compile(r"#[^\n]*")

    def highlightBlock(self, text: str) -> None:
        for rule, fmt in self.rules:
            for match in rule.finditer(text):
                start = match.start(1) if match.lastindex else match.start()
                length = len(match.group(1)) if match.lastindex else len(match.group(0))
                self.setFormat(start, length, fmt)
        for match in self.string_re.finditer(text):
            self.setFormat(match.start(), len(match.group(0)), self.string)
        for match in self.comment_re.finditer(text):
            self.setFormat(match.start(), len(match.group(0)), self.comment)


class ScriptEditorDialog(QDialog):
    def __init__(self, document, rel_path: str, parent=None):
        super().__init__(parent)
        self.document = document
        self.rel_path = rel_path
        self.path = document.project.absolute(rel_path)
        self.setWindowTitle(f"Script  \u2014  {rel_path}")
        self.resize(980, 680)
        self._modified = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QToolBar()
        bar.setMovable(False)
        save_action = QAction(icon("save", COLORS["text"], 48), "Save", self)
        save_action.setShortcut(QKeySequence.Save)
        save_action.triggered.connect(self.save)
        bar.addAction(save_action)
        bar.addAction("Reload", self.reload)
        bar.addSeparator()
        self.status = QLabel(rel_path)
        self.status.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 0 12px;")
        bar.addWidget(self.status)
        spacer = QWidget()
        from PySide6.QtWidgets import QSizePolicy

        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar.addWidget(spacer)
        close = QPushButton("Close")
        close.setObjectName("Ghost")
        close.clicked.connect(self.close)
        bar.addWidget(close)
        layout.addWidget(bar)

        self.editor = QPlainTextEdit()
        self.editor.setFont(mono_font(10))
        self.editor.setTabStopDistance(32)
        self.editor.textChanged.connect(self._on_text_changed)
        self.highlighter = PythonHighlighter(self.editor.document())
        layout.addWidget(self.editor, 1)

        footer = QLabel("Python  \u2022  save to reload the script next time you press Play")
        footer.setStyleSheet(f"color: {COLORS['text_faint']}; padding: 5px 12px; font-size: 11px;")
        layout.addWidget(footer)
        self.reload()

    def reload(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except Exception as exc:
            QMessageBox.warning(self, "Could not read script", str(exc))
            return
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self._modified = False
        self._update_status()

    def _on_text_changed(self) -> None:
        self._modified = True
        self._update_status()

    def _update_status(self) -> None:
        marker = " \u2022  unsaved changes" if self._modified else ""
        self.status.setText(f"{self.rel_path}{marker}")

    def save(self) -> bool:
        try:
            with open(self.path, "w", encoding="utf-8") as handle:
                handle.write(self.editor.toPlainText())
        except Exception as exc:
            QMessageBox.critical(self, "Could not save", str(exc))
            return False
        self._modified = False
        self._update_status()
        self.document.assets.invalidate()
        self.document.project_changed.emit()
        self.document.log_message.emit("info", f"Saved {self.rel_path}")
        return True

    def closeEvent(self, event) -> None:
        if not self._modified:
            super().closeEvent(event)
            return
        answer = QMessageBox.question(
            self, "Unsaved changes", "Save changes before closing?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        )
        if answer == QMessageBox.Save:
            if self.save():
                event.accept()
            else:
                event.ignore()
        elif answer == QMessageBox.Discard:
            event.accept()
        else:
            event.ignore()


# ---------------------------------------------------------------------------
# Animation clips
# ---------------------------------------------------------------------------

class AnimationDialog(QDialog):
    def __init__(self, document, component: SpriteAnimator, parent=None):
        super().__init__(parent)
        self.document = document
        self.component = component
        self.clips = copy.deepcopy(component.clips) if component.clips else []
        if not self.clips:
            self.clips = [{"name": "Idle", "fps": 8.0, "loop": True, "frames": []}]
        self.current_index = 0
        self.setWindowTitle("Animation Clips")
        self.resize(860, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.addWidget(QLabel("Clips"))
        self.clip_list = QListWidget()
        self.clip_list.currentRowChanged.connect(self._select_clip)
        left_layout.addWidget(self.clip_list, 1)
        row = QHBoxLayout()
        add = QPushButton("+ Clip")
        add.clicked.connect(self._add_clip)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove_clip)
        row.addWidget(add)
        row.addWidget(remove)
        left_layout.addLayout(row)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.editingFinished.connect(self._rename_clip)
        form.addRow("Name", self.name_edit)
        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(0.5, 120)
        self.fps_spin.setValue(8.0)
        form.addRow("Frames per second", self.fps_spin)
        self.loop_check = QCheckBox("Loop")
        self.loop_check.setChecked(True)
        form.addRow("", self.loop_check)
        right_layout.addLayout(form)
        right_layout.addWidget(QLabel("Frames (top plays first)"))
        self.frame_list = QListWidget()
        self.frame_list.setIconSize(QSize(48, 48))
        right_layout.addWidget(self.frame_list, 1)
        frame_row = QHBoxLayout()
        add_frame = QPushButton("Add Frames...")
        add_frame.clicked.connect(self._add_frames)
        remove_frame = QPushButton("Remove")
        remove_frame.clicked.connect(self._remove_frame)
        up = QPushButton("Move Up")
        up.clicked.connect(lambda: self._move_frame(-1))
        down = QPushButton("Move Down")
        down.clicked.connect(lambda: self._move_frame(1))
        for button in (add_frame, remove_frame, up, down):
            frame_row.addWidget(button)
        right_layout.addLayout(frame_row)
        splitter.addWidget(right)
        splitter.setSizes([230, 600])
        layout.addWidget(splitter, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Save)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_clips()

    def _refresh_clips(self) -> None:
        self.clip_list.blockSignals(True)
        self.clip_list.clear()
        for clip in self.clips:
            self.clip_list.addItem(str(clip.get("name", "Clip")))
        self.clip_list.setCurrentRow(min(self.current_index, len(self.clips) - 1))
        self.clip_list.blockSignals(False)
        self._load_clip(self.clip_list.currentRow())

    def _load_clip(self, index: int) -> None:
        if index < 0 or index >= len(self.clips):
            return
        self.current_index = index
        clip = self.clips[index]
        self.name_edit.setText(str(clip.get("name", "Clip")))
        self.fps_spin.setValue(float(clip.get("fps", 8.0)))
        self.loop_check.setChecked(bool(clip.get("loop", True)))
        self.frame_list.clear()
        for frame in clip.get("frames", []):
            item = QListWidgetItem(os.path.basename(str(frame)))
            pixmap = self.document.assets.texture(str(frame))
            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap.scaled(48, 48, Qt.KeepAspectRatio,
                                                 Qt.SmoothTransformation)))
            item.setData(Qt.UserRole, str(frame))
            self.frame_list.addItem(item)

    def _flush_clip(self) -> None:
        if 0 <= self.current_index < len(self.clips):
            clip = self.clips[self.current_index]
            clip["fps"] = float(self.fps_spin.value())
            clip["loop"] = bool(self.loop_check.isChecked())
            clip["frames"] = [str(self.frame_list.item(i).data(Qt.UserRole))
                              for i in range(self.frame_list.count())]

    def _select_clip(self, index: int) -> None:
        self._flush_clip()
        self._load_clip(index)

    def _rename_clip(self) -> None:
        if 0 <= self.current_index < len(self.clips):
            self.clips[self.current_index]["name"] = self.name_edit.text().strip() or "Clip"
            self.clip_list.item(self.current_index).setText(self.clips[self.current_index]["name"])

    def _add_clip(self) -> None:
        self._flush_clip()
        self.clips.append({"name": f"Clip {len(self.clips) + 1}", "fps": 8.0,
                           "loop": True, "frames": []})
        self.current_index = len(self.clips) - 1
        self._refresh_clips()

    def _remove_clip(self) -> None:
        if len(self.clips) <= 1:
            return
        self.clips.pop(self.current_index)
        self.current_index = max(0, self.current_index - 1)
        self._refresh_clips()

    def _add_frames(self) -> None:
        textures = [a for a in self.document.assets.scan() if a.kind == "texture"]
        if not textures:
            QMessageBox.information(self, "No images", "Import images into the project first.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Frames")
        dialog.resize(620, 480)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        listing.setViewMode(QListWidget.IconMode)
        listing.setIconSize(QSize(64, 64))
        listing.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for asset in textures:
            pixmap = self.document.assets.texture(asset.rel)
            item = QListWidgetItem(QIcon(pixmap.scaled(64, 64, Qt.KeepAspectRatio,
                                                       Qt.SmoothTransformation)), asset.name)
            item.setData(Qt.UserRole, asset.rel)
            listing.addItem(item)
        layout.addWidget(listing, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.Accepted:
            return
        for item in listing.selectedItems():
            rel = str(item.data(Qt.UserRole))
            frame_item = QListWidgetItem(os.path.basename(rel))
            frame_item.setIcon(item.icon())
            frame_item.setData(Qt.UserRole, rel)
            self.frame_list.addItem(frame_item)

    def _remove_frame(self) -> None:
        row = self.frame_list.currentRow()
        if row >= 0:
            self.frame_list.takeItem(row)

    def _move_frame(self, offset: int) -> None:
        row = self.frame_list.currentRow()
        target = row + offset
        if row < 0 or target < 0 or target >= self.frame_list.count():
            return
        item = self.frame_list.takeItem(row)
        self.frame_list.insertItem(target, item)
        self.frame_list.setCurrentRow(target)

    def _save(self) -> None:
        self._flush_clip()
        self._rename_clip()
        self.document.begin_edit("Edit Animation Clips")
        self.component.clips = self.clips
        self.component.clip = self.clips[0].get("name", "Idle") if self.clips else "Idle"
        self.document.touch("animation", inspector=True)
        self.document.log_message.emit("info", "Animation clips saved")
        self.accept()


# ---------------------------------------------------------------------------
# Tilemap painting
# ---------------------------------------------------------------------------

class TileCanvas(QWidget):
    def __init__(self, dialog: "TilemapDialog", parent=None):
        super().__init__(parent)
        self.dialog = dialog
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self._painting = 0
        self.setMinimumSize(200, 150)

    def _metrics(self):
        rows = max(1, self.dialog.grid_rows)
        cols = max(1, self.dialog.grid_columns)
        cell = max(6, min(34, int(min(self.width() / cols, self.height() / rows)) or 6))
        return cell, cols, rows

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#11151c"))
        cell, cols, rows = self._metrics()
        dialog = self.dialog
        pixmap = dialog.tileset_pixmap()
        if pixmap is not None and not pixmap.isNull():
            tw, th = dialog.tile_width, dialog.tile_height
            columns_in_sheet = max(1, pixmap.width() // max(1, tw))
            for row in range(rows):
                for col in range(cols):
                    value = dialog.tile_at(col, row)
                    if value <= 0:
                        continue
                    index = value - 1
                    sx = (index % columns_in_sheet) * tw
                    sy = (index // columns_in_sheet) * th
                    if sx + tw > pixmap.width() or sy + th > pixmap.height():
                        continue
                    painter.drawPixmap(col * cell, row * cell, cell, cell, pixmap,
                                       sx, sy, tw, th)
        pen = QPen(QColor(255, 255, 255, 22), 1)
        painter.setPen(pen)
        for col in range(cols + 1):
            painter.drawLine(col * cell, 0, col * cell, rows * cell)
        for row in range(rows + 1):
            painter.drawLine(0, row * cell, cols * cell, row * cell)
        painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
        painter.drawRect(0, 0, cols * cell, rows * cell)
        painter.end()

    def _apply(self, position, erase: bool) -> None:
        cell, cols, rows = self._metrics()
        col = int(position.x() // cell)
        row = int(position.y() // cell)
        if 0 <= col < cols and 0 <= row < rows:
            value = 0 if erase else self.dialog.selected_tile
            if self.dialog.tile_at(col, row) != value:
                self.dialog.set_tile(col, row, value)
                self.update()

    def mousePressEvent(self, event) -> None:
        self._painting = -1 if event.button() == Qt.RightButton else 1
        self._apply(event.position(), self._painting < 0)

    def mouseMoveEvent(self, event) -> None:
        if self._painting:
            self._apply(event.position(), self._painting < 0)

    def mouseReleaseEvent(self, event) -> None:
        self._painting = 0


class TilemapDialog(QDialog):
    def __init__(self, document, component: Tilemap, parent=None):
        super().__init__(parent)
        self.document = document
        self.component = component
        self.setWindowTitle("Tilemap Editor")
        self.resize(1000, 680)
        self.selected_tile = 1
        self.tile_width = int(component.tile_width)
        self.tile_height = int(component.tile_height)
        self.grid_columns = max(1, component.columns or 20)
        self.grid_rows = max(1, component.rows or 12)
        self.tileset = component.tileset
        self.data = [list(row) for row in component.data]
        while len(self.data) < self.grid_rows:
            self.data.append([])
        for row in self.data:
            if len(row) < self.grid_columns:
                row.extend([0] * (self.grid_columns - len(row)))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Tileset"))
        self.tileset_combo = QComboBox()
        self.tileset_combo.addItem("(None)", "")
        for asset in document.assets.scan():
            if asset.kind == "texture":
                self.tileset_combo.addItem(icon("image", COLORS["text_dim"], 32),
                                           asset.rel, asset.rel)
        index = self.tileset_combo.findData(self.tileset)
        self.tileset_combo.setCurrentIndex(max(0, index))
        self.tileset_combo.currentIndexChanged.connect(self._load_tileset)
        bar.addWidget(self.tileset_combo, 1)
        bar.addWidget(QLabel("Tile W"))
        self.tw_spin = QSpinBox()
        self.tw_spin.setRange(1, 512)
        self.tw_spin.setValue(self.tile_width)
        self.tw_spin.valueChanged.connect(self._tile_size_changed)
        bar.addWidget(self.tw_spin)
        bar.addWidget(QLabel("H"))
        self.th_spin = QSpinBox()
        self.th_spin.setRange(1, 512)
        self.th_spin.setValue(self.tile_height)
        self.th_spin.valueChanged.connect(self._tile_size_changed)
        bar.addWidget(self.th_spin)
        bar.addWidget(QLabel("Grid"))
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 2000)
        self.cols_spin.setValue(self.grid_columns)
        self.cols_spin.editingFinished.connect(self._resize_grid)
        bar.addWidget(self.cols_spin)
        bar.addWidget(QLabel("x"))
        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 2000)
        self.rows_spin.setValue(self.grid_rows)
        self.rows_spin.editingFinished.connect(self._resize_grid)
        bar.addWidget(self.rows_spin)
        layout.addLayout(bar)

        body = QHBoxLayout()
        palette_panel = QWidget()
        palette_layout = QVBoxLayout(palette_panel)
        palette_layout.setContentsMargins(0, 0, 8, 0)
        palette_layout.addWidget(QLabel("Palette"))
        self.palette = QListWidget()
        self.palette.setViewMode(QListWidget.IconMode)
        self.palette.setIconSize(QSize(40, 40))
        self.palette.setGridSize(QSize(52, 52))
        self.palette.setResizeMode(QListWidget.Adjust)
        self.palette.itemSelectionChanged.connect(self._palette_selected)
        palette_layout.addWidget(self.palette, 1)
        self.erase_button = QPushButton("Erase (0)")
        self.erase_button.clicked.connect(self._select_erase)
        palette_layout.addWidget(self.erase_button)
        palette_panel.setFixedWidth(230)
        body.addWidget(palette_panel)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.canvas = TileCanvas(self)
        scroll.setWidget(self.canvas)
        body.addWidget(scroll, 1)
        layout.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Save)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._load_tileset()

    def tileset_pixmap(self):
        if not self.tileset:
            return None
        return self.document.assets.texture(self.tileset)

    def tile_at(self, col: int, row: int) -> int:
        if 0 <= row < len(self.data) and 0 <= col < len(self.data[row]):
            return int(self.data[row][col])
        return 0

    def set_tile(self, col: int, row: int, value: int) -> None:
        while len(self.data) <= row:
            self.data.append([0] * self.grid_columns)
        row_data = self.data[row]
        while len(row_data) <= col:
            row_data.append(0)
        row_data[col] = int(value)

    def _load_tileset(self) -> None:
        self.tileset = str(self.tileset_combo.currentData() or "")
        self.palette.clear()
        pixmap = self.tileset_pixmap()
        if pixmap is None or pixmap.isNull():
            return
        tw = max(1, self.tile_width)
        th = max(1, self.tile_height)
        cols = max(1, pixmap.width() // tw)
        rows = max(1, pixmap.height() // th)
        max_tiles = min(400, cols * rows)
        for index in range(max_tiles):
            sx = (index % cols) * tw
            sy = (index // cols) * th
            if sx + tw > pixmap.width() or sy + th > pixmap.height():
                break
            tile = pixmap.copy(sx, sy, tw, th)
            item = QListWidgetItem(QIcon(tile.scaled(40, 40, Qt.KeepAspectRatio,
                                                     Qt.SmoothTransformation)),
                                   str(index + 1))
            item.setData(Qt.UserRole, index + 1)
            self.palette.addItem(item)
        if self.palette.count():
            self.palette.setCurrentRow(min(max(self.selected_tile - 1, 0),
                                           self.palette.count() - 1))
        self.canvas.update()

    def _palette_selected(self) -> None:
        item = self.palette.currentItem()
        if item is not None:
            self.selected_tile = int(item.data(Qt.UserRole))
            self.erase_button.setDown(False)

    def _select_erase(self) -> None:
        self.selected_tile = 0
        self.palette.clearSelection()

    def _tile_size_changed(self) -> None:
        self.tile_width = self.tw_spin.value()
        self.tile_height = self.th_spin.value()
        self._load_tileset()

    def _resize_grid(self) -> None:
        self.grid_columns = max(1, self.cols_spin.value())
        self.grid_rows = max(1, self.rows_spin.value())
        for row in self.data:
            if len(row) < self.grid_columns:
                row.extend([0] * (self.grid_columns - len(row)))
            del row[self.grid_columns:]
        while len(self.data) < self.grid_rows:
            self.data.append([0] * self.grid_columns)
        del self.data[self.grid_rows:]
        self.canvas.update()

    def _save(self) -> None:
        self.document.begin_edit("Edit Tilemap")
        self.component.tileset = self.tileset
        self.component.tile_width = int(self.tile_width)
        self.component.tile_height = int(self.tile_height)
        self.component.data = [[int(v) for v in row] for row in self.data]
        self.document.touch("tilemap", inspector=True)
        self.document.log_message.emit("info", "Tilemap saved")
        self.accept()


# ---------------------------------------------------------------------------
# Build / export
# ---------------------------------------------------------------------------

class BuildDialog(QDialog):
    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        project = document.project
        self.setWindowTitle("Build Game")
        self.resize(720, 500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        title = QLabel("Build a Windows game")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)
        explain = QLabel(
            "Exports your project with a standalone launcher and a Build.bat script. "
            "Run Build.bat to produce a single .exe with PyInstaller (requires the "
            "pyinstaller package)."
        )
        explain.setWordWrap(True)
        explain.setObjectName("Subtle")
        layout.addWidget(explain)

        row = QHBoxLayout()
        self.destination = QLineEdit(os.path.join(project.root, "export", project.build_name))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row.addWidget(self.destination, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        self.include_engine = QCheckBox("Include engine source (needed to run run.py directly)")
        self.include_engine.setChecked(True)
        layout.addWidget(self.include_engine)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(mono_font(9))
        layout.addWidget(self.log, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.build_button = buttons.addButton("Build", QDialogButtonBox.AcceptRole)
        self.build_button.setObjectName("Primary")
        self.build_button.clicked.connect(self._build)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose export folder",
                                                  self.destination.text())
        if folder:
            self.destination.setText(folder)

    def _build(self) -> None:
        destination = self.destination.text().strip()
        if not destination:
            return
        try:
            result = self.document.project.export(
                destination, include_engine=self.include_engine.isChecked())
        except Exception as exc:
            self.log.appendPlainText(f"Build failed: {exc}")
            self.document.log_message.emit("error", f"Build failed: {exc}")
            return
        self.log.appendPlainText(f"Exported to {result}")
        self.log.appendPlainText("")
        self.log.appendPlainText("Files:")
        for entry in sorted(os.listdir(result)):
            self.log.appendPlainText(f"  {entry}")
        self.log.appendPlainText("")
        self.log.appendPlainText("Run 'Build.bat' in the export folder to create the .exe.")
        self.document.log_message.emit("info", f"Build exported to {result}")


# ---------------------------------------------------------------------------
# About
# ---------------------------------------------------------------------------

class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Pebble")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(editor_logo(72))
        row.addWidget(logo)
        heading = QVBoxLayout()
        title = QLabel("Pebble Engine")
        title.setStyleSheet("font-size: 24px; font-weight: 800;")
        heading.addWidget(title)
        subtitle = QLabel(f"Version {ENGINE_VERSION}  \u2022  2D engine for Windows")
        subtitle.setStyleSheet(f"color: {COLORS['text_dim']};")
        heading.addWidget(subtitle)
        row.addLayout(heading)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addSpacing(8)
        body = QLabel(
            "Pebble is a focused 2D game engine: scenes, sprites, physics, animation, "
            "tilemaps, UI, audio and particles, with Python scripting and a visual "
            "node graph for beginners.\n\n"
            "Scope: this release targets 2D. 3D, VR and AR are not supported. "
            "If your project needs those, another engine is the right tool.\n\n"
            "Projects are plain JSON plus assets, so they work well with version control."
        )
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {COLORS['text_dim']}; line-height: 1.4;")
        layout.addWidget(body)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
