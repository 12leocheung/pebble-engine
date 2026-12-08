"""The editor's 3D viewport.

An orbit camera that renders the edited scene with the same perspective
renderer the game uses, so what you see here is what play mode shows.  The
Scene tab stays a flat plan view (best for precise 2D editing); this tab is for
judging depth, layout and the camera angle.
"""

from __future__ import annotations

import math
from typing import List

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..components import (
    DirectionalLight, MeshRenderer, ParticleEmitter, ShapeRenderer,
    SpriteRenderer, TextRenderer, Tilemap,
)
from ..math2d import Color, Vec2, clamp
from ..math3d import Vec3
from ..render3d import Camera3D, Light3D, Renderer3D
from .theme import COLORS, editor_font

__all__ = ["View3D"]


class View3D(QWidget):
    """Interactive perspective preview of the scene being edited."""

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.renderer = Renderer3D(document.assets)
        self.yaw = -24.0
        self.pitch = 20.0
        self.distance = 18.0
        self.target = Vec3(0.0, 0.0, 0.0)
        self.show_grid = True
        self._drag = None
        self._press = QPointF()
        self._press_target = None
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.document.selection_changed.connect(self.update)
        self.document.scene_changed.connect(lambda *_: self.update())
        self.document.scene_replaced.connect(self._on_scene_replaced)

    # -- camera ---------------------------------------------------------------
    def camera(self) -> Camera3D:
        scene = self.document.scene
        background = scene.background if scene is not None else Color.from_hex("#151a22")
        return Camera3D(self.target, self.yaw, self.pitch, self.distance, 55.0,
                        "perspective", 12.0, (self.width(), self.height()), background)

    def frame_all(self) -> None:
        scene = self.document.scene
        points: List[Vec3] = []
        if scene is not None:
            for obj in scene.iter_objects():
                position = obj.transform.world_position
                points.append(Vec3(position.x, position.y, obj.transform.world_z))
        if not points:
            self.target = Vec3(0, 0, 0)
            self.distance = 18.0
            self.update()
            return
        center = Vec3(
            sum(p.x for p in points) / len(points),
            sum(p.y for p in points) / len(points),
            sum(p.z for p in points) / len(points),
        )
        radius = max(1.0, max((p - center).length() for p in points))
        self.target = center
        self.distance = clamp(radius * 2.6, 5.0, 400.0)
        self.update()

    def reset_view(self) -> None:
        self.yaw = -24.0
        self.pitch = 20.0
        self.distance = 18.0
        self.target = Vec3(0, 0, 0)
        self.update()

    def _on_scene_replaced(self) -> None:
        self.frame_all()

    # -- painting -------------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#0d1117"))
        camera = self.camera()
        scene = self.document.scene
        self.renderer.light = self._scene_light(scene)
        self.renderer.begin(painter, (self.width(), self.height()), camera, clear=True)
        if scene is not None:
            for kind, comp in self._sorted_items(scene, camera):
                try:
                    if kind == "sprite":
                        self.renderer.draw_sprite_component(comp, self.document.assets)
                    elif kind == "tilemap":
                        self.renderer.draw_tilemap(comp, self.document.assets)
                    elif kind == "shape":
                        self.renderer.draw_shape_component(comp)
                    elif kind == "mesh":
                        self.renderer.draw_mesh_component(comp)
                    elif kind == "text":
                        self.renderer.draw_text_component(comp)
                    elif kind == "particles":
                        self.renderer.draw_particles(comp, self.document.assets)
                except Exception:
                    pass
        self.renderer.end()
        if self.show_grid:
            # Over the scene, faintly, so the ground grid reads on a solid floor.
            self._draw_grid(painter, camera)
        self._draw_selection(painter, camera)
        self._draw_axis_triad(painter, camera)
        self._draw_hud(painter)
        painter.end()

    def _scene_light(self, scene) -> Light3D:
        """Match play mode: the scene's first directional light, or the default."""
        if scene is not None:
            for obj in scene.iter_objects():
                if not obj.active_in_hierarchy:
                    continue
                for comp in obj.components:
                    if isinstance(comp, DirectionalLight) and comp.enabled:
                        return comp.to_light()
        return Light3D()

    def _sorted_items(self, scene, camera: Camera3D) -> List[tuple]:
        items = []
        sequence = 0
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            position = obj.transform.world_position
            world_z = obj.transform.world_z
            depth = camera.depth_of(Vec3(position.x, position.y, world_z))
            for comp in obj.components:
                if not comp.enabled:
                    continue
                if isinstance(comp, SpriteRenderer):
                    if not comp.visible:
                        continue
                    kind = "sprite"
                elif isinstance(comp, Tilemap):
                    if not comp.visible:
                        continue
                    kind = "tilemap"
                elif isinstance(comp, ShapeRenderer):
                    if not comp.visible:
                        continue
                    kind = "shape"
                elif isinstance(comp, MeshRenderer):
                    if not comp.visible:
                        continue
                    kind = "mesh"
                elif isinstance(comp, TextRenderer):
                    if not comp.visible:
                        continue
                    kind = "text"
                elif isinstance(comp, ParticleEmitter):
                    if not comp.particles:
                        continue
                    kind = "particles"
                else:
                    continue
                layer = int(getattr(comp, "sorting_layer", 0))
                order = int(getattr(comp, "order", 0))
                items.append(((layer, -(depth or 0.0), order, sequence), kind, comp))
                sequence += 1
        items.sort(key=lambda item: item[0])
        return [(kind, comp) for _key, kind, comp in items]

    def _draw_grid(self, painter: QPainter, camera: Camera3D) -> None:
        """The ground grid on the horizontal (X/Z) plane, plus a height axis."""
        extent = 20
        step = 1.0 if self.distance < 40 else 5.0
        minor_color = QColor(COLORS["grid_minor"])
        minor_color.setAlphaF(0.22)
        minor = QPen(minor_color, 1.0)
        major_color = QColor(COLORS["grid_major"])
        major_color.setAlphaF(0.45)
        major = QPen(major_color, 1.0)

        def line(a: Vec3, b: Vec3, pen: QPen) -> None:
            start = camera.project(a)
            end = camera.project(b)
            if start is None or end is None:
                return
            painter.setPen(pen)
            painter.drawLine(QPointF(start[0], start[1]), QPointF(end[0], end[1]))

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        value = -extent
        index = 0
        while value <= extent + 1e-6:
            pen = major if index % 5 == 0 else minor
            # Lines running along Z and along X, laid flat on the ground.
            line(Vec3(value, 0.0, -extent), Vec3(value, 0.0, extent), pen)
            line(Vec3(-extent, 0.0, value), Vec3(extent, 0.0, value), pen)
            value += step
            index += 1
        x_color = QColor(COLORS["axis_x"])
        x_color.setAlphaF(0.75)
        axis_x = QPen(x_color, 1.6)
        y_color = QColor(COLORS["axis_y"])
        y_color.setAlphaF(0.75)
        axis_y = QPen(y_color, 1.6)
        z_color = QColor("#5aa9e6")
        z_color.setAlphaF(0.8)
        axis_z = QPen(z_color, 1.6, Qt.DashLine)
        line(Vec3(-extent, 0, 0), Vec3(extent, 0, 0), axis_x)
        line(Vec3(0, 0, -extent), Vec3(0, 0, extent), axis_z)
        # Height runs up the screen, which is -Y in engine space.
        line(Vec3(0, 0, 0), Vec3(0, -8, 0), axis_y)
        painter.restore()

    def _draw_selection(self, painter: QPainter, camera: Camera3D) -> None:
        objects = self.document.selected_objects()
        if not objects:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        for obj in objects:
            position = obj.transform.world_position
            z = obj.transform.world_z
            depth = camera.depth_of(Vec3(position.x, position.y, z))
            if depth is None:
                continue
            ppu = camera.pixels_per_unit(depth)
            center = Vec3(position.x, position.y, z)
            half = 0.45
            corners = [Vec3(center.x - half, center.y - half, z),
                       Vec3(center.x + half, center.y - half, z),
                       Vec3(center.x + half, center.y + half, z),
                       Vec3(center.x - half, center.y + half, z)]
            projected = [camera.project(corner) for corner in corners]
            if all(point is not None for point in projected):
                pen = QPen(QColor(COLORS["selection"]), 1.5)
                pen.setStyle(Qt.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawPolygon(QPolygonF(
                    [QPointF(p[0], p[1]) for p in projected]))
            # Drop line to the ground plane shows how high the object sits.
            ground = camera.project(Vec3(position.x, 0.0, z))
            if ground is not None:
                dot_color = QColor(COLORS["selection"])
                dot_color.setAlphaF(0.6)
                painter.setPen(QPen(dot_color, 1.0, Qt.DotLine))
                painter.drawLine(QPointF(projected[0][0], projected[0][1]),
                                 QPointF(ground[0], ground[1]))
                painter.setBrush(QColor(COLORS["selection"]))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(QPointF(ground[0], ground[1]), 2.5, 2.5)
            head = camera.project(Vec3(position.x, position.y - half, z))
            if head is not None and ppu > 1:
                painter.setFont(editor_font(8))
                text = f"{obj.name}  z={z:.2f}"
                metrics = painter.fontMetrics()
                width = metrics.horizontalAdvance(text) + 12
                box = QRectF(head[0] - width / 2, head[1] - 22, width, 16)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(11, 16, 22, 215))
                painter.drawRoundedRect(box, 3, 3)
                painter.setPen(QColor(COLORS["selection"]))
                painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()

    def _draw_axis_triad(self, painter: QPainter, camera: Camera3D) -> None:
        origin = QPointF(self.width() - 58.0, 52.0)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(QColor(11, 16, 22, 190))
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.drawEllipse(origin, 34, 34)
        for axis, label, color in ((Vec3(1, 0, 0), "X", COLORS["axis_x"]),
                                   (Vec3(0, 1, 0), "Y", COLORS["axis_y"]),
                                   (Vec3(0, 0, 1), "Z", "#5aa9e6")):
            dx = axis.dot(camera.right) * 22.0
            dy = -axis.dot(camera.up) * 22.0
            tip = QPointF(origin.x() + dx, origin.y() + dy)
            painter.setPen(QPen(QColor(color), 1.8))
            painter.drawLine(origin, tip)
            painter.setFont(editor_font(8))
            painter.drawText(QPointF(origin.x() + dx * 1.32 - 3, origin.y() + dy * 1.32 + 3),
                             label)
        painter.restore()

    def _draw_hud(self, painter: QPainter) -> None:
        painter.save()
        painter.setFont(editor_font(8))
        painter.setPen(QColor(COLORS["text_dim"]))
        painter.drawText(QPointF(14, 22), "3D VIEW")
        painter.setPen(QColor(COLORS["text_faint"]))
        painter.drawText(
            QPointF(14, 38),
            "drag to orbit  \u2022  shift+drag or middle-drag to pan  \u2022  "
            "wheel to zoom  \u2022  F to frame all",
        )
        scene = self.document.scene
        if scene is not None and not scene.is_3d:
            painter.setFont(editor_font(9))
            painter.setPen(QColor(COLORS["yellow"]))
            painter.drawText(
                QPointF(14, self.height() - 16),
                "This scene is in 2D mode \u2014 game and play mode stay flat. "
                "Use View \u203a 3D Scene to switch it on.",
            )
        painter.setPen(QColor(COLORS["text_faint"]))
        painter.setFont(editor_font(8))
        painter.drawText(
            QPointF(self.width() - 180, self.height() - 16),
            f"yaw {self.yaw:.0f}\u00b0   pitch {self.pitch:.0f}\u00b0   "
            f"dist {self.distance:.1f}",
        )
        painter.restore()

    # -- input ----------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.MouseFocusReason)
        self._press = event.position()
        self._press_target = self.target.copy()
        self._moved = False
        if event.button() == Qt.MiddleButton:
            self._drag = "pan"
            self.setCursor(Qt.ClosedHandCursor)
        elif event.button() == Qt.LeftButton:
            self._drag = "pan" if event.modifiers() & Qt.ShiftModifier else "orbit"
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            return
        delta = event.position() - self._press
        if abs(delta.x()) > 2 or abs(delta.y()) > 2:
            self._moved = True
        if self._drag == "orbit":
            self.yaw = (self.yaw + delta.x() * 0.35 + 180.0) % 360.0 - 180.0
            self.pitch = clamp(self.pitch + delta.y() * 0.28, -85.0, 85.0)
        else:
            camera = self.camera()
            units_per_pixel = 1.0 / max(1e-3, camera.pixels_per_unit(camera.distance))
            self.target = (self._press_target
                           - camera.right * (delta.x() * units_per_pixel)
                           + camera.up * (delta.y() * units_per_pixel))
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        mode, self._drag = self._drag, None
        self.unsetCursor()
        if mode is None:
            return
        if mode == "orbit" and not self._moved and event.button() == Qt.LeftButton:
            self._pick(event.position())
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        self.frame_all()

    def wheelEvent(self, event) -> None:
        steps = event.angleDelta().y() / 120.0
        if abs(steps) < 0.01:
            return
        self.distance = clamp(self.distance * (0.88 ** steps), 0.5, 500.0)
        self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F:
            self.frame_all()
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.document.delete_selected()
            return
        if event.key() == Qt.Key_Escape:
            self.document.clear_selection()
            return
        super().keyPressEvent(event)

    def _object_screen_box(self, obj, camera: Camera3D):
        """Screen-space bounds of an object, so picking matches what is drawn."""
        xs = []
        ys = []
        depths = []
        for comp in obj.components:
            if isinstance(comp, MeshRenderer) and comp.visible:
                for _normal, corners in self.renderer.mesh_faces(comp):
                    for corner in corners:
                        projected = camera.project(corner)
                        if projected is None:
                            continue
                        xs.append(projected[0])
                        ys.append(projected[1])
                        depths.append(projected[2])
                continue
            world = comp.transform.world_position
            projected = camera.project(
                Vec3(world.x, world.y, comp.transform.world_z))
            if projected is None:
                continue
            ppu = camera.pixels_per_unit(projected[2])
            width = height = 12.0
            scale = comp.transform.world_scale
            if isinstance(comp, SpriteRenderer) and comp.sprite and self.document.assets:
                size = comp.world_size(self.document.assets)
                width = abs(size.x * scale.x) * ppu
                height = abs(size.y * scale.y) * ppu
            elif isinstance(comp, TextRenderer):
                height = comp.size * abs(scale.y) * ppu / 100.0 * 1.4
                width = (comp.width * ppu / 100.0) if comp.width > 0 else height * 4.0
            xs.extend((projected[0] - width * 0.5, projected[0] + width * 0.5))
            ys.extend((projected[1] - height * 0.5, projected[1] + height * 0.5))
            depths.append(projected[2])
        if not xs or not depths:
            return None
        return (min(xs), min(ys), max(xs), max(ys), min(depths))

    def _pick(self, point: QPointF) -> None:
        scene = self.document.scene
        if scene is None:
            return
        camera = self.camera()
        best = None
        best_depth = None
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            box = self._object_screen_box(obj, camera)
            if box is None:
                continue
            left, top, right, bottom, depth = box
            inside = left <= point.x() <= right and top <= point.y() <= bottom
            if not inside:
                continue
            if best_depth is None or depth < best_depth:
                best_depth = depth
                best = obj
        if best is not None:
            self.document.select([best.id])
            return
        # Nothing under the cursor: fall back to the nearest projected centre.
        best_distance = 24.0
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            position = obj.transform.world_position
            projected = camera.project(Vec3(position.x, position.y, obj.transform.world_z))
            if projected is None:
                continue
            distance = math.hypot(projected[0] - point.x(), projected[1] - point.y())
            if distance <= best_distance:
                best_distance = distance
                best = obj
        if best is not None:
            self.document.select([best.id])
        else:
            self.document.clear_selection()
