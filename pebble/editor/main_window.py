"""The Pebble editor main window."""

from __future__ import annotations

import os
import sys
import time
from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QFileDialog, QInputDialog, QLabel,
    QMainWindow, QMessageBox, QPushButton, QSizePolicy, QTabWidget, QToolBar,
    QToolButton, QWidget,
)

from ..components import Camera, ParticleEmitter, TextRenderer
from ..constants import ENGINE_VERSION
from ..project import Project
from ..runtimeview import GameSurface
from ..ui import Canvas
from .asset_browser import AssetBrowser
from .console import ConsolePanel, StdoutBridge
from .dialogs import (
    AboutDialog, AnimationDialog, BuildDialog, ProjectHubDialog,
    ProjectSettingsDialog, ScriptEditorDialog, TilemapDialog, add_recent_project,
)
from .document import EditorDocument
from .graph_editor import GraphEditorDialog
from .hierarchy import HierarchyPanel
from .icons import editor_logo, icon
from .inspector import InspectorPanel
from .scene_view import SceneView
from .theme import COLORS
from .view3d import View3D

__all__ = ["MainWindow"]

_WINDOWS: List["MainWindow"] = []


class MainWindow(QMainWindow):
    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.document = EditorDocument(project)
        self._force_close = False
        self._last_time = time.perf_counter()
        self._script_dialogs: Dict[str, ScriptEditorDialog] = {}
        self.setWindowTitle("Pebble Engine")
        self.setWindowIcon(QIcon(editor_logo(128)))
        self.resize(1440, 900)
        self.setMinimumSize(1080, 680)
        self.setDockNestingEnabled(True)

        self._create_panels()
        self._create_actions()
        self._create_toolbar()
        self._create_menus()
        self._create_docks()
        self._create_status_bar()
        self._wire_signals()
        self._install_stream_bridge()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_frame)
        self._timer.start()

        self._refresh_scenes()
        self._refresh_title()
        self._refresh_actions()
        self._refresh_mode()
        self.scene_view.canvas.frame_game_camera()
        QTimer.singleShot(200, self.scene_view.canvas.frame_game_camera)
        self.document.log_message.emit(
            "info", f"Opened {self.document.scene_name} in {project.name}")

    # ------------------------------------------------------------------ panels
    def _create_panels(self) -> None:
        document = self.document
        self.hierarchy = HierarchyPanel(document, self)
        self.inspector = InspectorPanel(document, self)
        self.assets = AssetBrowser(document, self)
        self.console = ConsolePanel(self)
        self.scene_view = SceneView(document, self)
        self.view3d = View3D(document, self)
        self.game_surface = GameSurface(None, self, fill_color="#0b0e14")
        self.game_surface.show_letterbox_frame = False

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(False)
        self.tabs.setMovable(False)
        self.tabs.addTab(self.scene_view, icon("scene", COLORS["accent"], 48), "Scene")
        self.tabs.addTab(self.view3d, icon("cube", COLORS["accent"], 48), "3D")
        self.tabs.addTab(self.game_surface, icon("play", COLORS["green"], 48), "Game")
        self.setCentralWidget(self.tabs)

    # ----------------------------------------------------------------- actions
    def _action(self, text: str, slot, shortcut=None, icon_name=None,
                tip: str = "") -> QAction:
        action = QAction(text, self)
        if icon_name:
            action.setIcon(icon(icon_name, COLORS["text"], 48))
        if shortcut:
            action.setShortcut(QKeySequence(shortcut) if isinstance(shortcut, str) else shortcut)
        action.setStatusTip(tip or text)
        action.triggered.connect(slot)
        return action

    def _create_actions(self) -> None:
        document = self.document
        self.undo_action = self._action("Undo", document.undo, QKeySequence.Undo,
                                        "undo", "Undo the last change")
        self.redo_action = self._action("Redo", document.redo, "Ctrl+Shift+Z",
                                        "redo", "Redo the last undone change")
        self.save_action = self._action("Save Scene", self.save_scene, QKeySequence.Save,
                                        "save")
        self.duplicate_action = self._action("Duplicate", document.duplicate_selected,
                                             QKeySequence("Ctrl+D"), "duplicate")
        self.delete_action = self._action("Delete", document.delete_selected,
                                          QKeySequence("Delete"), "trash")

        self.select_tool_action = QAction(icon("cursor", COLORS["text"], 48), "Select", self)
        self.move_tool_action = QAction(icon("move", COLORS["text"], 48), "Move", self)
        self.rotate_tool_action = QAction(icon("rotate", COLORS["text"], 48), "Rotate", self)
        self.scale_tool_action = QAction(icon("scale", COLORS["text"], 48), "Scale", self)
        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)
        for action, name, shortcut, tip in (
            (self.select_tool_action, "select", "Q", "Select and inspect objects"),
            (self.move_tool_action, "move", "W", "Move objects on the grid"),
            (self.rotate_tool_action, "rotate", "E", "Rotate around the pivot"),
            (self.scale_tool_action, "scale", "R", "Scale objects"),
        ):
            action.setCheckable(True)
            action.setShortcut(QKeySequence(shortcut))
            action.setToolTip(f"{action.text()} ({shortcut}) - {tip}")
            action.triggered.connect(lambda _checked=False, n=name: self._set_tool(n))
            self.tool_group.addAction(action)
        self.select_tool_action.setChecked(True)

        self.grid_action = self._action("Show Grid", self._toggle_grid, "Ctrl+G",
                                        "grid", "Show the world grid")
        self.grid_action.setCheckable(True)
        self.grid_action.setChecked(True)
        self.snap_action = self._action("Snap", self._toggle_snap, "Ctrl+Shift+G",
                                        "magnet", "Snap transforms to the grid")
        self.snap_action.setCheckable(True)
        self.snap_action.setChecked(True)

        self.play_action = self._action("Play", self.toggle_play, "F5", "play",
                                        "Enter play mode (F5)")
        self.pause_action = self._action("Pause", document.toggle_pause, "F6", "pause",
                                         "Pause the running game (F6)")
        self.step_action = self._action("Step", self.step_frame, "F7", "step",
                                        "Advance one frame while paused (F7)")
        self.stop_action = self._action("Stop", document.stop, "Shift+F5", "stop",
                                        "Stop playing (Shift+F5)")
        self.frame_action = self._action("Frame All", self.frame_all, "F", "grid",
                                         "Frame the whole scene (F)")
        self.focus_action = self._action("Focus Selected", self.focus_selected,
                                         "Shift+F", "search",
                                         "Frame the selected objects")
        self.mode_3d_action = self._action("3D Scene", self._toggle_3d_scene,
                                           "Ctrl+3", "cube",
                                           "Render this scene in 3D perspective")
        self.mode_3d_action.setCheckable(True)

    # ----------------------------------------------------------------- toolbar
    def _create_toolbar(self) -> None:
        document = self.document
        bar = QToolBar("Main")
        bar.setMovable(False)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addToolBar(Qt.TopToolBarArea, bar)

        logo = QLabel()
        logo.setPixmap(editor_logo(26))
        logo.setToolTip(f"Pebble Engine {ENGINE_VERSION}")
        logo.setContentsMargins(6, 0, 8, 0)
        bar.addWidget(logo)

        bar.addAction(self.undo_action)
        bar.addAction(self.redo_action)
        bar.addSeparator()
        bar.addAction(self.select_tool_action)
        bar.addAction(self.move_tool_action)
        bar.addAction(self.rotate_tool_action)
        bar.addAction(self.scale_tool_action)
        bar.addSeparator()
        bar.addAction(self.grid_action)
        bar.addAction(self.snap_action)
        bar.addSeparator()

        self.play_button = QToolButton()
        self.play_button.setObjectName("PlayButton")
        self.play_button.setIcon(icon("play", "#0d1a12", 48))
        self.play_button.setText("Play")
        self.play_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.play_button.setToolTip("Play / pause (F5)")
        self.play_button.clicked.connect(self.toggle_play)
        bar.addWidget(self.play_button)

        self.pause_button = QToolButton()
        self.pause_button.setIcon(icon("pause", COLORS["text"], 40))
        self.pause_button.setToolTip("Pause / resume (F6)")
        self.pause_button.clicked.connect(document.toggle_pause)
        self.pause_button.setEnabled(False)
        bar.addWidget(self.pause_button)

        self.step_button = QToolButton()
        self.step_button.setIcon(icon("step", COLORS["text"], 40))
        self.step_button.setToolTip("Step one frame (F7)")
        self.step_button.clicked.connect(self.step_frame)
        bar.addWidget(self.step_button)

        self.stop_button = QToolButton()
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setIcon(icon("stop", COLORS["red"], 40))
        self.stop_button.setToolTip("Stop (Shift+F5)")
        self.stop_button.clicked.connect(self.document.stop)
        self.stop_button.setEnabled(False)
        bar.addWidget(self.stop_button)
        bar.addSeparator()

        scene_label = QLabel("Scene")
        scene_label.setStyleSheet(f"color: {COLORS['text_dim']}; padding-left: 6px;")
        bar.addWidget(scene_label)
        self.scene_combo = QComboBox()
        self.scene_combo.setMinimumWidth(180)
        self.scene_combo.setToolTip("Switch scene")
        self.scene_combo.activated.connect(self._scene_combo_changed)
        bar.addWidget(self.scene_combo)
        new_scene = QToolButton()
        new_scene.setIcon(icon("plus", COLORS["text"], 40))
        new_scene.setToolTip("New scene")
        new_scene.clicked.connect(self.new_scene)
        bar.addWidget(new_scene)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bar.addWidget(spacer)
        self.toolbar_project = QLabel(self.project.name)
        self.toolbar_project.setStyleSheet(
            f"color: {COLORS['text_dim']}; padding-right: 12px; font-weight: 600;")
        bar.addWidget(self.toolbar_project)

    # ------------------------------------------------------------------- menus
    def _create_menus(self) -> None:
        document = self.document
        menu = self.menuBar()

        file_menu = menu.addMenu("&File")
        file_menu.addAction(self._action("New Project...", self.new_project, "Ctrl+N"))
        file_menu.addAction(self._action("Open Project...", self.open_project, "Ctrl+O"))
        file_menu.addSeparator()
        file_menu.addAction(self.save_action)
        file_menu.addAction(self._action("Save Scene As...", self.save_scene_as,
                                         "Ctrl+Shift+S"))
        file_menu.addAction(self._action("Open Scene...", self.open_scene_dialog,
                                         "Ctrl+Shift+O"))
        file_menu.addAction(self._action("New Scene...", self.new_scene))
        file_menu.addSeparator()
        file_menu.addAction(self._action("Project Settings...", self.project_settings))
        file_menu.addAction(self._action("Build Game...", self.build_game, "Ctrl+B"))
        file_menu.addSeparator()
        file_menu.addAction(self._action("Exit", self.close, "Ctrl+Q"))

        edit_menu = menu.addMenu("&Edit")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.duplicate_action)
        edit_menu.addAction(self.delete_action)
        edit_menu.addAction(self._action("Select All", self.select_all, "Ctrl+A"))
        edit_menu.addSeparator()
        edit_menu.addAction(self._action("Deselect All", document.clear_selection,
                                         "Ctrl+Shift+A"))

        object_menu = menu.addMenu("&GameObject")
        object_menu.addAction(self._action("Create Empty", lambda: document.create_object("GameObject"),
                                           "Ctrl+Shift+N"))
        object_menu.addSeparator()
        object_menu.addAction(self._action("Sprite from Image...", self.create_sprite_dialog))
        object_menu.addAction(self._action("Text", lambda: self.create_builtin("Text", "text")))
        object_menu.addAction(self._action("Camera", lambda: self.create_builtin("Camera", "camera")))
        object_menu.addAction(self._action("UI Canvas", lambda: self.create_builtin("Canvas", "canvas")))
        object_menu.addAction(self._action("Particle Emitter",
                                           lambda: self.create_builtin("Particles", "particles")))
        object_menu.addSeparator()
        object_menu.addAction(self._action("Duplicate", document.duplicate_selected,
                                           "Ctrl+D"))

        view_menu = menu.addMenu("&View")
        view_menu.addAction(self.frame_action)
        view_menu.addAction(self.focus_action)
        view_menu.addAction(self._action("Reset View", self.reset_view, "Home"))
        view_menu.addSeparator()
        view_menu.addAction(self.grid_action)
        view_menu.addAction(self.snap_action)
        view_menu.addSeparator()
        view_menu.addAction(self.mode_3d_action)
        view_menu.addSeparator()
        view_menu.addAction(self._action("Scene Tab", lambda: self.tabs.setCurrentWidget(self.scene_view),
                                         "F1"))
        view_menu.addAction(self._action("3D View Tab", lambda: self.tabs.setCurrentWidget(self.view3d),
                                         "F3"))
        view_menu.addAction(self._action("Game Tab", lambda: self.tabs.setCurrentWidget(self.game_surface),
                                         "F2"))
        view_menu.addSeparator()
        view_menu.addAction(self._action("Reset Layout", self.reset_layout))

        play_menu = menu.addMenu("&Play")
        play_menu.addAction(self.play_action)
        play_menu.addAction(self.pause_action)
        play_menu.addAction(self.step_action)
        play_menu.addAction(self.stop_action)

        help_menu = menu.addMenu("&Help")
        help_menu.addAction(self._action("Documentation", self.open_docs, "F12"))
        help_menu.addAction(self._action("Python Scripting Reference", self.open_python_docs))
        help_menu.addAction(self._action("3D Mode Guide", self.open_3d_docs))
        help_menu.addAction(self._action("About Pebble", self.show_about))

    # ------------------------------------------------------------------- docks
    def _make_dock(self, title: str, widget: QWidget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(f"Dock{title}")
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, dock)
        return dock

    def _create_docks(self) -> None:
        self.hierarchy_dock = self._make_dock("Hierarchy", self.hierarchy,
                                              Qt.LeftDockWidgetArea)
        self.assets_dock = self._make_dock("Assets", self.assets, Qt.LeftDockWidgetArea)
        self.splitDockWidget(self.hierarchy_dock, self.assets_dock, Qt.Vertical)
        self.inspector_dock = self._make_dock("Inspector", self.inspector,
                                              Qt.RightDockWidgetArea)
        self.console_dock = self._make_dock("Console", self.console,
                                            Qt.BottomDockWidgetArea)
        self.resizeDocks([self.inspector_dock], [350], Qt.Horizontal)
        self.resizeDocks([self.console_dock], [180], Qt.Vertical)
        self.resizeDocks([self.hierarchy_dock, self.assets_dock], [430, 360], Qt.Vertical)

        view_menu = next((a.menu() for a in self.menuBar().actions()
                          if a.text() == "&View"), None)
        if view_menu is not None:
            view_menu.addSeparator()
            for dock in (self.hierarchy_dock, self.assets_dock,
                         self.inspector_dock, self.console_dock):
                view_menu.addAction(dock.toggleViewAction())

    # -------------------------------------------------------------- status bar
    def _create_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(True)
        self.status_play = QLabel("Ready")
        self.status_play.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 0 8px;")
        bar.addWidget(self.status_play)
        self.status_selection = QLabel("")
        self.status_selection.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 0 8px;")
        bar.addPermanentWidget(self.status_selection)
        self.status_cursor = QLabel("0.00, 0.00")
        self.status_cursor.setStyleSheet(
            f"color: {COLORS['text_faint']}; padding: 0 8px; font-family: Consolas;")
        bar.addPermanentWidget(self.status_cursor)
        self.status_stats = QLabel("")
        self.status_stats.setStyleSheet(f"color: {COLORS['text_faint']}; padding: 0 8px;")
        bar.addPermanentWidget(self.status_stats)
        self.status_fps = QLabel("")
        self.status_fps.setStyleSheet(f"color: {COLORS['text_faint']}; padding: 0 12px;")
        bar.addPermanentWidget(self.status_fps)

    # ------------------------------------------------------------------ wiring
    def _wire_signals(self) -> None:
        document = self.document
        document.log_message.connect(self.console.log)
        document.log_message.connect(self._on_log_message)
        document.play_state_changed.connect(self._on_play_state)
        document.selection_changed.connect(self._refresh_actions)
        document.selection_changed.connect(self._refresh_status)
        document.dirty_changed.connect(lambda _d: self._refresh_title())
        document.scene_changed.connect(self._on_scene_changed)
        document.scene_replaced.connect(self._refresh_scenes)
        document.scene_replaced.connect(self._refresh_title)
        document.scene_replaced.connect(self._refresh_mode)
        document.scene_changed.connect(lambda *_: self._refresh_mode())
        document.project_changed.connect(self._refresh_scenes)
        document.hierarchy_changed.connect(self._refresh_status)
        self.scene_view.canvas.cursor_world_changed.connect(self._on_cursor)

        self.inspector.open_graph.connect(self.open_graph_editor)
        self.inspector.edit_animation.connect(self.open_animation_dialog)
        self.inspector.edit_tiles.connect(self.open_tilemap_dialog)
        self.inspector.edit_collider.connect(self.edit_collider_in_scene)
        self.inspector.open_script.connect(self.open_script)
        self.assets.open_scene.connect(self.open_scene_path)
        self.assets.open_script.connect(self.open_script)
        self.assets.create_sprite.connect(self._create_sprite)
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _install_stream_bridge(self) -> None:
        self._stdout_bridge = StdoutBridge("info")
        self._stderr_bridge = StdoutBridge("error")
        self._stdout_bridge.text_written.connect(self.console.log)
        self._stderr_bridge.text_written.connect(self.console.log)
        self._old_stdout = sys.stdout
        self._old_stderr = sys.stderr
        sys.stdout = self._stdout_bridge
        sys.stderr = self._stderr_bridge

    def _restore_streams(self) -> None:
        if getattr(sys, "stdout", None) is getattr(self, "_stdout_bridge", None):
            sys.stdout = self._old_stdout
        if getattr(sys, "stderr", None) is getattr(self, "_stderr_bridge", None):
            sys.stderr = self._old_stderr

    # ------------------------------------------------------------------ frame
    def _on_frame(self) -> None:
        now = time.perf_counter()
        dt = min(0.1, max(0.0, now - self._last_time))
        self._last_time = now
        if self.document.is_playing:
            self.document.tick(dt)
            if self.document.runtime is not None:
                self.game_surface.update()
                self.scene_view.game_surface.update()
                fps = self.document.runtime.time.fps
                self.status_fps.setText(f"{fps:.0f} fps" if fps else "")

    # ------------------------------------------------------------------ state
    def _on_play_state(self, state: str) -> None:
        document = self.document
        if state == "stopped":
            self.play_button.setText("Play")
            self.play_button.setIcon(icon("play", "#0d1a12", 48))
            self.pause_action.setEnabled(False)
            self.step_action.setEnabled(True)
            self.pause_button.setEnabled(False)
            self.step_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.status_play.setText("Scene")
            self.status_play.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 0 8px;")
            self.game_surface.set_runtime(None)
            self.status_fps.setText("")
        else:
            paused = state == "paused"
            self.play_button.setText("Resume" if paused else "Pause")
            self.play_button.setIcon(icon("play" if paused else "pause", "#0d1a12", 48))
            self.pause_action.setEnabled(True)
            self.pause_button.setEnabled(True)
            self.step_button.setEnabled(True)
            self.stop_button.setEnabled(True)
            self.game_surface.set_runtime(document.runtime)
            self.status_play.setText("Paused" if paused else "Playing")
            self.status_play.setStyleSheet(
                f"color: {COLORS['yellow'] if paused else COLORS['green']};"
                " padding: 0 8px; font-weight: 600;")
        self._refresh_title()
        self._refresh_actions()
        self._refresh_status()
        if self.tabs.currentWidget() is self.game_surface:
            self.game_surface.setFocus(Qt.OtherFocusReason)

    def _on_scene_changed(self, reason: str) -> None:
        self._refresh_status()
        if self.document.is_playing:
            self.game_surface.update()
            self.scene_view.game_surface.update()

    def _on_log_message(self, level: str, text: str) -> None:
        if level in ("warn", "error"):
            self.statusBar().showMessage(text, 5000)

    def _on_cursor(self, world) -> None:
        self.status_cursor.setText(f"{world.x:+.2f}, {world.y:+.2f}")

    def _on_tab_changed(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if widget is self.game_surface:
            self.game_surface.set_runtime(self.document.runtime)
            self.game_surface.setFocus(Qt.OtherFocusReason)
        elif widget is self.view3d:
            self.view3d.update()
            self.view3d.setFocus(Qt.OtherFocusReason)

    def _refresh_title(self) -> None:
        document = self.document
        marker = " *" if document.dirty else ""
        mode = ""
        if document.play_state == "playing":
            mode = "   [PLAYING]"
        elif document.play_state == "paused":
            mode = "   [PAUSED]"
        self.setWindowTitle(
            f"{self.project.name} \u2014 {document.scene_name}{marker}{mode}   |   Pebble Engine")
        self.toolbar_project.setText(self.project.name)

    def _refresh_actions(self) -> None:
        document = self.document
        playing = document.is_playing
        self.undo_action.setEnabled(document.can_undo() and not playing)
        self.redo_action.setEnabled(document.can_redo() and not playing)
        self.save_action.setEnabled(document.dirty and not playing)
        has_selection = bool(document.selection)
        self.duplicate_action.setEnabled(has_selection and not playing)
        self.delete_action.setEnabled(has_selection and not playing)
        self.play_button.setEnabled(True)
        self.step_action.setEnabled(True)

    def _refresh_mode(self) -> None:
        self.mode_3d_action.blockSignals(True)
        self.mode_3d_action.setChecked(self.document.scene.is_3d)
        self.mode_3d_action.blockSignals(False)

    def _refresh_status(self) -> None:
        stats = self.document.stats()
        selection = len(self.document.selection)
        self.status_selection.setText(f"{selection} selected" if selection else "")
        self.status_stats.setText(
            f"{stats['objects']} objects   \u2022   {stats['components']} components")

    def _refresh_scenes(self) -> None:
        paths = self.project.scene_paths()
        self.scene_combo.blockSignals(True)
        self.scene_combo.clear()
        for path in paths:
            label = os.path.splitext(os.path.basename(path))[0]
            self.scene_combo.addItem(label, path)
        index = self.scene_combo.findData(self.document.scene_path)
        if index >= 0:
            self.scene_combo.setCurrentIndex(index)
        self.scene_combo.blockSignals(False)

    def _scene_combo_changed(self, index: int) -> None:
        path = self.scene_combo.itemData(index)
        if path and path != self.document.scene_path:
            self.open_scene_path(str(path))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown", False):
            self._shown = True
            QTimer.singleShot(0, self.scene_view.canvas.frame_game_camera)

    # ------------------------------------------------------------------ tools
    def _set_tool(self, name: str) -> None:
        self.scene_view.canvas.tool = name
        self.scene_view.canvas.update()
        tips = {"select": "Select tool", "move": "Move tool",
                "rotate": "Rotate tool", "scale": "Scale tool"}
        self.statusBar().showMessage(tips.get(name, name), 1500)

    def _toggle_grid(self, checked: bool) -> None:
        self.scene_view.canvas.show_grid = checked
        self.scene_view.canvas.update()

    def _toggle_snap(self, checked: bool) -> None:
        self.scene_view.canvas.snap = checked

    def frame_all(self) -> None:
        self.tabs.setCurrentWidget(self.scene_view)
        self.scene_view.canvas.frame_all()

    def focus_selected(self) -> None:
        self.tabs.setCurrentWidget(self.scene_view)
        self.scene_view.canvas.focus_selected()

    def reset_view(self) -> None:
        canvas = self.scene_view.canvas
        canvas.camera.position = __import__("pebble.math2d", fromlist=["Vec2"]).Vec2(0, 0)
        canvas.camera.ortho_height = 12.0
        canvas.update()
        self.view3d.reset_view()

    # -------------------------------------------------------------------- 3D
    def _toggle_3d_scene(self, checked: bool) -> None:
        self.document.set_render_mode("3d" if checked else "2d")
        if checked:
            self.tabs.setCurrentWidget(self.view3d)
            self.view3d.frame_all()
            self.statusBar().showMessage(
                "3D mode on - set Z on transforms and tune the camera's Pitch/Field of View",
                5000)
        else:
            self.tabs.setCurrentWidget(self.scene_view)
            self.statusBar().showMessage("3D mode off - scene renders flat again", 3000)
        self._refresh_mode()

    def open_3d_docs(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for path in (os.path.join(root, "docs", "3d.md"),
                     os.path.join(self.project.root, "docs", "3d.md")):
            if os.path.exists(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                return
        QMessageBox.information(self, "3D Mode Guide",
                                "See docs/3d.md in the Pebble installation folder.")

    # ------------------------------------------------------------------ play
    def toggle_play(self) -> None:
        document = self.document
        if document.play_state == "stopped":
            document.play()
            self.tabs.setCurrentWidget(self.scene_view)
            self.scene_view.game_surface.setFocus(Qt.OtherFocusReason)
        elif document.play_state == "paused":
            document.resume()
        else:
            document.pause()

    def step_frame(self) -> None:
        self.document.step()
        self.scene_view.game_surface.update()
        self.game_surface.update()

    # ------------------------------------------------------------------ objects
    def create_builtin(self, name: str, kind: str) -> None:
        obj = self.document.create_object(name)
        if obj is None:
            return
        if kind == "text":
            obj.add_component(TextRenderer)
        elif kind == "camera":
            obj.add_component(Camera)
        elif kind == "canvas":
            obj.add_component(Canvas)
        elif kind == "particles":
            obj.add_component(ParticleEmitter)
        self.document.touch("create", hierarchy=True, inspector=True)

    def create_sprite_dialog(self) -> None:
        textures = [a.rel for a in self.document.assets.scan() if a.kind == "texture"]
        if not textures:
            QMessageBox.information(self, "No images",
                                    "Import images with the Assets panel first.")
            return
        choice, ok = QInputDialog.getItem(self, "Create Sprite", "Image:", textures, 0, False)
        if ok and choice:
            self.document.create_sprite_object(str(choice))

    def _create_sprite(self, rel: str) -> None:
        canvas = self.scene_view.canvas
        center = canvas.camera.position.copy()
        self.document.create_sprite_object(rel, center)
        self.tabs.setCurrentWidget(self.scene_view)

    def select_all(self) -> None:
        if self.document.is_playing:
            return
        self.document.select([obj.id for obj in self.document.scene.all_objects()])

    # ------------------------------------------------------------------ scenes
    def _confirm_discard(self) -> bool:
        document = self.document
        if not document.dirty:
            return True
        answer = QMessageBox.question(
            self, "Unsaved changes",
            f"Save changes to {document.scene_name}?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        )
        if answer == QMessageBox.Save:
            return document.save_scene()
        return answer == QMessageBox.Discard

    def save_scene(self) -> None:
        if self.document.is_playing:
            self.statusBar().showMessage("Stop play mode before saving.", 3000)
            return
        if self.document.scene_path:
            self.document.save_scene()
        else:
            self.save_scene_as()

    def save_scene_as(self) -> None:
        default = os.path.join(self.project.root, "scenes", f"{self.document.scene_name}.pebblescene")
        path, _ = QFileDialog.getSaveFileName(self, "Save Scene As", default,
                                              "Pebble Scene (*.pebblescene)")
        if not path:
            return
        rel = self.project.assets.relative(path)
        self.document.save_scene_as(rel)
        self._refresh_scenes()

    def open_scene_dialog(self) -> None:
        start = os.path.join(self.project.root, "scenes")
        path, _ = QFileDialog.getOpenFileName(self, "Open Scene", start,
                                              "Pebble Scene (*.pebblescene)")
        if path:
            self.open_scene_path(self.project.assets.relative(path))

    def open_scene_path(self, rel: str) -> None:
        if rel == self.document.scene_path:
            return
        if not self._confirm_discard():
            return
        self.document.open_scene(rel)
        self._refresh_scenes()
        self.scene_view.canvas.frame_all()
        self.tabs.setCurrentWidget(self.scene_view)

    def new_scene(self) -> None:
        name, ok = QInputDialog.getText(self, "New Scene", "Scene name:", text="Scene")
        if not ok or not name.strip():
            return
        if not self._confirm_discard():
            return
        self.document.new_scene(name.strip())
        self._refresh_scenes()
        self.scene_view.canvas.frame_all()

    # ------------------------------------------------------------------ editors
    def open_graph_editor(self, component) -> None:
        dialog = GraphEditorDialog(self.document, component, self)
        dialog.exec()
        self.inspector.rebuild()

    def open_animation_dialog(self, component) -> None:
        dialog = AnimationDialog(self.document, component, self)
        dialog.exec()
        self.inspector.rebuild()

    def open_tilemap_dialog(self, component) -> None:
        dialog = TilemapDialog(self.document, component, self)
        dialog.exec()
        self.inspector.rebuild()

    def open_script(self, rel: str) -> None:
        if not rel:
            return
        if rel in self._script_dialogs and self._script_dialogs[rel].isVisible():
            self._script_dialogs[rel].raise_()
            self._script_dialogs[rel].activateWindow()
            return
        dialog = ScriptEditorDialog(self.document, rel, self)
        dialog.finished.connect(lambda _r, path=rel: self._script_dialogs.pop(path, None))
        self._script_dialogs[rel] = dialog
        dialog.show()

    # ------------------------------------------------------------------ dialogs
    def project_settings(self) -> None:
        dialog = ProjectSettingsDialog(self.document, self)
        if dialog.exec() == ProjectSettingsDialog.Accepted:
            self._refresh_title()
            self._refresh_scenes()

    def build_game(self) -> None:
        BuildDialog(self.document, self).exec()

    def show_about(self) -> None:
        AboutDialog(self).exec()

    def edit_collider_in_scene(self, component) -> None:
        """Enter collider-shape editing with the component selected in the Inspector."""
        obj = component.game_object
        if obj is None:
            return
        self.document.select([obj.id])
        self.tabs.setCurrentWidget(self.scene_view)
        canvas = self.scene_view.canvas
        canvas.set_collider_edit(True, component)
        canvas.setFocus(Qt.MouseFocusReason)
        self.statusBar().showMessage(
            "Editing collider - drag the green handles, press Esc when done", 4000)

    def open_python_docs(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for path in (os.path.join(root, "docs", "python-api.md"),
                     os.path.join(self.project.root, "docs", "python-api.md")):
            if os.path.exists(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                return
        QMessageBox.information(self, "Python Scripting Reference",
                                "See docs/python-api.md in the Pebble installation folder.")

    def open_docs(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        candidates = [
            os.path.join(self.project.root, "README.md"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))), "README.md"),
        ]
        for path in candidates:
            if os.path.exists(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                return
        QMessageBox.information(self, "Documentation",
                                "Documentation is in README.md next to the editor.")

    # ------------------------------------------------------------------ project
    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        hub = ProjectHubDialog(self)
        if hub.exec() == ProjectHubDialog.Accepted and hub.project is not None:
            self._launch_project(hub.project)

    def open_project(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Pebble Project", "",
            "Pebble Project (project.pebble);;All Files (*)")
        if not path:
            return
        try:
            project = Project.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not open project", str(exc))
            return
        add_recent_project(project.root)
        self._launch_project(project)

    def _launch_project(self, project: Project) -> None:
        window = MainWindow(project)
        _WINDOWS.append(window)
        window.show()
        self._force_close = True
        self.close()

    def reset_layout(self) -> None:
        for dock, area in (
            (self.hierarchy_dock, Qt.LeftDockWidgetArea),
            (self.assets_dock, Qt.LeftDockWidgetArea),
            (self.inspector_dock, Qt.RightDockWidgetArea),
            (self.console_dock, Qt.BottomDockWidgetArea),
        ):
            dock.setFloating(False)
            dock.show()
            self.addDockWidget(area, dock)
        self.splitDockWidget(self.hierarchy_dock, self.assets_dock, Qt.Vertical)
        self.resizeDocks([self.inspector_dock], [350], Qt.Horizontal)
        self.resizeDocks([self.console_dock], [180], Qt.Vertical)
        self.tabs.setCurrentWidget(self.scene_view)

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:
        if self._force_close:
            self._timer.stop()
            self._restore_streams()
            event.accept()
            return
        if not self._confirm_discard():
            event.ignore()
            return
        if self.document.is_playing:
            self.document.stop()
        self._timer.stop()
        self._restore_streams()
        for dialog in list(self._script_dialogs.values()):
            dialog.blockSignals(True)
            dialog.close()
        if self in _WINDOWS:
            _WINDOWS.remove(self)
        event.accept()
