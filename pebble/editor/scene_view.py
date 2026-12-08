"""Interactive scene viewport with grid, picking, gizmos and play mode."""

from __future__ import annotations

import math
import os
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF,
)
from PySide6.QtWidgets import (
    QInputDialog, QMenu, QStackedLayout, QWidget,
)

from ..components import (
    Camera, ParticleEmitter, ShapeRenderer, SpriteRenderer, TextRenderer, Tilemap,
)
from ..math2d import Color, Rect, Vec2, mat_apply, mat_inverse
from ..physics import Collider
from ..render2d import CameraView, Renderer
from ..runtimeview import GameSurface
from ..ui import UIElement
from .theme import COLORS, editor_font

__all__ = ["SceneView", "EditCanvas"]

# Gizmo metrics in screen pixels.
GIZMO_LENGTH = 68.0
GIZMO_PICK = 9.0


def _qcolor(value, alpha: float = 1.0) -> QColor:
    color = QColor(value)
    color.setAlphaF(max(0.0, min(1.0, alpha)))
    return color


def _transform_polygon(matrix, points: List[Vec2]) -> QPolygonF:
    return QPolygonF([QPointF(mat_apply(matrix, p).x, mat_apply(matrix, p).y) for p in points])


class EditCanvas(QWidget):
    cursor_world_changed = Signal(object)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.renderer = Renderer(document.assets)
        self.camera = CameraView(Vec2(0, 0), 0.0, 12.0, 1.0, Color.from_hex("#151a22"))
        self.tool = "select"
        self.show_grid = True
        self.snap = True
        self.snap_size = 0.25
        self.show_helpers = True
        self._panning = False
        self._pan_start = QPointF()
        self._pan_camera_start = Vec2()
        self._space_down = False
        self._drag = None
        self._hover_handle = None
        self.collider_edit_mode = False
        self._last_mouse = QPointF()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.document.selection_changed.connect(self.update)
        self.document.scene_changed.connect(lambda *_: self.update())

    # -- helpers --------------------------------------------------------------
    def _ppu(self) -> float:
        return max(0.001, self.height() / max(0.001, self.camera.ortho_height))

    def world_to_screen(self, point: Vec2) -> QPointF:
        screen = self.camera.world_to_screen(point, (self.width(), self.height()))
        return QPointF(screen.x, screen.y)

    def screen_to_world(self, point: QPointF) -> Vec2:
        return self.camera.screen_to_world(Vec2(point.x(), point.y()),
                                           (self.width(), self.height()))

    def frame_all(self) -> None:
        objects = [o for o in self.document.scene.iter_objects() if o.active]
        if not objects:
            self.camera.position = Vec2(0, 0)
            self.camera.ortho_height = 12.0
            self.update()
            return
        points = []
        for obj in objects:
            points.extend(self._object_bounds(obj) or [obj.transform.world_position])
        rect = Rect.from_points(points).expanded(1.0)
        if rect.w > 0 and rect.h > 0:
            aspect = self.width() / max(1, self.height())
            self.camera.position = rect.center
            self.camera.ortho_height = max(rect.h, rect.w / max(0.1, aspect)) * 1.1
            self.update()

    def frame_game_camera(self) -> None:
        scene = self.document.scene
        if scene is None:
            return
        for obj in scene.iter_objects():
            camera = obj.get_component(Camera)
            if camera is not None and camera.primary:
                self.camera.position = camera.transform.world_position.copy()
                self.camera.ortho_height = max(1.0, camera.effective_height())
                self.update()
                return
        self.frame_all()

    def focus_selected(self) -> None:
        objects = self.document.selected_objects()
        if not objects:
            return
        points = []
        for obj in objects:
            points.extend(self._object_bounds(obj) or [obj.transform.world_position])
        if not points:
            return
        rect = Rect.from_points(points).expanded(0.8)
        self.camera.position = rect.center
        self.camera.ortho_height = max(2.0, rect.h * 1.4)
        self.update()

    # -- painting -------------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#11151c"))
        scene = self.document.scene
        self._draw_grid(painter)
        painter.save()
        painter.setClipRect(self.rect())
        if scene is not None:
            self.renderer.begin(painter, (self.width(), self.height()), self.camera, clear=False)
            for kind, comp in self._collect_items(scene):
                try:
                    if kind == "sprite":
                        self.renderer.draw_sprite_component(comp, self.document.assets)
                    elif kind == "tilemap":
                        self.renderer.draw_tilemap(comp, self.document.assets)
                    elif kind == "shape":
                        self.renderer.draw_shape_component(comp)
                    elif kind == "text":
                        self._draw_text(painter, comp)
                    elif kind == "particles":
                        self._draw_particle_preview(painter, comp)
                    elif kind == "camera":
                        pass
                except Exception:
                    pass
            self.renderer.end()
        painter.restore()
        self._draw_camera_gizmos(painter)
        self._draw_selection(painter)
        self._draw_colliders(painter)
        if self.show_helpers and self.document.selected_objects():
            self._draw_tool_gizmo(painter)
            target = self._collider_target() if self.collider_edit_mode else None
            if target is not None:
                self._draw_collider_handles(painter, target)
        painter.end()

    def _draw_grid(self, painter: QPainter) -> None:
        if not self.show_grid:
            return
        ppu = self._ppu()
        scene = self.document.scene
        background = scene.background if scene is not None else Color.from_hex("#151a22")
        painter.fillRect(self.rect(), QColor(
            int(background.r * 255 * 0.55 + 18),
            int(background.g * 255 * 0.55 + 20),
            int(background.b * 255 * 0.55 + 26),
        ))
        step = 1.0
        while step * ppu < 26:
            step *= 2
        visible = self.camera.visible_rect((self.width(), self.height()))
        start_x = math.floor(visible.left / step) * step
        start_y = math.floor(visible.top / step) * step
        painter.save()
        painter.setTransform(self.camera.transform((self.width(), self.height())))
        minor = QPen(_qcolor(COLORS["grid_minor"], 0.9))
        minor.setCosmetic(True)
        major = QPen(_qcolor(COLORS["grid_major"], 1.0))
        major.setCosmetic(True)
        x = start_x
        index = 0
        while x <= visible.right:
            painter.setPen(major if abs(x / step) % 5 < 0.001 else minor)
            painter.drawLine(QPointF(x, visible.top), QPointF(x, visible.bottom))
            x += step
            index += 1
        y = start_y
        while y <= visible.bottom:
            painter.setPen(major if abs(y / step) % 5 < 0.001 else minor)
            painter.drawLine(QPointF(visible.left, y), QPointF(visible.right, y))
            y += step
        # Axes
        axis = QPen(_qcolor(COLORS["axis_x"], 0.55))
        axis.setCosmetic(True)
        painter.setPen(axis)
        painter.drawLine(QPointF(visible.left, 0), QPointF(visible.right, 0))
        axis_y = QPen(_qcolor(COLORS["axis_y"], 0.55))
        axis_y.setCosmetic(True)
        painter.setPen(axis_y)
        painter.drawLine(QPointF(0, visible.top), QPointF(0, visible.bottom))
        painter.restore()

    def _collect_items(self, scene) -> List[tuple]:
        items = []
        seq = 0
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            for comp in obj.components:
                if not comp.enabled:
                    continue
                if isinstance(comp, SpriteRenderer):
                    if not comp.visible:
                        continue
                    items.append(((comp.sorting_layer, comp.order, obj.transform.world_position.y, seq),
                                  "sprite", comp))
                    seq += 1
                elif isinstance(comp, Tilemap):
                    items.append(((comp.sorting_layer, comp.order, obj.transform.world_position.y, seq),
                                  "tilemap", comp))
                    seq += 1
                elif isinstance(comp, ShapeRenderer):
                    items.append(((comp.sorting_layer, comp.order, obj.transform.world_position.y, seq),
                                  "shape", comp))
                    seq += 1
                elif isinstance(comp, TextRenderer):
                    items.append(((comp.sorting_layer, comp.order, obj.transform.world_position.y, seq),
                                  "text", comp))
                    seq += 1
                elif isinstance(comp, ParticleEmitter):
                    items.append(((comp.sorting_layer, comp.order, obj.transform.world_position.y, seq),
                                  "particles", comp))
                    seq += 1
                elif isinstance(comp, Camera):
                    items.append(((1000, 0, 0, seq), "camera", comp))
                    seq += 1
        items.sort(key=lambda item: item[0])
        return [(kind, comp) for _key, kind, comp in items]

    def _draw_text(self, painter: QPainter, comp: TextRenderer) -> None:
        self.renderer.draw_text(
            comp.text, comp.transform.world_position,
            comp.size * abs(comp.transform.world_scale.y), comp.color, comp.font,
            comp.align, comp.width, comp.bold, comp.italic, comp.line_spacing,
            comp.transform.world_rotation,
        )

    def _draw_particle_preview(self, painter: QPainter, comp: ParticleEmitter) -> None:
        center = comp.transform.world_position
        color = comp.start_color.with_alpha(0.6)
        radius = max(0.06, comp.start_size / 200.0)
        self.renderer.draw_circle(center, radius, color, True)
        self.renderer.draw_circle(center, radius * 2.4, color.with_alpha(0.18), False, 1.0)

    def _draw_camera_gizmos(self, painter: QPainter) -> None:
        scene = self.document.scene
        if scene is None:
            return
        for obj in scene.iter_objects():
            camera = obj.get_component(Camera)
            if camera is None:
                continue
            screen = self.world_to_screen(camera.transform.world_position)
            self._draw_camera_icon(painter, screen)
            # view frustum
            height = camera.effective_height()
            aspect = self.width() / max(1, self.height())
            width = height * aspect
            corners = [
                Vec2(-width / 2, -height / 2), Vec2(width / 2, -height / 2),
                Vec2(width / 2, height / 2), Vec2(-width / 2, height / 2),
            ]
            points = [self.world_to_screen(camera.transform.world_position + c) for c in corners]
            pen = QPen(_qcolor(COLORS["green"], 0.35), 1.0, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(QPolygonF(points))

    def _draw_camera_icon(self, painter: QPainter, screen: QPointF) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(_qcolor(COLORS["green"], 0.9), 1.5))
        painter.setBrush(_qcolor("#101820", 0.8))
        rect = QRectF(screen.x() - 9, screen.y() - 7, 15, 14)
        painter.drawRoundedRect(rect, 3, 3)
        painter.setBrush(_qcolor(COLORS["green"], 0.8))
        painter.drawEllipse(QRectF(screen.x() - 4.5, screen.y() - 4, 7, 7))
        painter.drawPolygon(QPolygonF([
            QPointF(screen.x() + 6, screen.y() - 2),
            QPointF(screen.x() + 12, screen.y() - 6),
            QPointF(screen.x() + 12, screen.y() + 6),
            QPointF(screen.x() + 6, screen.y() + 2),
        ]))
        painter.restore()

    # -- bounds / picking -----------------------------------------------------
    def _object_bounds(self, obj) -> Optional[List[Vec2]]:
        matrix = obj.transform.world_matrix()
        best = None
        for comp in obj.components:
            points: List[Vec2] = []
            if isinstance(comp, SpriteRenderer) and comp.sprite:
                size = comp.world_size(self.document.assets)
                scale = obj.transform.world_scale
                size = Vec2(size.x * abs(scale.x), size.y * abs(scale.y))
                pivot = comp.pivot
                local = [
                    Vec2(-size.x * pivot.x, -size.y * pivot.y),
                    Vec2(size.x * (1 - pivot.x), -size.y * pivot.y),
                    Vec2(size.x * (1 - pivot.x), size.y * (1 - pivot.y)),
                    Vec2(-size.x * pivot.x, size.y * (1 - pivot.y)),
                ]
                points = [mat_apply(matrix, p) for p in local]
            elif isinstance(comp, Tilemap):
                size = comp.world_size()
                points = [mat_apply(matrix, Vec2(x, y)) for x, y in
                          ((0, 0), (size.x, 0), (size.x, size.y), (0, size.y))]
            elif isinstance(comp, ShapeRenderer):
                if comp.shape == "rectangle":
                    size = comp.size
                    points = [mat_apply(matrix, Vec2(x, y)) for x, y in
                              ((-size.x / 2, -size.y / 2), (size.x / 2, -size.y / 2),
                               (size.x / 2, size.y / 2), (-size.x / 2, size.y / 2))]
                elif comp.shape == "circle":
                    center = obj.transform.world_position
                    radius = comp.radius * max(abs(obj.transform.world_scale.x),
                                               abs(obj.transform.world_scale.y))
                    points = [center + Vec2.from_angle(a, radius) for a in range(0, 360, 90)]
            elif isinstance(comp, TextRenderer):
                width = max(0.4, comp.width / 100.0 if comp.width else len(comp.text) * comp.size / 180.0)
                height = max(0.2, comp.size / 100.0)
                points = [mat_apply(matrix, Vec2(x, y)) for x, y in
                          ((-width / 2, -height / 2), (width / 2, -height / 2),
                           (width / 2, height / 2), (-width / 2, height / 2))]
            if not points:
                if isinstance(comp, Collider):
                    if comp.shape == "circle":
                        center = comp.world_center()
                        radius = comp.world_radius()
                        points = [center + Vec2.from_angle(a, radius) for a in range(0, 360, 90)]
                    else:
                        points = comp.world_points()
            if points:
                rect = Rect.from_points(points)
                best = rect if best is None else best.union(rect)
        if best is None:
            position = obj.transform.world_position
            return [position + Vec2(-0.35, -0.35), position + Vec2(0.35, -0.35),
                    position + Vec2(0.35, 0.35), position + Vec2(-0.35, 0.35)]
        return best.corners()

    def _draw_selection(self, painter: QPainter) -> None:
        objects = self.document.selected_objects()
        if not objects:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        for obj in objects:
            points = self._object_bounds(obj)
            if not points:
                continue
            screen_points = [self.world_to_screen(p) for p in points]
            pen = QPen(QColor(COLORS["selection"]), 1.4, Qt.DashLine)
            pen.setDashPattern([4, 3])
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(QPolygonF(screen_points))
            label_pos = screen_points[0]
            text = obj.name
            painter.setFont(editor_font(8))
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(text) + 12
            painter.setPen(Qt.NoPen)
            painter.setBrush(_qcolor("#0b1016", 0.85))
            painter.drawRoundedRect(QRectF(label_pos.x(), label_pos.y() - 19, width, 17), 3, 3)
            painter.setPen(QColor(COLORS["selection"]))
            painter.drawText(QRectF(label_pos.x() + 6, label_pos.y() - 19, width, 17),
                             Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()

    def _gizmo_mode(self) -> str:
        """The Select tool shows the move handles and lets you drag them."""
        return "move" if self.tool == "select" else self.tool

    @staticmethod
    def _axis_point(origin: QPointF, dx: float, dy: float,
                    along: float, across: float) -> QPointF:
        """A point `along` the axis, offset `across` its perpendicular."""
        return QPointF(origin.x() + dx * along - dy * across,
                       origin.y() + dy * along + dx * across)

    def _draw_tool_gizmo(self, painter: QPainter) -> None:
        obj = self.document.primary_object()
        if obj is None:
            return
        origin = self.world_to_screen(obj.transform.world_position)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        mode = self._gizmo_mode()
        if mode == "rotate":
            self._draw_rotate_gizmo(painter, origin)
        elif mode == "scale":
            self._draw_scale_gizmo(painter, origin)
        else:
            self._draw_move_gizmo(painter, origin)
        painter.restore()

    def _draw_move_gizmo(self, painter: QPainter, origin: QPointF) -> None:
        """Extruded axis handles: shadow, shaded shaft and a faceted arrow head."""
        for name, dx, dy, key in (("x", 1.0, 0.0, "axis_x"),
                                  ("y", 0.0, 1.0, "axis_y")):
            hovered = self._hover_handle == name
            color = QColor(COLORS[key])
            if hovered:
                color = color.lighter(145)
            tip = self._axis_point(origin, dx, dy, GIZMO_LENGTH + 3.0, 0.0)

            painter.setPen(QPen(QColor(0, 0, 0, 110), 10.0 if hovered else 9.0,
                                Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(self._axis_point(origin, dx, dy, 3.0, 3.0),
                             self._axis_point(origin, dx, dy, GIZMO_LENGTH - 4.0, 3.0))

            painter.setPen(QPen(color.darker(140), 7.0 if hovered else 6.0,
                                Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(self._axis_point(origin, dx, dy, 2.0, 0.0), tip)
            painter.setPen(QPen(color, 4.6 if hovered else 4.0, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(self._axis_point(origin, dx, dy, 2.0, 0.0), tip)

            highlight = color.lighter(175)
            highlight.setAlpha(210)
            painter.setPen(QPen(highlight, 1.3, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(self._axis_point(origin, dx, dy, 5.0, -1.7),
                             self._axis_point(origin, dx, dy, GIZMO_LENGTH - 12.0, -1.7))

            head = QPolygonF([
                self._axis_point(origin, dx, dy, GIZMO_LENGTH + 4.0, 0.0),
                self._axis_point(origin, dx, dy, GIZMO_LENGTH - 13.0, -8.5),
                self._axis_point(origin, dx, dy, GIZMO_LENGTH - 9.0, 0.0),
                self._axis_point(origin, dx, dy, GIZMO_LENGTH - 13.0, 8.5),
            ])
            painter.setPen(QPen(color.darker(150), 1.0))
            painter.setBrush(color)
            painter.drawPolygon(head)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color.lighter(155))
            painter.drawPolygon(QPolygonF([
                self._axis_point(origin, dx, dy, GIZMO_LENGTH + 2.0, -0.8),
                self._axis_point(origin, dx, dy, GIZMO_LENGTH - 12.0, -7.0),
                self._axis_point(origin, dx, dy, GIZMO_LENGTH - 9.0, -1.0),
            ]))

        if self.tool != "select":
            self._draw_center_handle(painter, origin)

    def _draw_center_handle(self, painter: QPainter, origin: QPointF) -> None:
        hovered = self._hover_handle == "xy"
        size = 7.0 if hovered else 6.0
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 100))
        painter.drawRect(QRectF(origin.x() - size + 1.0, origin.y() - size + 2.0,
                                size * 2, size * 2))
        painter.setPen(QPen(QColor(COLORS["text"]), 1.4))
        painter.setBrush(_qcolor("#0b1016", 0.95))
        painter.drawRect(QRectF(origin.x() - size, origin.y() - size, size * 2, size * 2))
        pen = QPen(QColor(COLORS["text"]), 1.5)
        painter.setPen(pen)
        painter.drawLine(QPointF(origin.x() - 3.2, origin.y()), QPointF(origin.x() + 3.2, origin.y()))
        painter.drawLine(QPointF(origin.x(), origin.y() - 3.2), QPointF(origin.x(), origin.y() + 3.2))

    def _draw_rotate_gizmo(self, painter: QPainter, origin: QPointF) -> None:
        # Near-white reads clearly on light and dark scenes; accent is the knob.
        color = QColor("#ffffff") if self._hover_handle != "rotate" else QColor(COLORS["accent_hover"])
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 150), 9.0))
        painter.drawEllipse(QPointF(origin.x() + 1.5, origin.y() + 2.5), 46, 46)
        painter.setPen(QPen(QColor(0, 0, 0, 90), 5.0))
        painter.drawEllipse(origin, 46, 46)
        painter.setPen(QPen(color, 2.6))
        painter.drawEllipse(origin, 46, 46)
        painter.setPen(QPen(QColor(0, 0, 0, 150), 2.0))
        for angle in (0, 90, 180, 270):
            direction = Vec2.from_angle(angle)
            painter.drawLine(QPointF(origin.x() + direction.x * 38, origin.y() + direction.y * 38),
                             QPointF(origin.x() + direction.x * 51, origin.y() + direction.y * 51))
        knob = QPointF(origin.x() + 46, origin.y())
        painter.setPen(QPen(QColor(COLORS["accent"]), 1.4))
        painter.setBrush(QColor(COLORS["accent"]))
        painter.drawEllipse(knob, 6.5, 6.5)

    def _draw_scale_gizmo(self, painter: QPainter, origin: QPointF) -> None:
        color = QColor(COLORS["purple"])
        painter.setPen(QPen(_qcolor(COLORS["purple"], 0.45), 1.2, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(origin.x() - 36, origin.y() - 36, 72, 72))
        for name, dx, dy in (("se", 1, 1), ("sw", -1, 1), ("ne", 1, -1), ("nw", -1, -1)):
            shade = color.lighter(145) if self._hover_handle == name else color
            point = QPointF(origin.x() + dx * 36, origin.y() + dy * 36)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 100))
            painter.drawRect(QRectF(point.x() - 5.0, point.y() - 3.0, 11, 11))
            painter.setPen(QPen(shade.darker(150), 1.1))
            painter.setBrush(shade)
            painter.drawRect(QRectF(point.x() - 5.5, point.y() - 5.5, 11, 11))

    # -- colliders ------------------------------------------------------------
    def _collider_color(self, comp: Collider) -> QColor:
        return QColor(COLORS["yellow"] if comp.is_trigger else COLORS["green"])

    def _collider_target(self) -> Optional[Collider]:
        selected = self.document.selected_objects()
        if not selected:
            return None
        target = getattr(self.document, "collider_edit_target", None)
        if isinstance(target, Collider) and target.game_object in selected and target.enabled:
            return target
        for obj in selected:
            for comp in obj.components:
                if isinstance(comp, Collider) and comp.enabled:
                    return comp
        return None

    def set_collider_edit(self, enabled: bool, target=None) -> None:
        self.collider_edit_mode = bool(enabled)
        if target is not None and enabled:
            self.document.collider_edit_target = target
        if not enabled:
            self.document.collider_edit_target = None
            self.unsetCursor()
        else:
            self.setCursor(Qt.CrossCursor)
        self._hover_handle = None
        self.update()

    def _draw_colliders(self, painter: QPainter) -> None:
        for obj in self.document.selected_objects():
            for comp in obj.components:
                if isinstance(comp, Collider) and comp.enabled:
                    self._draw_collider(painter, comp)

    def _draw_collider(self, painter: QPainter, comp: Collider) -> None:
        color = self._collider_color(comp)
        fill = QColor(color)
        fill.setAlpha(58)
        active = self.collider_edit_mode and comp is self._collider_target()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(color, 2.2 if active else 1.8))
        painter.setBrush(fill)
        if comp.shape == "circle":
            center = self.world_to_screen(comp.world_center())
            radius = max(0.8, comp.world_radius() * self._ppu())
            painter.drawEllipse(center, radius, radius)
        else:
            painter.drawPolygon(QPolygonF(
                [self.world_to_screen(p) for p in comp.world_points()]))
        center = self.world_to_screen(comp.world_center())
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, 2.0, 2.0)
        painter.restore()

    def _collider_handles(self, comp: Collider) -> List[Tuple[str, QPointF]]:
        handles: List[Tuple[str, QPointF]] = [("center", self.world_to_screen(comp.world_center()))]
        if comp.shape == "circle":
            center = comp.world_center()
            handles.append(("radius",
                            self.world_to_screen(center + Vec2(comp.world_radius(), 0))))
        else:
            for index, point in enumerate(comp.world_points()):
                handles.append((f"c{index}", self.world_to_screen(point)))
        return handles

    def _hit_collider_handle(self, position: QPointF, comp: Collider) -> Optional[str]:
        for name, point in self._collider_handles(comp):
            if abs(position.x() - point.x()) <= 9 and abs(position.y() - point.y()) <= 9:
                return name
        return None

    def _draw_collider_handles(self, painter: QPainter, comp: Collider) -> None:
        color = self._collider_color(comp)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        for name, point in self._collider_handles(comp):
            hovered = self._hover_handle == f"shape:{name}"
            size = 8.0 if hovered else 6.5
            if name == "center":
                painter.setPen(QPen(color.darker(150), 1.2))
                painter.setBrush(_qcolor("#0b1016", 0.95))
                painter.drawEllipse(point, size, size)
                pen = QPen(color, 1.4)
                painter.setPen(pen)
                painter.drawLine(QPointF(point.x() - 3, point.y() - 3), QPointF(point.x() + 3, point.y() + 3))
                painter.drawLine(QPointF(point.x() - 3, point.y() + 3), QPointF(point.x() + 3, point.y() - 3))
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(0, 0, 0, 100))
                painter.drawRect(QRectF(point.x() - size / 2 + 1.0, point.y() - size / 2 + 2.0,
                                        size, size))
                painter.setPen(QPen(color.darker(160), 1.0))
                painter.setBrush(color)
                painter.drawRect(QRectF(point.x() - size / 2, point.y() - size / 2, size, size))
        painter.setFont(editor_font(8))
        painter.setPen(QColor(COLORS["green"]))
        painter.drawText(QPointF(16, self.height() - 16),
                         "Editing collider \u2014 drag the handles, press Esc when done")
        painter.restore()

    def object_at(self, world: Vec2):
        scene = self.document.scene
        candidates = [o for o in scene.iter_objects() if o.active_in_hierarchy]
        for obj in reversed(candidates):
            matrix = obj.transform.world_matrix()
            local = mat_apply(mat_inverse(matrix), world)
            for comp in obj.components:
                if not comp.enabled:
                    continue
                if isinstance(comp, SpriteRenderer) and comp.sprite and comp.visible:
                    size = comp.world_size(self.document.assets)
                    scale = obj.transform.world_scale
                    size = Vec2(size.x * abs(scale.x), size.y * abs(scale.y))
                    pivot = comp.pivot
                    rect = Rect(-size.x * pivot.x, -size.y * pivot.y, size.x, size.y)
                    if rect.contains(local):
                        return obj
                elif isinstance(comp, Tilemap) and comp.data:
                    size = comp.world_size()
                    if Rect(0, 0, size.x, size.y).contains(local):
                        return obj
                elif isinstance(comp, ShapeRenderer):
                    if comp.shape == "rectangle":
                        if Rect.from_center(Vec2(0, 0), comp.size).contains(local):
                            return obj
                    elif comp.shape == "circle":
                        if local.length() <= comp.radius:
                            return obj
                elif isinstance(comp, TextRenderer):
                    width = max(0.4, comp.width / 100.0 if comp.width else len(comp.text) * comp.size / 180.0)
                    height = max(0.2, comp.size / 100.0)
                    if Rect(-width / 2, -height / 2, width, height).contains(local):
                        return obj
                elif isinstance(comp, UIElement):
                    continue
                else:
                    if isinstance(comp, Collider) and comp.contains_point(world):
                        return obj
        # Emitters and cameras last so their helpers do not steal clicks from art.
        for obj in reversed(candidates):
            camera = obj.get_component(Camera)
            if camera is not None:
                screen = self.world_to_screen(obj.transform.world_position)
                if (screen - self.world_to_screen(world)).manhattanLength() < 28:
                    return obj
        for obj in reversed(candidates):
            emitter = obj.get_component(ParticleEmitter)
            if emitter is not None:
                matrix = obj.transform.world_matrix()
                if mat_apply(mat_inverse(matrix), world).length() <= 0.5:
                    return obj
        return None

    # -- input ----------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.MouseFocusReason)
        self._last_mouse = event.position()
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton and self._space_down):
            self._panning = True
            self._pan_start = event.position()
            self._pan_camera_start = self.camera.position.copy()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            return
        if event.button() != Qt.LeftButton:
            return
        world = self.screen_to_world(event.position())
        if self.collider_edit_mode:
            comp = self._collider_target()
            if comp is not None:
                handle = self._hit_collider_handle(event.position(), comp)
                if handle is not None:
                    self._begin_collider_drag(comp, handle, world)
                    return
        if self.document.selected_objects():
            handle = self._hit_gizmo(event.position())
            if handle is not None:
                self._begin_gizmo_drag(event.position(), world, handle)
                return
        obj = self.object_at(world)
        if obj is not None:
            additive = bool(event.modifiers() & Qt.ShiftModifier)
            self.document.select([obj.id], additive=additive)
            if self.tool == "move":
                self._begin_gizmo_drag(event.position(), world, "xy")
            return
        self.document.clear_selection()

    def mouseMoveEvent(self, event) -> None:
        position = event.position()
        if self._panning:
            delta = position - self._pan_start
            self.camera.position = Vec2(
                self._pan_camera_start.x - delta.x() / self._ppu(),
                self._pan_camera_start.y - delta.y() / self._ppu(),
            )
            self._last_mouse = position
            self.update()
            return
        if self._drag is not None:
            self._update_gizmo_drag(position)
            self._last_mouse = position
            return
        world = self.screen_to_world(position)
        self.cursor_world_changed.emit(world)
        self._last_mouse = position
        new_hover = None
        if self.collider_edit_mode:
            comp = self._collider_target()
            if comp is not None:
                handle = self._hit_collider_handle(position, comp)
                if handle is not None:
                    new_hover = f"shape:{handle}"
        if new_hover is None and self.document.selected_objects():
            new_hover = self._hit_gizmo(position)
        if new_hover != self._hover_handle:
            self._hover_handle = new_hover
            self._update_cursor()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._panning:
            self._panning = False
            self.unsetCursor()
            return
        if self._drag is not None:
            self._end_gizmo_drag()

    def wheelEvent(self, event) -> None:
        steps = event.angleDelta().y() / 120.0
        if abs(steps) < 0.01:
            return
        before = self.screen_to_world(event.position())
        factor = 0.88 ** steps
        self.camera.ortho_height = max(0.25, min(500.0, self.camera.ortho_height * factor))
        after = self.screen_to_world(event.position())
        self.camera.position = self.camera.position + (before - after)
        self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            self._space_down = True
            self.setCursor(Qt.OpenHandCursor)
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.document.delete_selected()
            return
        if event.key() == Qt.Key_Escape:
            if self.collider_edit_mode:
                self.set_collider_edit(False)
            else:
                self.document.clear_selection()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            self._space_down = False
            if not self._panning:
                self.unsetCursor()
            return
        super().keyReleaseEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat("application/x-pebble-asset"):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat("application/x-pebble-asset"):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        if not event.mimeData().hasFormat("application/x-pebble-asset"):
            return
        rel = bytes(event.mimeData().data("application/x-pebble-asset")).decode("utf-8")
        position = self.screen_to_world(QPointF(event.position()))
        kind = os.path.splitext(rel)[1].lower()
        if kind in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            self.document.create_sprite_object(rel, position)
        elif kind == ".pebbleprefab":
            self.document.instantiate_prefab(rel, position)
        event.acceptProposedAction()

    # -- gizmo ----------------------------------------------------------------
    def _gizmo_origin(self) -> QPointF:
        obj = self.document.primary_object()
        if obj is None:
            return QPointF()
        return self.world_to_screen(obj.transform.world_position)

    def _hit_gizmo(self, position: QPointF):
        if not self.document.selected_objects():
            return None
        origin = self._gizmo_origin()
        mode = self._gizmo_mode()
        delta = position - origin
        if mode == "rotate":
            distance = math.hypot(delta.x(), delta.y())
            return "rotate" if abs(distance - 46) < 13 else None
        if mode == "scale":
            for name, dx, dy in (("se", 1, 1), ("sw", -1, 1), ("ne", 1, -1), ("nw", -1, -1)):
                handle = QPointF(origin.x() + dx * 36, origin.y() + dy * 36)
                if abs(position.x() - handle.x()) < 10 and abs(position.y() - handle.y()) < 10:
                    return name
            return None
        # Move handles: the center square wins, then the two axis shafts.
        if self.tool != "select" and abs(delta.x()) < 11 and abs(delta.y()) < 11:
            return "xy"
        for name, dx, dy in (("x", 1.0, 0.0), ("y", 0.0, 1.0)):
            along = delta.x() * dx + delta.y() * dy
            across = abs(-delta.x() * dy + delta.y() * dx)
            if along < (12.0 if self.tool == "select" else -3.0):
                continue
            if along <= GIZMO_LENGTH + 8 and across <= GIZMO_PICK:
                return name
        return None

    def _update_cursor(self) -> None:
        if self._panning or self._space_down:
            return
        hover = self._hover_handle or ""
        if hover == "shape:c0" or hover == "shape:c2" or hover == "se" or hover == "nw":
            self.setCursor(Qt.SizeFDiagCursor)
        elif hover == "shape:c1" or hover == "shape:c3" or hover == "ne" or hover == "sw":
            self.setCursor(Qt.SizeBDiagCursor)
        elif hover in ("x", "shape:radius"):
            self.setCursor(Qt.SizeHorCursor)
        elif hover == "y":
            self.setCursor(Qt.SizeVerCursor)
        elif hover in ("xy", "shape:center"):
            self.setCursor(Qt.SizeAllCursor)
        elif hover == "rotate":
            self.setCursor(Qt.CrossCursor)
        else:
            self.unsetCursor()

    def _begin_gizmo_drag(self, position, world: Vec2, handle=None) -> None:
        objects = self.document.selected_objects()
        if not objects:
            return
        mode = self._gizmo_mode()
        handle = handle or self._hit_gizmo(position) or ("xy" if mode == "move" else "rotate")
        origin = self._gizmo_origin()
        origin_world = self.screen_to_world(origin)
        self._drag = {
            "mode": mode,
            "handle": handle,
            "start_world": world,
            "start_screen": position,
            "origin_screen": origin,
            "origin_world": origin_world,
            "start_positions": {o.id: o.transform.position.copy() for o in objects},
            "start_world_positions": {o.id: o.transform.world_position.copy() for o in objects},
            "start_rotations": {o.id: o.transform.rotation for o in objects},
            "start_scales": {o.id: o.transform.scale.copy() for o in objects},
            "start_angle": math.degrees(math.atan2(world.y - origin_world.y,
                                                   world.x - origin_world.x)),
            "began": False,
        }
        self.update()

    def _update_gizmo_drag(self, position: QPointF) -> None:
        drag = self._drag
        if drag is None:
            return
        if drag["mode"] == "collider":
            self._update_collider_drag(position)
            return
        world = self.screen_to_world(position)
        mode = drag["mode"]
        objects = [o for o in self.document.selected_objects() if o.id in drag["start_world_positions"]]
        if not drag.get("began"):
            # Only create an undo step once the object actually starts moving.
            self.document.begin_edit({"move": "Move", "rotate": "Rotate",
                                      "scale": "Scale"}.get(mode, "Transform"),
                                     coalesce=False)
            drag["began"] = True
        if mode == "move":
            delta = world - drag["start_world"]
            if drag["handle"] == "x":
                delta.y = 0
            elif drag["handle"] == "y":
                delta.x = 0
            step = self.snap_size if self.snap_size > 0 else 1.0
            for obj in objects:
                target = drag["start_world_positions"][obj.id] + delta
                if self.snap:
                    target = Vec2(round(target.x / step) * step, round(target.y / step) * step)
                obj.transform.world_position = target
        elif mode == "rotate":
            origin = drag["origin_world"]
            angle = math.degrees(math.atan2(world.y - origin.y, world.x - origin.x))
            delta_angle = angle - drag["start_angle"]
            if self.snap:
                delta_angle = round(delta_angle / 15.0) * 15.0
            for obj in objects:
                obj.transform.rotation = drag["start_rotations"][obj.id] + delta_angle
        elif mode == "scale":
            origin = drag["origin_world"]
            start_distance = max(0.001, drag["start_world"].distance_to(origin))
            factor = max(0.05, world.distance_to(origin) / start_distance)
            if self.snap:
                factor = round(factor / 0.1) * 0.1 or 0.1
            for obj in objects:
                start_scale = drag["start_scales"][obj.id]
                obj.transform.scale = Vec2(start_scale.x * factor, start_scale.y * factor)
        self.document.mark_dirty()
        self.document.scene_changed.emit("gizmo")
        self.update()

    def _begin_collider_drag(self, comp: Collider, handle: str, world: Vec2) -> None:
        obj = comp.game_object
        if obj is None:
            return
        self.document.begin_edit("Edit Collider", coalesce=False)
        self._drag = {
            "mode": "collider",
            "comp": comp,
            "handle": handle,
            "start_world": world,
            "start_offset": comp.offset.copy(),
            "start_size": comp.size.copy() if hasattr(comp, "size") else Vec2(1, 1),
            "start_radius": float(getattr(comp, "radius", 0.5)),
            "began": True,
        }
        self.update()

    def _collider_local(self, world: Vec2, transform) -> Vec2:
        """World point in unscaled object space (the space colliders live in)."""
        scale = transform.world_scale
        local = (world - transform.world_position).rotated(-transform.world_rotation)
        return Vec2(local.x / max(1e-5, abs(scale.x)),
                    local.y / max(1e-5, abs(scale.y)))

    def _update_collider_drag(self, position: QPointF) -> None:
        drag = self._drag
        comp = drag.get("comp")
        if comp is None or comp.game_object is None:
            return
        transform = comp.game_object.transform
        world = self.screen_to_world(position)
        handle = drag["handle"]
        step = 0.05

        if handle == "center":
            offset = (drag["start_offset"]
                      + self._collider_local(world, transform)
                      - self._collider_local(drag["start_world"], transform))
            if self.snap:
                offset = Vec2(round(offset.x / step) * step, round(offset.y / step) * step)
            comp.offset = offset
        elif handle == "radius":
            local = self._collider_local(world, transform) - comp.offset
            radius = max(0.01, local.length())
            if self.snap:
                radius = max(step, round(radius / step) * step)
            comp.radius = radius
        elif handle.startswith("c") and hasattr(comp, "size"):
            local = self._collider_local(world, transform)
            if self.snap:
                local = Vec2(round(local.x / step) * step, round(local.y / step) * step)
            signs = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
            sx, sy = signs[min(int(handle[1:]), 3)]
            start_offset = drag["start_offset"]
            start_size = drag["start_size"]
            # Keep the opposite corner pinned while the dragged one follows the mouse.
            opposite = Vec2(start_offset.x - sx * start_size.x * 0.5,
                            start_offset.y - sy * start_size.y * 0.5)
            comp.size = Vec2(max(0.01, abs(local.x - opposite.x)),
                             max(0.01, abs(local.y - opposite.y)))
            comp.offset = Vec2((local.x + opposite.x) * 0.5, (local.y + opposite.y) * 0.5)
        else:
            return
        self.document.mark_dirty()
        self.document.scene_changed.emit("collider")
        self.update()

    def _end_gizmo_drag(self) -> None:
        drag, self._drag = self._drag, None
        self._hover_handle = None
        if drag is None:
            return
        if drag.get("mode") == "collider":
            self.document.touch("collider", inspector=True)
        elif drag.get("began"):
            self.document.touch("transform", hierarchy=False, inspector=True)
        self.update()

    # -- context menu ---------------------------------------------------------
    def _show_context_menu(self, global_pos) -> None:
        menu = QMenu(self)
        create = menu.addMenu("Create")
        create.addAction("Empty Object", lambda: self.document.create_object("GameObject"))
        create.addAction("Sprite", lambda: self._create_placeholder("Sprite", "sprite"))
        create.addAction("Text", lambda: self._create_placeholder("Text", "text"))
        create.addAction("Camera", lambda: self._create_placeholder("Camera", "camera"))
        create.addAction("Particle Emitter", lambda: self._create_placeholder("Particles", "particles"))
        obj = self.object_at(self.screen_to_world(self._last_mouse))
        if obj is not None:
            self.document.select([obj.id])
            menu.addSeparator()
            collider = obj.get_component(Collider)
            if collider is not None:
                menu.addAction("Edit Collider",
                               lambda: self.set_collider_edit(True, collider))
            menu.addAction("Duplicate", self.document.duplicate_selected)
            menu.addAction("Focus", self.focus_selected)
            prefab = menu.addMenu("Save as Prefab")
            prefab.addAction("Save...", self._save_prefab_dialog)
            menu.addSeparator()
            menu.addAction("Delete", self.document.delete_selected)
        menu.exec(global_pos)

    def _create_placeholder(self, name: str, kind: str) -> None:
        obj = self.document.create_object(name)
        if obj is None:
            return
        position = self.screen_to_world(self._last_mouse)
        obj.transform.world_position = position
        if kind == "sprite":
            from ..components import SpriteRenderer

            renderer = obj.add_component(SpriteRenderer)
            renderer.color = Color.from_hex("#8fd3ff")
        elif kind == "text":
            from ..components import TextRenderer

            renderer = obj.add_component(TextRenderer)
            renderer.text = "New Text"
        elif kind == "camera":
            obj.add_component(Camera)
        elif kind == "particles":
            obj.add_component(ParticleEmitter)
        self.document.touch("create", hierarchy=True, inspector=True)

    def _save_prefab_dialog(self) -> None:
        obj = self.document.primary_object()
        if obj is None:
            return
        rel, ok = QInputDialog.getText(self, "Save Prefab", "Prefab name:",
                                       text=obj.name.replace(" ", "_"))
        if ok and rel.strip():
            rel_path = f"assets/{rel.strip()}.pebbleprefab"
            self.document.save_prefab(obj, rel_path)


class SceneView(QWidget):
    """Hosts the edit canvas and swaps to a live game surface when playing."""

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.canvas = EditCanvas(document, self)
        self.game_surface = GameSurface(None, self, fill_color="#0b0e14")
        self.stack = QStackedLayout(self)
        self.stack.addWidget(self.canvas)
        self.stack.addWidget(self.game_surface)
        self.document.play_state_changed.connect(self._on_play_state)
        self.document.scene_replaced.connect(self.canvas.update)
        self._on_play_state(self.document.play_state)

    def _on_play_state(self, state: str) -> None:
        if state == "stopped":
            self.stack.setCurrentWidget(self.canvas)
            self.game_surface.set_runtime(None)
            self.canvas.update()
        else:
            self.game_surface.set_runtime(self.document.runtime)
            self.stack.setCurrentWidget(self.game_surface)
            self.game_surface.setFocus(Qt.OtherFocusReason)
            self.game_surface.update()

    def refresh_runtime(self) -> None:
        if self.document.runtime is not None:
            self.game_surface.set_runtime(self.document.runtime)
            self.game_surface.update()
