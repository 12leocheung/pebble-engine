"""World-space 2D rendering on a QPainter.

The renderer is deliberately backend-light: QPainter's raster engine gives
predictable output on every Windows machine and makes offscreen screenshots
trivial for tests.  All primitives are resolution independent; sprites use
smooth or nearest-neighbour sampling depending on the component.

Coordinate conventions: +X right, +Y down, rotations clockwise in degrees.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
    QTransform,
)

from .constants import PIXELS_PER_UNIT
from .math2d import Color, Rect, Vec2, mat_apply, mat_inverse, mat_mult
from .textutil import layout_text

__all__ = ["CameraView", "Renderer", "world_to_qtransform"]


def _qcolor(color: Color, alpha: float = 1.0) -> QColor:
    qcolor = QColor.fromRgbF(
        max(0.0, min(1.0, color.r)),
        max(0.0, min(1.0, color.g)),
        max(0.0, min(1.0, color.b)),
        max(0.0, min(1.0, color.a * alpha)),
    )
    return qcolor


def world_to_qtransform(matrix: Sequence[float], camera: Optional[QTransform] = None) -> QTransform:
    a, b, c, d, tx, ty = matrix
    local = QTransform(a, c, b, d, tx, ty)
    return local if camera is None else local * camera


class CameraView:
    """Resolved camera parameters used by the renderer."""

    def __init__(
        self,
        position: Vec2 = None,
        rotation: float = 0.0,
        ortho_height: float = 10.0,
        zoom: float = 1.0,
        background: Color = None,
    ):
        self.position = position.copy() if position is not None else Vec2(0, 0)
        self.rotation = float(rotation)
        self.ortho_height = max(0.01, float(ortho_height))
        self.zoom = max(0.01, float(zoom))
        self.background = background.copy() if background is not None else Color.from_hex("#151a22")

    @classmethod
    def from_component(cls, camera, use_target: bool = True) -> "CameraView":
        position = camera.camera_position() if use_target else camera.transform.world_position
        return cls(position, 0.0, camera.effective_height(), 1.0, camera.background)

    def pixels_per_unit(self, viewport_height: float) -> float:
        return viewport_height / max(0.0001, self.ortho_height)

    def visible_size(self, viewport_size: Tuple[float, float]) -> Vec2:
        width, height = viewport_size
        ppu = self.pixels_per_unit(height)
        return Vec2(width / max(ppu, 1e-6), height / max(ppu, 1e-6))

    def visible_rect(self, viewport_size: Tuple[float, float]) -> Rect:
        size = self.visible_size(viewport_size)
        return Rect.from_center(self.position, size).expanded(0.5)

    def transform(self, viewport_size: Tuple[float, float]) -> QTransform:
        width, height = viewport_size
        ppu = self.pixels_per_unit(height)
        transform = QTransform()
        transform.translate(width / 2.0, height / 2.0)
        transform.rotate(-self.rotation)
        transform.scale(ppu, ppu)
        transform.translate(-self.position.x, -self.position.y)
        return transform

    def world_to_screen(self, point: Vec2, viewport_size: Tuple[float, float]) -> Vec2:
        width, height = viewport_size
        delta = (point - self.position).rotated(-self.rotation) * self.pixels_per_unit(height)
        return Vec2(width / 2.0 + delta.x, height / 2.0 + delta.y)

    def screen_to_world(self, point: Vec2, viewport_size: Tuple[float, float]) -> Vec2:
        width, height = viewport_size
        ppu = self.pixels_per_unit(height)
        delta = Vec2(point.x - width / 2.0, point.y - height / 2.0) * (1.0 / ppu)
        return Vec2(delta.x, delta.y).rotated(self.rotation) + self.position

    def screen_scale(self, viewport_size: Tuple[float, float]) -> float:
        return self.pixels_per_unit(viewport_size[1])


class Renderer:
    def __init__(self, assets=None):
        self.assets = assets
        self.visible_rect = Rect(-1e6, -1e6, 2e6, 2e6)
        self.camera = CameraView()
        self.viewport_size = (1280.0, 720.0)
        self.painter: Optional[QPainter] = None
        self.draw_calls = 0
        self._flip_cache = {}

    # -- frame ---------------------------------------------------------------
    def begin(self, painter: QPainter, viewport_size: Tuple[float, float],
              camera: CameraView, clear: bool = True) -> None:
        self.painter = painter
        self.viewport_size = (float(viewport_size[0]), float(viewport_size[1]))
        self.camera = camera
        self.visible_rect = camera.visible_rect(self.viewport_size)
        self.draw_calls = 0
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if clear:
            painter.fillRect(QRectF(0, 0, self.viewport_size[0], self.viewport_size[1]),
                             _qcolor(camera.background))
        painter.setTransform(camera.transform(self.viewport_size))

    def end(self) -> None:
        if self.painter is not None:
            self.painter.restore()
        self.painter = None

    # -- internal ------------------------------------------------------------
    def _is_visible(self, rect: Rect) -> bool:
        return rect.overlaps(self.visible_rect)

    def _set_pen_brush(self, color: Color, filled: bool, line_width_px: float = 2.0) -> None:
        painter = self.painter
        if painter is None:
            return
        qcolor = _qcolor(color)
        if filled:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(qcolor))
        else:
            pen = QPen(qcolor)
            pen.setWidthF(max(0.1, line_width_px / PIXELS_PER_UNIT))
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)

    def _apply_transform(self, matrix: Sequence[float]) -> None:
        painter = self.painter
        if painter is None:
            return
        a, b, c, d, tx, ty = matrix
        painter.setTransform(QTransform(a, c, b, d, tx, ty) * self.camera.transform(self.viewport_size))

    # -- sprites -------------------------------------------------------------
    def draw_sprite(
        self,
        sprite: str,
        position: Vec2,
        size: Vec2,
        rotation: float = 0.0,
        color: Color = None,
        flip_x: bool = False,
        flip_y: bool = False,
        pivot: Vec2 = None,
        src_rect: Optional[Rect] = None,
        smoothing: bool = False,
        opacity: float = 1.0,
    ) -> None:
        painter = self.painter
        if painter is None or not sprite or self.assets is None:
            return
        color = color or Color.white()
        pivot = pivot or Vec2(0.5, 0.5)
        world_rect = Rect.from_center(position, size).expanded(0.5)
        if not self._is_visible(world_rect):
            return
        pixmap = self.assets.texture(sprite)
        if pixmap.isNull():
            return
        source = QRectF()
        if src_rect is not None:
            source = QRectF(src_rect.x, src_rect.y, src_rect.w, src_rect.h)
        try:
            self._draw_pixmap(pixmap, source, position, size, rotation, color,
                              flip_x, flip_y, pivot, smoothing, opacity)
        except Exception:
            return
        self.draw_calls += 1

    def _flipped_pixmap(self, pixmap: QPixmap, flip_x: bool, flip_y: bool) -> QPixmap:
        if not flip_x and not flip_y:
            return pixmap
        key = (pixmap.cacheKey(), flip_x, flip_y)
        cached = self._flip_cache.get(key)
        if cached is not None:
            return cached
        flipped = pixmap.transformed(QTransform(-1 if flip_x else 1, 0, 0, -1 if flip_y else 1, 0, 0))
        if len(self._flip_cache) > 128:
            self._flip_cache.clear()
        self._flip_cache[key] = flipped
        return flipped

    def _draw_pixmap(self, pixmap: QPixmap, source: QRectF, position: Vec2, size: Vec2,
                     rotation: float, color: Color, flip_x: bool, flip_y: bool,
                     pivot: Vec2, smoothing: bool, opacity: float) -> None:
        painter = self.painter
        if painter is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, bool(smoothing))
        painter.translate(position.x, position.y)
        painter.rotate(rotation)
        target = QRectF(-size.x * pivot.x, -size.y * pivot.y, size.x, size.y)
        pixmap = self._flipped_pixmap(pixmap, flip_x, flip_y)
        if source.isNull() or source.isEmpty():
            source = QRectF(0, 0, pixmap.width(), pixmap.height())
        painter.setOpacity(float(max(0.0, min(1.0, color.a * opacity))))
        if color.r != 1.0 or color.g != 1.0 or color.b != 1.0:
            # Tint by drawing the sprite then compositing a multiply layer.
            painter.drawPixmap(target, pixmap, source)
            painter.setCompositionMode(QPainter.CompositionMode_Multiply)
            painter.fillRect(target, _qcolor(Color(color.r, color.g, color.b, 1.0), 1.0))
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        else:
            painter.drawPixmap(target, pixmap, source)
        painter.restore()

    def draw_sliced_sprite(self, sprite: str, position: Vec2, size: Vec2,
                           border: int, color: Color = None, rotation: float = 0.0,
                           pivot: Vec2 = None, opacity: float = 1.0) -> None:
        if self.painter is None or self.assets is None or not sprite:
            return
        pixmap = self.assets.texture(sprite)
        if pixmap.isNull():
            return
        pivot = pivot or Vec2(0.5, 0.5)
        width, height = pixmap.width(), pixmap.height()
        border = max(1, min(int(border), width // 2, height // 2))
        source_parts = [
            (0, 0, border, border),
            (border, 0, width - border * 2, border),
            (width - border, 0, border, border),
            (0, border, border, height - border * 2),
            (border, border, width - border * 2, height - border * 2),
            (width - border, border, border, height - border * 2),
            (0, height - border, border, border),
            (border, height - border, width - border * 2, border),
            (width - border, height - border, border, border),
        ]
        targets = [
            (0, 0, border, border),
            (border, 0, width - border * 2, border),
            (width - border, 0, border, border),
            (0, border, border, height - border * 2),
            (border, border, width - border * 2, height - border * 2),
            (width - border, border, border, height - border * 2),
            (0, height - border, border, border),
            (border, height - border, width - border * 2, border),
            (width - border, height - border, border, border),
        ]
        painter = self.painter
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        painter.translate(position.x, position.y)
        painter.rotate(rotation)
        target_rect = QRectF(-size.x * pivot.x, -size.y * pivot.y, size.x, size.y)
        sx = size.x / max(1, width)
        sy = size.y / max(1, height)
        color = color or Color.white()
        painter.setOpacity(max(0.0, min(1.0, color.a * opacity)))
        for (sx0, sy0, sw, sh), (tx0, ty0, tw, th) in zip(source_parts, targets):
            if sw <= 0 or sh <= 0:
                continue
            source = QRectF(sx0, sy0, sw, sh)
            target = QRectF(
                target_rect.x() + tx0 * sx,
                target_rect.y() + ty0 * sy,
                tw * sx, th * sy,
            )
            painter.drawPixmap(target, pixmap, source)
        painter.restore()
        self.draw_calls += 1

    def draw_sprite_component(self, comp, assets=None) -> None:
        assets = assets or self.assets
        if assets is None or not comp.sprite:
            return
        world_matrix = comp.transform.world_matrix()
        position = mat_apply(world_matrix, Vec2(0, 0))
        size = comp.world_size(assets)
        rotation = comp.transform.world_rotation
        scale = comp.transform.world_scale
        size = Vec2(size.x * abs(scale.x), size.y * abs(scale.y))
        pivot = comp.pivot
        if comp.draw_mode == "sliced" and comp.slice_border > 0:
            self.draw_sliced_sprite(comp.sprite, position, size, comp.slice_border,
                                    comp.color, rotation, pivot)
        elif comp.draw_mode == "tiled":
            self._draw_tiled(comp, assets, position, size, rotation, pivot)
        else:
            self.draw_sprite(
                comp.sprite, position, size, rotation, comp.color,
                comp.flip_x, comp.flip_y, pivot,
                smoothing=not comp.pixel_art,
            )

    def _draw_tiled(self, comp, assets, position: Vec2, size: Vec2,
                    rotation: float, pivot: Vec2) -> None:
        painter = self.painter
        if painter is None:
            return
        native = comp.texture_size(assets)
        tile_w = native.x / PIXELS_PER_UNIT
        tile_h = native.y / PIXELS_PER_UNIT
        if tile_w <= 0 or tile_h <= 0:
            return
        painter.save()
        painter.translate(position.x, position.y)
        painter.rotate(rotation)
        painter.translate(-size.x * pivot.x, -size.y * pivot.y)
        painter.setClipRect(QRectF(0, 0, size.x, size.y))
        painter.setOpacity(strip_alpha := max(0.0, min(1.0, comp.color.a)))
        pixmap = assets.texture(comp.sprite)
        y = 0.0
        while y < size.y:
            x = 0.0
            while x < size.x:
                painter.drawPixmap(QRectF(x, y, tile_w + 0.004, tile_h + 0.004), pixmap,
                                   QRectF(0, 0, pixmap.width(), pixmap.height()))
                x += tile_w
            y += tile_h
        painter.restore()

    # -- shapes --------------------------------------------------------------
    def draw_rect(self, rect: Rect, color: Color, filled: bool = True,
                  line_width: float = 2.0, rotation: float = 0.0,
                  pivot: Vec2 = None) -> None:
        painter = self.painter
        if painter is None or not self._is_visible(rect.expanded(1.0)):
            return
        painter.save()
        if rotation:
            center = rect.center
            painter.translate(center.x, center.y)
            painter.rotate(rotation)
            painter.translate(-center.x, -center.y)
        self._set_pen_brush(color, filled, line_width)
        painter.drawRect(QRectF(rect.x, rect.y, rect.w, rect.h))
        painter.restore()
        self.draw_calls += 1

    def draw_round_rect(self, rect: Rect, color: Color, radius: float,
                        filled: bool = True, line_width: float = 2.0) -> None:
        painter = self.painter
        if painter is None:
            return
        self._set_pen_brush(color, filled, line_width)
        painter.drawRoundedRect(QRectF(rect.x, rect.y, rect.w, rect.h), radius, radius)
        self.draw_calls += 1

    def draw_circle(self, center: Vec2, radius: float, color: Color,
                    filled: bool = True, line_width: float = 2.0) -> None:
        painter = self.painter
        if painter is None:
            return
        self._set_pen_brush(color, filled, line_width)
        painter.drawEllipse(QPointF(center.x, center.y), radius, radius)
        self.draw_calls += 1

    def draw_line(self, start: Vec2, end: Vec2, color: Color, width: float = 2.0) -> None:
        painter = self.painter
        if painter is None:
            return
        pen = QPen(_qcolor(color))
        pen.setWidthF(max(0.1, width / PIXELS_PER_UNIT))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(QPointF(start.x, start.y), QPointF(end.x, end.y))
        self.draw_calls += 1

    def draw_polygon(self, points: List[Vec2], color: Color, filled: bool = True,
                     line_width: float = 2.0) -> None:
        painter = self.painter
        if painter is None or len(points) < 2:
            return
        self._set_pen_brush(color, filled, line_width)
        polygon = QPolygonF([QPointF(p.x, p.y) for p in points])
        painter.drawPolygon(polygon)
        self.draw_calls += 1

    def draw_mesh_component(self, comp) -> None:
        """2D scenes draw a mesh as its front face so it never disappears."""
        painter = self.painter
        if painter is None:
            return
        world_matrix = comp.transform.world_matrix()
        origin = mat_apply(world_matrix, Vec2(0, 0))
        size = comp.world_size()
        self.draw_rect(Rect.from_center(origin, size), comp.color, True, 1.5,
                       comp.transform.world_rotation)

    def draw_shape_component(self, comp) -> None:
        world_matrix = comp.transform.world_matrix()
        origin = mat_apply(world_matrix, Vec2(0, 0))
        rotation = comp.transform.world_rotation
        scale = comp.transform.world_scale
        size = Vec2(comp.size.x * abs(scale.x), comp.size.y * abs(scale.y))
        painter = self.painter
        if painter is None:
            return
        if comp.shape == "rectangle":
            rect = Rect.from_center(origin, size)
            self.draw_rect(rect, comp.color, comp.filled, comp.line_width, rotation)
        elif comp.shape == "circle":
            radius = comp.radius * max(abs(scale.x), abs(scale.y))
            self.draw_circle(origin, radius, comp.color, comp.filled, comp.line_width)
        elif comp.shape == "line":
            start = mat_apply(world_matrix, Vec2(-comp.size.x / 2, 0))
            end = mat_apply(world_matrix, Vec2(comp.size.x / 2, 0))
            self.draw_line(start, end, comp.color, comp.line_width)
        elif comp.shape == "polygon":
            points = [mat_apply(world_matrix, p) for p in comp.points]
            self.draw_polygon(points, comp.color, comp.filled, comp.line_width)

    # -- text ----------------------------------------------------------------
    def draw_text(
        self,
        text: str,
        position: Vec2,
        size_px: float = 32,
        color: Color = None,
        font: str = "",
        align: str = "center",
        width_px: float = 0.0,
        bold: bool = False,
        italic: bool = False,
        line_spacing: float = 1.15,
        rotation: float = 0.0,
        shadow: bool = False,
        opacity: float = 1.0,
    ) -> None:
        painter = self.painter
        if painter is None or not text:
            return
        color = color or Color.white()
        world_rect = Rect.from_center(position, Vec2(4, 2)).expanded(2)
        if not self._is_visible(world_rect):
            return
        screen = self.camera.world_to_screen(position, self.viewport_size)
        ppu = self.camera.pixels_per_unit(self.viewport_size[1])
        pixel_size = max(4.0, float(size_px) * ppu / PIXELS_PER_UNIT)
        wrap = float(width_px) * ppu / PIXELS_PER_UNIT if width_px else None
        layout = layout_text(text, font, pixel_size, bold, italic, wrap, align, line_spacing)
        screen_rotation = rotation - self.camera.rotation
        painter.save()
        # Text is laid out in screen pixels, so drop the world transform first.
        painter.setTransform(QTransform())
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.translate(screen.x, screen.y)
        painter.rotate(screen_rotation)
        baseline = -layout.height / 2.0 + layout.ascent
        painter.setOpacity(max(0.0, min(1.0, color.a * opacity)))
        brush = QBrush(_qcolor(color))
        if shadow:
            shadow_color = _qcolor(Color(0, 0, 0, 0.55 * color.a))
            for path in layout.lines:
                painter.save()
                painter.translate(pixel_size * 0.04, baseline + pixel_size * 0.06)
                painter.fillPath(path, QBrush(shadow_color))
                painter.restore()
        for path in layout.lines:
            painter.save()
            painter.translate(0.0, baseline)
            painter.fillPath(path, brush)
            painter.restore()
        painter.restore()
        self.draw_calls += 1

    def draw_text_layout(self, text: str, screen_position: Vec2, pixel_size: float,
                         color: Color, font: str = "", align: str = "left",
                         wrap: float = None, bold: bool = False, italic: bool = False,
                         shadow: bool = False, rotation: float = 0.0,
                         opacity: float = 1.0) -> None:
        """Screen-space text used by the UI layer."""
        painter = self.painter
        if painter is None or not text:
            return
        layout = layout_text(text, font, pixel_size, bold, italic, wrap, align)
        painter.save()
        painter.setTransform(QTransform())
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.translate(screen_position.x, screen_position.y)
        if rotation:
            painter.rotate(rotation)
        painter.setOpacity(max(0.0, min(1.0, color.a * opacity)))
        if shadow:
            shadow_brush = QBrush(_qcolor(Color(0, 0, 0, 0.5 * color.a)))
            for path in layout.lines:
                painter.translate(pixel_size * 0.04, pixel_size * 0.06)
                painter.fillPath(path, shadow_brush)
                painter.translate(-pixel_size * 0.04, -pixel_size * 0.06)
        brush = QBrush(_qcolor(color))
        for path in layout.lines:
            painter.fillPath(path, brush)
        painter.restore()

    # -- tilemap -------------------------------------------------------------
    def draw_tilemap(self, comp, assets=None) -> None:
        assets = assets or self.assets
        if assets is None or not comp.tileset or not comp.data:
            return
        painter = self.painter
        if painter is None:
            return
        pixmap = assets.texture(comp.tileset)
        if pixmap.isNull():
            return
        cols = comp.tileset_columns(assets)
        matrix = comp.transform.world_matrix()
        world_matrix = comp.transform.world_matrix()
        a, b, c, d, tx, ty = world_matrix
        painter.save()
        painter.setTransform(QTransform(a, c, b, d, tx, ty) * self.camera.transform(self.viewport_size))
        painter.setRenderHint(QPainter.SmoothPixmapTransform, not comp.pixel_art)
        painter.setOpacity(max(0.0, min(1.0, comp.color.a)))
        tile_w = comp.tile_width / PIXELS_PER_UNIT
        tile_h = comp.tile_height / PIXELS_PER_UNIT
        view = self.visible_rect
        # Determine visible tile range in local space (ignoring rotation for culling).
        local_view = Rect.from_points([
            mat_apply(mat_inverse(world_matrix), corner) for corner in view.corners()
        ])
        start_col = max(0, int(local_view.left / tile_w) - 1)
        end_col = min(comp.columns, int(local_view.right / tile_w) + 2)
        start_row = max(0, int(local_view.top / tile_h) - 1)
        end_row = min(comp.rows, int(local_view.bottom / tile_h) + 2)
        for row in range(start_row, end_row):
            line = comp.data[row]
            for col in range(start_col, min(end_col, len(line))):
                tile = int(line[col])
                if tile <= 0:
                    continue
                index = tile - 1
                sx = (index % cols) * comp.tile_width
                sy = (index // cols) * comp.tile_height
                if sx + comp.tile_width > pixmap.width() or sy + comp.tile_height > pixmap.height():
                    continue
                painter.drawPixmap(
                    QRectF(col * tile_w, row * tile_h, tile_w + 0.004, tile_h + 0.004),
                    pixmap,
                    QRectF(sx, sy, comp.tile_width, comp.tile_height),
                )
                self.draw_calls += 1
        painter.restore()

    # -- particles -----------------------------------------------------------
    def draw_particles(self, emitter, assets=None) -> None:
        assets = assets or self.assets
        if not emitter.particles:
            return
        matrix = emitter.transform.world_matrix()
        for particle in emitter.particles:
            position = particle.position
            if emitter.local_space:
                position = mat_apply(matrix, position)
            size_px = emitter.particle_size(particle)
            color = emitter.particle_color(particle)
            size = Vec2(size_px / PIXELS_PER_UNIT, size_px / PIXELS_PER_UNIT)
            if not self._is_visible(Rect.from_center(position, size).expanded(0.2)):
                continue
            if emitter.texture:
                self.draw_sprite(emitter.texture, position, size, particle.rotation,
                                 color, smoothing=False)
            else:
                self.draw_circle(position, size.x * 0.5, color, True)

    def measure_text(self, text: str, size_px: float, font: str = "", bold: bool = False,
                     italic: bool = False, wrap_px: float = 0.0) -> Vec2:
        layout = layout_text(text, font, max(4.0, size_px), bold, italic,
                             wrap_px or None, "left")
        return Vec2(layout.width, layout.height)
