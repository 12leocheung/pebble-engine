"""Editor document: the single source of truth for the editor UI.

Owns the project, the edited scene, selection, undo history, play state and
the live runtime.  Panels observe it through Qt signals instead of talking to
each other, which keeps the editor decoupled and predictable.
"""

from __future__ import annotations

import copy
import json
import os
import time
from typing import Dict, List, Optional, Type

from PySide6.QtCore import QObject, Signal

from ..components import Camera, ScriptComponent, SpriteRenderer, VisualScript
from ..math2d import Vec2
from ..physics import CircleCollider, Collider, PhysicsWorld
from ..runtime import Runtime
from ..scene import Component, GameObject, Scene

__all__ = ["EditorDocument"]

MAX_UNDO = 100


class EditorDocument(QObject):
    scene_changed = Signal(str)          # viewport should repaint
    scene_replaced = Signal()            # scene object replaced (load/undo)
    hierarchy_changed = Signal()
    selection_changed = Signal()
    project_changed = Signal()
    play_state_changed = Signal(str)     # stopped / playing / paused
    log_message = Signal(str, str)       # level, text
    dirty_changed = Signal(bool)

    def __init__(self, project, scene: Optional[Scene] = None,
                 scene_path: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.project = project
        self.assets = project.assets
        self.scene_path = scene_path or project.start_scene
        if scene is None:
            scene = project.load_scene(self.scene_path) if os.path.exists(
                project.absolute(self.scene_path)) else project.new_scene("Main")
        self.scene: Scene = scene
        self.scene.path = self.scene_path
        self.scene.name = os.path.splitext(os.path.basename(self.scene_path))[0]
        self._selection: List[str] = []
        self._undo: List[tuple] = []
        self._redo: List[tuple] = []
        self._last_edit: tuple = ("", 0.0)
        self._dirty = False
        self.runtime: Optional[Runtime] = None
        self.play_state = "stopped"
        self._suspend_scene = False
        # Collider picked for in-viewport shape editing (see EditCanvas).
        self.collider_edit_target: Optional[Collider] = None

    # -- properties -----------------------------------------------------------
    @property
    def is_playing(self) -> bool:
        return self.runtime is not None

    @property
    def is_paused(self) -> bool:
        return self.play_state == "paused"

    @property
    def display_scene(self) -> Scene:
        if self.runtime is not None:
            return self.runtime.scene
        return self.scene

    @property
    def dirty(self) -> bool:
        return self._dirty

    @property
    def scene_name(self) -> str:
        return os.path.splitext(os.path.basename(self.scene_path or "Untitled"))[0]

    @property
    def selection(self) -> List[str]:
        return list(self._selection)

    def selected_objects(self) -> List[GameObject]:
        scene = self.display_scene
        found = []
        for object_id in self._selection:
            obj = scene.find_by_id(object_id)
            if obj is not None:
                found.append(obj)
        return found

    def primary_object(self) -> Optional[GameObject]:
        objects = self.selected_objects()
        return objects[0] if objects else None

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_label(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    # -- selection ------------------------------------------------------------
    def select(self, object_ids, additive: bool = False) -> None:
        if isinstance(object_ids, str):
            object_ids = [object_ids]
        if additive:
            merged = list(self._selection)
            for object_id in object_ids:
                if object_id in merged:
                    merged.remove(object_id)
                else:
                    merged.append(object_id)
            self._selection = merged
        else:
            self._selection = [str(i) for i in object_ids]
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        self._selection = []
        self.selection_changed.emit()

    # -- undo -----------------------------------------------------------------
    def _snapshot(self) -> dict:
        return self.scene.to_dict()

    def begin_edit(self, label: str, coalesce: bool = False) -> None:
        if self.is_playing:
            return
        now = time.monotonic()
        if coalesce and self._last_edit[0] == label and now - self._last_edit[1] < 1.5:
            self._last_edit = (label, now)
            return
        self.push_undo(label)
        self._last_edit = (label, now)

    def push_undo(self, label: str = "Edit") -> None:
        if self.is_playing:
            return
        snapshot = self._snapshot()
        if self._undo and self._undo[-1][1] == snapshot:
            self._undo[-1] = (label, snapshot, list(self._selection), self.scene_path)
            self._redo.clear()
            return
        self._undo.append((label, snapshot, list(self._selection), self.scene_path))
        if len(self._undo) > MAX_UNDO:
            self._undo.pop(0)
        self._redo.clear()

    def undo(self) -> None:
        if self.is_playing or not self._undo:
            return
        label, before, selection, path = self._undo.pop()
        self._redo.append((label, self._snapshot(), list(self._selection), self.scene_path))
        self._restore(before, selection, path)
        self.log_message.emit("info", f"Undo: {label}")

    def redo(self) -> None:
        if self.is_playing or not self._redo:
            return
        label, after, selection, path = self._redo.pop()
        self._undo.append((label, self._snapshot(), list(self._selection), self.scene_path))
        self._restore(after, selection, path)
        self.log_message.emit("info", f"Redo: {label}")

    def _restore(self, data: dict, selection: List[str], path: Optional[str]) -> None:
        name = self.scene.name
        scene = Scene.from_dict(data)
        scene.name = name
        if path:
            scene.path = path
            self.scene_path = path
        self.scene = scene
        self._selection = [i for i in selection if scene.find_by_id(i)]
        self._dirty = True
        self.dirty_changed.emit(True)
        self.scene_replaced.emit()
        self.hierarchy_changed.emit()
        self.selection_changed.emit()
        self.scene_changed.emit("undo")

    # -- dirty ----------------------------------------------------------------
    def mark_dirty(self) -> None:
        if not self._dirty:
            self._dirty = True
            self.dirty_changed.emit(True)

    def touch(self, reason: str = "edit", hierarchy: bool = False,
              inspector: bool = False) -> None:
        self.mark_dirty()
        self.scene_changed.emit(reason)
        if hierarchy:
            self.hierarchy_changed.emit()
        if inspector:
            self.selection_changed.emit()

    # -- scene io -------------------------------------------------------------
    def save_scene(self) -> bool:
        try:
            self.project.save_scene(self.scene, self.scene_path)
        except Exception as exc:
            self.log_message.emit("error", f"Could not save scene: {exc}")
            return False
        self._dirty = False
        self.dirty_changed.emit(False)
        self.log_message.emit("info", f"Saved {self.scene_path}")
        return True

    def save_scene_as(self, rel_path: str) -> None:
        if not rel_path.endswith(".pebblescene"):
            rel_path += ".pebblescene"
        self.scene_path = rel_path
        self.scene.name = os.path.splitext(os.path.basename(rel_path))[0]
        self.scene.path = rel_path
        self.save_scene()
        self.project_changed.emit()

    def open_scene(self, rel_path: str) -> bool:
        if self.is_playing:
            self.stop()
        try:
            scene = self.project.load_scene(rel_path)
        except Exception as exc:
            self.log_message.emit("error", f"Could not open scene: {exc}")
            return False
        self.scene = scene
        self.scene_path = rel_path
        self._undo.clear()
        self._redo.clear()
        self._selection = []
        self._dirty = False
        self.dirty_changed.emit(False)
        self.scene_replaced.emit()
        self.hierarchy_changed.emit()
        self.selection_changed.emit()
        self.scene_changed.emit("open")
        self.log_message.emit("info", f"Opened {rel_path}")
        return True

    def new_scene(self, name: str = "Scene") -> None:
        if self.is_playing:
            self.stop()
        rel = self.project.unique_scene_path(name)
        scene = self.project.new_scene(name)
        self.project.save_scene(scene, rel)
        self.scene = scene
        self.scene_path = rel
        self._undo.clear()
        self._redo.clear()
        self._selection = []
        self._dirty = False
        self.dirty_changed.emit(False)
        self.scene_replaced.emit()
        self.hierarchy_changed.emit()
        self.selection_changed.emit()
        self.project_changed.emit()
        self.scene_changed.emit("new")

    def set_render_mode(self, mode: str) -> None:
        """Switch the scene between flat 2D and perspective 3D rendering."""
        if not self._guard():
            return
        mode = "3d" if str(mode).lower() == "3d" else "2d"
        if self.scene.render_mode == mode:
            return
        self.begin_edit("3D Mode")
        self.scene.render_mode = mode
        self.touch("render_mode", inspector=True)
        self.log_message.emit(
            "info",
            "Scene render mode: 3D perspective (objects also use Z)" if mode == "3d"
            else "Scene render mode: 2D",
        )

    def save_project(self) -> None:
        try:
            self.project.save()
            self.project_changed.emit()
            self.log_message.emit("info", "Project saved")
        except Exception as exc:
            self.log_message.emit("error", f"Could not save project: {exc}")

    def set_start_scene(self, rel_path: str) -> None:
        self.project.start_scene = rel_path
        self.project.save()
        self.project_changed.emit()
        self.log_message.emit("info", f"Start scene set to {rel_path}")

    # -- play mode ------------------------------------------------------------
    def play(self) -> None:
        if self.runtime is not None:
            return
        runtime_scene = self.scene.clone()
        runtime_scene.path = self.scene.path
        runtime_scene.name = self.scene.name
        runtime = Runtime(runtime_scene, self.project.assets,
                          self.project.viewport, self.project)
        runtime.log_callback = lambda message: self.log_message.emit("info", message)
        self.runtime = runtime
        runtime.start()
        self.play_state = "playing"
        self.play_state_changed.emit("playing")
        self.hierarchy_changed.emit()
        self.scene_changed.emit("play")

    def pause(self) -> None:
        if self.runtime is None:
            return
        self.runtime.paused = True
        self.play_state = "paused"
        self.play_state_changed.emit("paused")

    def resume(self) -> None:
        if self.runtime is None:
            return
        self.runtime.paused = False
        self.play_state = "playing"
        self.play_state_changed.emit("playing")

    def toggle_pause(self) -> None:
        if self.runtime is None:
            return
        if self.play_state == "paused":
            self.resume()
        else:
            self.pause()

    def step(self) -> None:
        if self.runtime is None:
            self.play()
        if self.runtime is None:
            return
        was_paused = self.runtime.paused
        self.runtime.paused = False
        self.runtime.tick(1 / 60.0)
        self.runtime.paused = True
        self.play_state = "paused"
        self.play_state_changed.emit("paused")
        self.scene_changed.emit("step")

    def stop(self) -> None:
        if self.runtime is None:
            return
        self.runtime.stop()
        self.runtime = None
        self.play_state = "stopped"
        self._selection = []
        self.play_state_changed.emit("stopped")
        self.hierarchy_changed.emit()
        self.selection_changed.emit()
        self.scene_changed.emit("stop")

    def tick(self, dt: float) -> None:
        if self.runtime is None or self.play_state != "playing":
            return
        self.runtime.tick(dt)
        if self.runtime.quit_requested:
            self.stop()

    # -- object editing -------------------------------------------------------
    def _guard(self) -> bool:
        return not self.is_playing

    def create_object(self, name: str = "GameObject",
                      parent: Optional[GameObject] = None) -> Optional[GameObject]:
        if not self._guard():
            return None
        self.begin_edit(f"Create {name}")
        obj = self.scene.create_object(name, parent)
        self._selection = [obj.id]
        self.touch("create", hierarchy=True, inspector=True)
        self.selection_changed.emit()
        return obj

    def create_sprite_object(self, asset_rel: str, position: Optional[Vec2] = None) -> Optional[GameObject]:
        if not self._guard():
            return None
        from ..components import SpriteRenderer

        name = os.path.splitext(os.path.basename(asset_rel))[0].replace("_", " ").title()
        self.begin_edit(f"Create {name}")
        obj = self.scene.create_object(name)
        renderer = obj.add_component(SpriteRenderer)
        renderer.sprite = asset_rel
        if position is not None:
            obj.transform.world_position = position
        self._selection = [obj.id]
        self.touch("create", hierarchy=True, inspector=True)
        self.selection_changed.emit()
        self.log_message.emit("info", f"Created sprite from {asset_rel}")
        return obj

    def instantiate_prefab(self, rel_path: str,
                           position: Optional[Vec2] = None) -> Optional[GameObject]:
        if not self._guard():
            return None
        path = self.project.absolute(rel_path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as exc:
            self.log_message.emit("error", f"Could not read prefab: {exc}")
            return None
        object_data = data.get("object", data)
        self.begin_edit("Instantiate Prefab")
        obj = GameObject.from_dict(object_data, self.scene)
        obj.remap_ids()
        self.scene.add_object(obj)
        if position is not None:
            obj.transform.world_position = position
        obj.name = os.path.splitext(os.path.basename(rel_path))[0]
        self._selection = [obj.id]
        self.touch("prefab", hierarchy=True, inspector=True)
        self.selection_changed.emit()
        self.log_message.emit("info", f"Instantiated {obj.name}")
        return obj

    def save_prefab(self, obj: GameObject, rel_path: str) -> str:
        if not rel_path.endswith(".pebbleprefab"):
            rel_path += ".pebbleprefab"
        data = {"format": "pebble.prefab/1", "object": obj.to_dict(True)}
        path = self.project.absolute(rel_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        self.project.assets.invalidate()
        self.project_changed.emit()
        self.log_message.emit("info", f"Saved prefab {rel_path}")
        return rel_path

    def delete_selected(self) -> None:
        if not self._guard():
            return
        objects = self.selected_objects()
        if not objects:
            return
        self.begin_edit("Delete")
        for obj in objects:
            self.scene.remove_object(obj)
        self._selection = []
        self.touch("delete", hierarchy=True, inspector=True)
        self.selection_changed.emit()

    def duplicate_selected(self) -> None:
        if not self._guard():
            return
        objects = self.selected_objects()
        if not objects:
            return
        selected_ids = {obj.id for obj in objects}
        self.begin_edit("Duplicate")
        new_ids = []
        for obj in objects:
            if obj.parent is not None and obj.parent.id in selected_ids:
                continue
            clone = obj.duplicate()
            self.scene.add_object(clone, obj.parent)
            clone.transform.position = clone.transform.position + Vec2(0.3, 0.3)
            new_ids.append(clone.id)
        self._selection = new_ids
        self.touch("duplicate", hierarchy=True, inspector=True)
        self.selection_changed.emit()

    def rename_object(self, obj: GameObject, name: str) -> None:
        if not self._guard() or not name or obj.name == name:
            return
        self.begin_edit("Rename")
        obj.name = name
        self.touch("rename", hierarchy=True, inspector=True)
        self.log_message.emit("info", f"Renamed to {name}")

    def set_object_tag(self, obj: GameObject, tag: str) -> None:
        if not self._guard():
            return
        self.begin_edit("Change Tag")
        obj.tag = tag
        self.touch("tag", hierarchy=True)

    def set_object_layer(self, obj: GameObject, layer: int) -> None:
        if not self._guard():
            return
        self.begin_edit("Change Layer")
        obj.layer = int(layer)
        self.touch("layer", hierarchy=True)

    def set_object_active(self, obj: GameObject, active: bool) -> None:
        if not self._guard():
            return
        self.begin_edit("Set Active")
        obj.active = bool(active)
        self.touch("active", hierarchy=True, inspector=True)

    def set_parent(self, child: GameObject, parent: Optional[GameObject]) -> None:
        if not self._guard() or child is parent:
            return
        self.begin_edit("Reparent")
        try:
            child.set_parent(parent, keep_world=True)
        except ValueError as exc:
            self.log_message.emit("warn", str(exc))
            return
        self.touch("reparent", hierarchy=True, inspector=True)

    def add_component(self, obj: GameObject, component_cls: Type[Component]) -> Optional[Component]:
        if not self._guard():
            return None
        self.begin_edit(f"Add {component_cls.label}")
        component = obj.add_component(component_cls)
        self.touch("component", hierarchy=False, inspector=True)
        return component

    def remove_component(self, component: Component) -> None:
        if not self._guard() or component.game_object is None:
            return
        self.begin_edit(f"Remove {component.type_name}")
        component.game_object.remove_component(component)
        self.touch("component", hierarchy=False, inspector=True)

    def set_property(self, component: Component, name: str, value,
                     label: Optional[str] = None, coalesce: bool = False) -> None:
        if not self._guard():
            return
        obj = component.game_object
        target_label = label or f"Edit {component.type_name}.{name}"
        self.begin_edit(target_label, coalesce=coalesce)
        try:
            setattr(component, name, value)
        except Exception as exc:
            self.log_message.emit("error", f"Could not set {name}: {exc}")
            return
        self.touch("property", hierarchy=(name in ("name", "active", "tag")))

    def fit_collider_to_sprite(self, component: Collider) -> bool:
        """Match a collider to the object's sprite art without touching the sprite."""
        if not self._guard() or component.game_object is None:
            return False
        obj = component.game_object
        renderer = obj.get_component(SpriteRenderer)
        if renderer is None or not renderer.sprite:
            self.log_message.emit(
                "warn", "Fit to Sprite needs a Sprite Renderer with an assigned sprite.")
            return False
        world = renderer.world_size(self.assets)
        scale = obj.transform.world_scale
        local = Vec2(world.x / max(1e-5, abs(scale.x)),
                     world.y / max(1e-5, abs(scale.y)))
        # The sprite is drawn around its pivot, so centre the shape on the art.
        offset = Vec2((0.5 - renderer.pivot.x) * local.x,
                      (0.5 - renderer.pivot.y) * local.y)
        self.begin_edit("Fit Collider to Sprite")
        if isinstance(component, CircleCollider):
            component.radius = max(0.01, min(local.x, local.y) * 0.5)
        else:
            component.size = Vec2(max(0.01, local.x), max(0.01, local.y))
        component.offset = offset
        self.touch("collider", inspector=True)
        return True

    def set_script_value(self, component: ScriptComponent, name: str, value,
                         coalesce: bool = False) -> None:
        if not self._guard():
            return
        self.begin_edit(f"Edit {component.script}.{name}", coalesce=coalesce)
        component.values[name] = value
        self.touch("property")

    # -- stats ----------------------------------------------------------------
    def stats(self) -> Dict[str, int]:
        scene = self.display_scene
        objects = scene.all_objects()
        return {
            "objects": len(objects),
            "components": sum(len(o.components) for o in objects),
        }

    def physics_backend(self):
        return PhysicsWorld
