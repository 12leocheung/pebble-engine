"""Game runtime: the thing that actually plays a scene.

The editor's Play button, the standalone player and the render tests all use
this same class, so what you see in the editor is exactly what ships.
"""

from __future__ import annotations

import json
import math
import os
import time as time_module
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from .assets import AssetDatabase
from .audio import AudioSystem
from .components import (
    Camera, DirectionalLight, MeshRenderer, ParticleEmitter, ShapeRenderer,
    SpriteAnimator, SpriteRenderer, TextRenderer, Tilemap, VisualScript,
)
from .constants import DEFAULT_VIEWPORT, PIXELS_PER_UNIT
from .input import Input
from .math2d import Color, Rect, Vec2, clamp
from .math3d import Vec3
from .physics import PhysicsWorld
from .render2d import CameraView, Renderer
from .render3d import Camera3D, Light3D, Renderer3D
from .scene import Component, GameObject, Scene
from .ui import UISystem

__all__ = ["Runtime", "TimeState"]


class TimeState:
    def __init__(self, fixed_delta: float = 1.0 / 60.0):
        self.delta_time = 0.0
        self.unscaled_delta_time = 0.0
        self.time = 0.0
        self.frame_count = 0
        self.time_scale = 1.0
        self.fixed_delta_time = fixed_delta
        self.fps = 0.0
        self._fps_samples: List[float] = []

    def advance(self, dt: float) -> None:
        self.unscaled_delta_time = dt
        self.delta_time = dt * self.time_scale
        self.time += self.delta_time
        self.frame_count += 1
        if dt > 0:
            self._fps_samples.append(1.0 / dt)
            if len(self._fps_samples) > 30:
                self._fps_samples.pop(0)
            self.fps = sum(self._fps_samples) / len(self._fps_samples)


class Runtime:
    """Owns a live scene, its systems, and the frame loop."""

    def __init__(self, scene: Scene, assets: Optional[AssetDatabase] = None,
                 viewport: Tuple[int, int] = DEFAULT_VIEWPORT, project=None):
        self.scene = scene
        self.assets = assets
        self.project = project
        self.viewport = (int(viewport[0]), int(viewport[1]))
        self.input = Input()
        self.input.viewport_size = Vec2(*self.viewport)
        self.time = TimeState()
        self.audio = AudioSystem(assets)
        self.physics = PhysicsWorld(scene)
        self.ui = UISystem(self)
        self.renderer = Renderer(assets)
        self.renderer3d = Renderer3D(assets)
        self._fallback_light = Light3D()
        self.camera_view = CameraView()
        self.camera3d = Camera3D(background=scene.background, viewport=self.viewport)
        self.running = False
        self.paused = False
        self.errors: List[str] = []
        self.logs: List[str] = []
        self.log_callback: Optional[Callable[[str], None]] = None
        self.stats: Dict[str, float] = {}
        self.quit_requested = False
        self.time_scale = 1.0
        self._accumulator = 0.0
        self._scheduled: List[tuple] = []
        self._pending_scene: Optional[str] = None
        self._started = False
        self.max_fixed_steps = 5
        self.event_count = 0
        self.variables: Dict[str, object] = {}
        self._debug_draw: List[tuple] = []

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        self.running = True
        self.paused = False
        self._started = True
        self.time = TimeState()
        self.time.time_scale = self.time_scale
        self.physics = PhysicsWorld(self.scene)
        self.physics.sync_from_scene()
        self.ui = UISystem(self)
        self._prepare_scene(self.scene)
        self.update_camera(0.0)
        self.log(f"{'Play' if self.scene else 'Runtime'} started: {self.scene.name}")

    def _set_component_runtime(self, obj: GameObject) -> None:
        for comp in obj.components:
            comp.runtime = self

    def _prepare_scene(self, scene: Scene) -> None:
        for obj in scene.iter_objects():
            self._set_component_runtime(obj)
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            for comp in obj.components:
                if comp.enabled and not comp._started:
                    comp._started = True
                    try:
                        comp.on_start()
                    except Exception as exc:
                        self.report_error(f"Start error in {obj.name}/{comp.type_name}: {exc}")

    def _prepare_object(self, obj: GameObject) -> None:
        for target in obj.iter_self_and_children():
            self._set_component_runtime(target)
        for target in obj.iter_self_and_children():
            if not target.active_in_hierarchy:
                continue
            for comp in target.components:
                if comp.enabled and not comp._started:
                    comp._started = True
                    try:
                        comp.on_start()
                    except Exception as exc:
                        self.report_error(f"Start error in {target.name}/{comp.type_name}: {exc}")

    def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        for obj in self.scene.iter_objects():
            for comp in obj.components:
                try:
                    comp.on_destroy()
                except Exception:
                    pass
        self.audio.stop_all()
        self._scheduled.clear()
        self.log("Play stopped")

    # -- logging --------------------------------------------------------------
    def log(self, message: str) -> None:
        text = str(message)
        self.logs.append(text)
        if len(self.logs) > 400:
            self.logs.pop(0)
        if self.log_callback is not None:
            try:
                self.log_callback(text)
            except Exception:
                pass

    def report_error(self, message: str) -> None:
        text = str(message)
        self.errors.append(text)
        self.log(f"[error] {text}")

    # -- frame loop ------------------------------------------------------------
    def tick(self, dt: Optional[float] = None) -> None:
        if not self.running or self.paused:
            return
        raw_dt = 1.0 / 60.0 if dt is None else float(dt)
        raw_dt = clamp(raw_dt, 0.0, 0.1)
        if raw_dt <= 0:
            return
        self.time.time_scale = self.time_scale
        self.time.advance(raw_dt)
        dt = self.time.delta_time

        started = time_module.perf_counter()
        self._accumulator += dt
        steps = 0
        while self._accumulator >= self.time.fixed_delta_time and steps < self.max_fixed_steps:
            self._fixed_step(self.time.fixed_delta_time)
            self._accumulator -= self.time.fixed_delta_time
            steps += 1
            if steps >= self.max_fixed_steps:
                self._accumulator = 0.0

        self._update_components(dt)
        self._process_scheduled()
        self._flush_destroyed()
        self.update_camera(dt)
        self.ui.update(dt)
        self._process_scheduled()
        self._flush_destroyed()
        self._debug_draw.clear()
        self.input.end_frame()
        self.stats["frame_ms"] = (time_module.perf_counter() - started) * 1000.0
        self.stats["objects"] = len(self.scene.all_objects())
        self.stats["physics_ms"] = self.physics.last_step_ms

        if self._pending_scene is not None:
            self._switch_scene(self._pending_scene)
            self._pending_scene = None

    # -- steps ----------------------------------------------------------------
    def _fixed_step(self, dt: float) -> None:
        for obj in list(self.scene.iter_objects()):
            if not obj.active_in_hierarchy:
                continue
            for comp in list(obj.components):
                if comp.enabled:
                    try:
                        comp.fixed_update(dt)
                    except Exception as exc:
                        self.report_error(f"FixedUpdate error in {obj.name}/{comp.type_name}: {exc}")
        events = self.physics.step(dt)
        if events:
            self._dispatch_collision_events(events)

    def _update_components(self, dt: float) -> None:
        for obj in list(self.scene.iter_objects()):
            if not obj.active_in_hierarchy:
                continue
            for comp in list(obj.components):
                if comp.enabled:
                    try:
                        comp.update(dt)
                    except Exception as exc:
                        self.report_error(f"Update error in {obj.name}/{comp.type_name}: {exc}")
        # Late update pass.
        for obj in list(self.scene.iter_objects()):
            if not obj.active_in_hierarchy:
                continue
            for comp in list(obj.components):
                if comp.enabled:
                    try:
                        comp.late_update(dt)
                    except Exception:
                        pass

    def _flush_destroyed(self) -> None:
        self.scene.flush_destroyed()

    def _dispatch_collision_events(self, events: List[tuple]) -> None:
        for kind, obj_a, obj_b, normal, point in events:
            if obj_a is None or obj_b is None:
                continue
            self.event_count += 1
            if kind == "collision_enter":
                self._notify(obj_a, "on_collision_enter", obj_b, normal, point)
                self._notify(obj_b, "on_collision_enter", obj_a, -normal, point)
            elif kind == "collision_stay":
                self._notify(obj_a, "on_collision_stay", obj_b, normal)
                self._notify(obj_b, "on_collision_stay", obj_a, -normal)
            elif kind == "collision_exit":
                self._notify(obj_a, "on_collision_exit", obj_b)
                self._notify(obj_b, "on_collision_exit", obj_a)
            elif kind == "trigger_enter":
                self._notify(obj_a, "on_trigger_enter", obj_b)
                self._notify(obj_b, "on_trigger_enter", obj_a)
            elif kind == "trigger_exit":
                self._notify(obj_a, "on_trigger_exit", obj_b)
                self._notify(obj_b, "on_trigger_exit", obj_a)

    def _notify(self, obj: GameObject, method: str, *args) -> None:
        if obj is None or not obj.alive:
            return
        for comp in list(obj.components):
            if not comp.enabled:
                continue
            handler = getattr(comp, method, None)
            if handler is None:
                continue
            try:
                handler(*args)
            except Exception as exc:
                self.report_error(f"{method} error in {obj.name}/{comp.type_name}: {exc}")

    # -- scheduling ------------------------------------------------------------
    def schedule(self, delay: float, callback: Callable[[], None]) -> None:
        self._scheduled.append((self.time.time + max(0.0, float(delay)), callback))

    def _process_scheduled(self) -> None:
        if not self._scheduled:
            return
        due = [item for item in self._scheduled if item[0] <= self.time.time]
        if not due:
            return
        self._scheduled = [item for item in self._scheduled if item[0] > self.time.time]
        for _when, callback in due:
            try:
                callback()
            except Exception as exc:
                self.report_error(f"Scheduled callback error: {exc}")

    # -- camera ----------------------------------------------------------------
    def resolve_camera(self) -> Optional[Camera]:
        return self.scene.camera()

    def update_camera(self, dt: float) -> None:
        camera = self.resolve_camera()
        if camera is not None:
            target = camera.target
            if target is not None and target.alive and target.scene is self.scene:
                current = camera.transform.world_position
                desired = target.transform.world_position + camera.target_offset
                if not camera.follow_x:
                    desired.x = current.x
                if not camera.follow_y:
                    desired.y = current.y
                follow_depth = camera.follow_z and self.scene.render_mode == "3d"
                depth = target.transform.world_z
                if camera.follow_smoothing <= 0:
                    camera.transform.world_position = desired
                    if follow_depth:
                        camera.transform.position_z = depth
                else:
                    factor = 1.0 - math.exp(-camera.follow_smoothing * max(dt, 0.0))
                    camera.transform.world_position = current.lerp(desired, factor)
                    if follow_depth:
                        camera.transform.position_z += (
                            depth - camera.transform.position_z) * factor
            position = camera.camera_position()
            self.camera_view = CameraView(
                position, 0.0, camera.effective_height(), 1.0, camera.background,
            )
        else:
            self.camera_view = CameraView(
                Vec2(0, 0), 0.0, self.viewport[1] / PIXELS_PER_UNIT, 1.0,
                self.scene.background,
            )
        self.camera3d = self._resolve_camera3d(camera)
        self.input.viewport_size = Vec2(*self.viewport)
        if self.scene.render_mode == "3d":
            # In 3D, the mouse points at the z = 0 plane that gameplay lives on.
            hit = self.camera3d.screen_to_plane(self.input.mouse_position, 0.0)
            self.input.mouse_world_position = Vec2(hit.x, hit.y) if hit else Vec2(0, 0)
        else:
            self.input.mouse_world_position = self.camera_view.screen_to_world(
                self.input.mouse_position, self.viewport
            )

    def _resolve_camera3d(self, camera: Optional[Camera]) -> Camera3D:
        if camera is not None:
            return camera.camera3d(self.viewport)
        return Camera3D(
            Vec3(0, 0, 0), 0.0, 18.0, 12.0, 60.0, "perspective",
            self.viewport[1] / PIXELS_PER_UNIT, self.viewport,
            self.scene.background,
        )

    def screen_to_world(self, point: Vec2) -> Vec2:
        return self.camera_view.screen_to_world(point, self.viewport)

    def world_to_screen(self, point: Vec2) -> Vec2:
        return self.camera_view.world_to_screen(point, self.viewport)

    # -- objects ---------------------------------------------------------------
    def find(self, name: str) -> Optional[GameObject]:
        return self.scene.find(name)

    def find_with_tag(self, tag: str) -> Optional[GameObject]:
        return self.scene.find_with_tag(tag)

    def destroy(self, obj: GameObject) -> None:
        if obj is not None:
            obj.destroy()

    def instantiate(self, template: GameObject, position: Optional[Vec2] = None,
                    parent: Optional[GameObject] = None) -> GameObject:
        clone = GameObject.from_dict(template.to_dict(True), self.scene)
        clone.remap_ids()
        if position is None:
            position = template.transform.world_position
        self.scene.add_object(clone, parent)
        clone.transform.world_position = position
        self._prepare_object(clone)
        return clone

    def spawn_prefab(self, prefab_path: str, position: Vec2,
                     parent: Optional[GameObject] = None) -> Optional[GameObject]:
        data = self._load_prefab(prefab_path)
        if data is None:
            return None
        return self.spawn_from_dict(data, position, parent)

    def spawn_from_dict(self, data: dict, position: Vec2,
                        parent: Optional[GameObject] = None) -> Optional[GameObject]:
        obj_data = data.get("object") if "object" in data else data
        if not isinstance(obj_data, dict):
            return None
        clone = GameObject.from_dict(obj_data, self.scene)
        clone.remap_ids()
        self.scene.add_object(clone, parent)
        clone.transform.world_position = position
        self._prepare_object(clone)
        return clone

    def _load_prefab(self, prefab_path: str) -> Optional[dict]:
        if not prefab_path:
            return None
        if self.assets is not None:
            path = self.assets.absolute(prefab_path)
        else:
            path = prefab_path
        if not os.path.exists(path):
            self.report_error(f"Prefab not found: {prefab_path}")
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except Exception as exc:
            self.report_error(f"Could not load prefab {prefab_path}: {exc}")
            return None

    # -- scenes ----------------------------------------------------------------
    def request_scene(self, scene_path: str) -> None:
        self._pending_scene = scene_path

    def _switch_scene(self, scene_path: str) -> None:
        path = scene_path
        if self.assets is not None:
            path = self.assets.absolute(scene_path)
        elif not os.path.isabs(path):
            path = os.path.abspath(scene_path)
        try:
            scene = Scene.load(path)
        except Exception as exc:
            self.report_error(f"Could not load scene {scene_path}: {exc}")
            return
        self.scene = scene
        self.physics = PhysicsWorld(scene)
        self.physics.sync_from_scene()
        for obj in scene.iter_objects():
            for comp in obj.components:
                comp._started = False
        self._prepare_scene(scene)
        self.update_camera(0.0)
        self.log(f"Loaded scene: {scene.name}")

    def quit(self) -> None:
        self.quit_requested = True
        self.running = False

    # -- rendering -------------------------------------------------------------
    def collect_draw_items(self) -> List[tuple]:
        items: List[tuple] = []
        sequence = 0
        for obj in self.scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            for comp in obj.components:
                if not comp.enabled:
                    continue
                if isinstance(comp, SpriteRenderer):
                    if not comp.visible:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "sprite", comp))
                    sequence += 1
                elif isinstance(comp, Tilemap):
                    if not comp.visible:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "tilemap", comp))
                    sequence += 1
                elif isinstance(comp, ShapeRenderer):
                    if not comp.visible:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "shape", comp))
                    sequence += 1
                elif isinstance(comp, MeshRenderer):
                    if not comp.visible:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "mesh", comp))
                    sequence += 1
                elif isinstance(comp, TextRenderer):
                    if not comp.visible:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "text", comp))
                    sequence += 1
                elif isinstance(comp, ParticleEmitter):
                    if not comp.particles:
                        continue
                    world_y = comp.transform.world_position.y
                    items.append(((comp.sorting_layer, comp.order, world_y, sequence), "particles", comp))
                    sequence += 1
        items.sort(key=lambda item: item[0])
        return items

    def render(self, painter: QPainter, viewport: Optional[Tuple[int, int]] = None) -> None:
        target_viewport = viewport or self.viewport
        if self.scene.render_mode == "3d":
            self._render_3d(painter, target_viewport)
        else:
            self.renderer.begin(painter, target_viewport, self.camera_view, clear=True)
            for _key, kind, comp in self.collect_draw_items():
                if kind == "sprite":
                    self.renderer.draw_sprite_component(comp, self.assets)
                elif kind == "tilemap":
                    self.renderer.draw_tilemap(comp, self.assets)
                elif kind == "shape":
                    self.renderer.draw_shape_component(comp)
                elif kind == "mesh":
                    self.renderer.draw_mesh_component(comp)
                elif kind == "text":
                    self._draw_text_component(comp)
                elif kind == "particles":
                    self.renderer.draw_particles(comp, self.assets)
            self.renderer.end()
        self.ui.render(painter, target_viewport)

    def scene_light(self) -> Light3D:
        """The first active directional light in the scene, or a default."""
        for obj in self.scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            for comp in obj.components:
                if isinstance(comp, DirectionalLight) and comp.enabled:
                    return comp.to_light()
        return self._fallback_light

    @staticmethod
    def component_position_3d(comp) -> Vec3:
        position = comp.transform.world_position
        return Vec3(position.x, position.y, comp.transform.world_z)

    def _render_3d(self, painter: QPainter, viewport: Tuple[int, int]) -> None:
        camera = self.camera3d
        target = (float(viewport[0]), float(viewport[1]))
        if camera.viewport != target:
            camera = camera.with_viewport(target, self.scene.background)
            self.camera3d = camera
        self.renderer3d.light = self.scene_light()
        self.renderer3d.begin(painter, target, camera, clear=True)
        items: List[tuple] = []
        for _key, kind, comp in self.collect_draw_items():
            depth = self.renderer3d.depth_of(self.component_position_3d(comp))
            if depth is None:
                continue
            layer = int(getattr(comp, "sorting_layer", 0))
            order = int(getattr(comp, "order", 0))
            items.append(((layer, -depth, order), kind, comp))
        items.sort(key=lambda item: item[0])
        for _key, kind, comp in items:
            try:
                if kind == "sprite":
                    self.renderer3d.draw_sprite_component(comp, self.assets)
                elif kind == "tilemap":
                    self.renderer3d.draw_tilemap(comp, self.assets)
                elif kind == "shape":
                    self.renderer3d.draw_shape_component(comp)
                elif kind == "mesh":
                    self.renderer3d.draw_mesh_component(comp)
                elif kind == "text":
                    self.renderer3d.draw_text_component(comp)
                elif kind == "particles":
                    self.renderer3d.draw_particles(comp, self.assets)
            except Exception as exc:
                self.report_error(f"3D render error in {comp.type_name}: {exc}")
        self.renderer3d.end()

    def _draw_text_component(self, comp: TextRenderer) -> None:
        matrix = comp.transform.world_matrix()
        position = Vec2(matrix[4], matrix[5])
        scale = comp.transform.world_scale
        self.renderer.draw_text(
            comp.text, position, comp.size * abs(scale.y), comp.color, comp.font,
            comp.align, comp.width, comp.bold, comp.italic, comp.line_spacing,
            comp.transform.world_rotation,
        )

    def capture_frame(self, width: Optional[int] = None, height: Optional[int] = None) -> QImage:
        """Render the current frame to an offscreen image (screenshots/tests)."""
        width = int(width or self.viewport[0])
        height = int(height or self.viewport[1])
        image = QImage(width, height, QImage.Format_ARGB32)
        image.fill(QColor("#000000"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing, True)
        self.render(painter, (width, height))
        painter.end()
        return image

    def debug_draw(self, kind: str, *args, color: Color = None) -> None:
        self._debug_draw.append((kind, args, color))

    # -- introspection ---------------------------------------------------------
    def component_count(self) -> int:
        return sum(len(obj.components) for obj in self.scene.iter_objects())

    def __repr__(self) -> str:
        return f"<Runtime {self.scene.name} objects={len(self.scene.all_objects())}>"
