"""Perspective (3D) rendering for Pebble.

Scenes carry a ``render_mode``.  In ``"2d"`` mode everything uses the
orthographic renderer in :mod:`pebble.render2d`.  In ``"3d"`` mode the same
components are drawn through a real perspective camera:

* every primitive — mesh face, sprite, shape, tilemap, text, particle — is
  projected to the screen and tagged with its distance from the camera,
* at the end of the frame that queue is sorted far-to-near inside each
  ``sorting_layer``, so geometry and sprites occlude each other correctly,
* meshes are solid, back-face culled and flat-shaded by the scene's
  directional light, with contact shadows and rotation on all three axes
  (``yaw``, ``pitch``, ``roll``),
* sprites and shapes are camera-facing billboards and the background is a soft
  sky gradient, which is what makes an orbiting camera read as 3D rather than
  as a table of cut-out cards,
* clipping against the near plane keeps geometry attached to the screen when
  the camera moves into it.

Physics remains 2D on the XY plane; Z is a rendering/depth axis.
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QLinearGradient, QPainter, QPen, QPixmap,
                           QPolygonF, QRadialGradient, QTransform)

from .components import ParticleEmitter, TextRenderer, Tilemap
from .constants import PIXELS_PER_UNIT
from .math2d import Color, Vec2, clamp, mat_apply
from .math3d import Vec3
from .render2d import _qcolor
from .textutil import layout_text

__all__ = ["Camera3D", "Light3D", "Renderer3D"]


def _convex_hull(points: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Convex hull of 2D points (Andrew's monotone chain).

    Used for contact shadows: the silhouette of a mesh cast onto the ground is
    the hull of its projected corners, which is a quad for a box but a longer
    polygon for a rotated or stretched block.
    """
    ordered = sorted({(round(x, 6), round(y, 6)) for x, y in points})
    if len(ordered) < 3:
        return ordered

    def cross(origin, a, b) -> float:
        return (a[0] - origin[0]) * (b[1] - origin[1]) - (a[1] - origin[1]) * (b[0] - origin[0])

    lower: List[Tuple[float, float]] = []
    for point in ordered:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper: List[Tuple[float, float]] = []
    for point in reversed(ordered):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def quad_transform(source: QPolygonF, destination: QPolygonF):
    """Homography mapping one quad onto another, or ``None`` if degenerate.

    PySide returns either a ``QTransform`` or a ``(QTransform, bool)`` pair
    depending on the binding version, and silently returns nonsense for a
    collapsed quad, so the area is checked first.
    """
    if source.count() < 4 or destination.count() < 4:
        return None
    area = 0.0
    for index in range(4):
        point = destination[index]
        following = destination[(index + 1) % 4]
        area += point.x() * following.y() - following.x() * point.y()
    if abs(area) * 0.5 < 0.5:
        return None
    try:
        result = QTransform.quadToQuad(source, destination)
    except Exception:
        return None
    if isinstance(result, tuple):
        result, ok = result
        if not ok:
            return None
    return result


class Camera3D:
    """An orbit-style perspective camera looking at :attr:`focus`.

    ``yaw`` rotates around the vertical axis, ``pitch`` tilts the camera down
    (positive = looking down from above).  With zero yaw/pitch the camera sits
    behind the scene on -Z and looks along +Z, matching the 2D screen axes.

    With ``first_person`` the camera sits *at* the focus instead of orbiting it
    and simply looks along ``yaw``/``pitch`` — the same point of view a player
    has from inside their own head.
    """

    PROJECTIONS = ("perspective", "orthographic")

    def __init__(
        self,
        focus: Vec3 = None,
        yaw: float = 0.0,
        pitch: float = 18.0,
        distance: float = 12.0,
        fov: float = 60.0,
        projection: str = "perspective",
        ortho_height: float = 10.0,
        viewport: Sequence[float] = (1280.0, 720.0),
        background: Color = None,
        near: float = 0.08,
        first_person: bool = False,
        fog_start: float = 0.0,
        fog_end: float = 0.0,
    ):
        self._ready = False
        self.first_person = bool(first_person)
        self._focus = focus.copy() if focus is not None else Vec3(0, 0, 0)
        self._yaw = float(yaw)
        self._pitch = clamp(float(pitch), -89.0, 89.0)
        self._distance = max(0.05, float(distance))
        self._fov = clamp(float(fov), 5.0, 170.0)
        self._projection = projection if projection in self.PROJECTIONS else "perspective"
        self._ortho_height = max(0.01, float(ortho_height))
        self.background = background.copy() if background is not None else Color.from_hex("#151a22")
        self.near = max(1e-3, float(near))
        self.fog_start = max(0.0, float(fog_start))
        self.fog_end = max(0.0, float(fog_end))
        self.viewport = (1.0, 1.0)
        self.center = Vec2(0.5, 0.5)
        self.focal = 1.0
        self.ortho_scale = 1.0
        self.eye = Vec3()
        self.forward = Vec3(0.0, 0.0, 1.0)
        self.right = Vec3(1.0, 0.0, 0.0)
        self.up = Vec3(0.0, -1.0, 0.0)
        self.set_viewport(viewport)

    # -- tunable geometry (every setter re-derives the basis) -----------------
    @property
    def focus(self) -> Vec3:
        return self._focus

    @focus.setter
    def focus(self, value: Vec3) -> None:
        self._focus = Vec3.from_any(value)
        self._rebuild()

    @property
    def yaw(self) -> float:
        return self._yaw

    @yaw.setter
    def yaw(self, value: float) -> None:
        self._yaw = float(value)
        self._rebuild()

    @property
    def pitch(self) -> float:
        return self._pitch

    @pitch.setter
    def pitch(self, value: float) -> None:
        self._pitch = clamp(float(value), -89.0, 89.0)
        self._rebuild()

    @property
    def distance(self) -> float:
        return self._distance

    @distance.setter
    def distance(self, value: float) -> None:
        self._distance = max(0.05, float(value))
        self._rebuild()

    @property
    def fov(self) -> float:
        return self._fov

    @fov.setter
    def fov(self, value: float) -> None:
        self._fov = clamp(float(value), 5.0, 170.0)
        self._update_lens()

    @property
    def projection(self) -> str:
        return self._projection

    @projection.setter
    def projection(self, value: str) -> None:
        self._projection = value if value in self.PROJECTIONS else "perspective"

    @property
    def ortho_height(self) -> float:
        return self._ortho_height

    @ortho_height.setter
    def ortho_height(self, value: float) -> None:
        self._ortho_height = max(0.01, float(value))
        self._update_lens()

    # -- geometry -------------------------------------------------------------
    def set_viewport(self, viewport: Sequence[float]) -> None:
        self.viewport = (max(1.0, float(viewport[0])), max(1.0, float(viewport[1])))
        width, height = self.viewport
        self.center = Vec2(width * 0.5, height * 0.5)
        self._update_lens()
        self._ready = True
        self._rebuild()

    def _update_lens(self) -> None:
        height = self.viewport[1]
        self.focal = (height * 0.5) / math.tan(math.radians(self._fov) * 0.5)
        self.ortho_scale = height / self._ortho_height

    def _rebuild(self) -> None:
        if not self._ready:
            return
        yaw = math.radians(self._yaw)
        pitch = math.radians(self._pitch)
        # Direction from the focus point back towards the camera.
        back = Vec3(
            -math.sin(yaw) * math.cos(pitch),
            -math.sin(pitch),
            -math.cos(yaw) * math.cos(pitch),
        )
        if self.first_person:
            self.eye = self._focus.copy()
            self.forward = (-back).normalized()
        else:
            self.eye = self._focus + back * self._distance
            self.forward = (self._focus - self.eye).normalized()
        world_up = Vec3(0.0, -1.0, 0.0)
        right = self.forward.cross(world_up)
        if right.length() < 1e-6:
            right = Vec3(1.0, 0.0, 0.0)
        self.right = right.normalized()
        self.up = self.right.cross(self.forward).normalized()

    def copy(self) -> "Camera3D":
        return Camera3D(
            self.focus, self.yaw, self.pitch, self.distance, self.fov,
            self.projection, self.ortho_height, self.viewport,
            self.background, self.near, self.first_person,
            self.fog_start, self.fog_end,
        )

    def with_viewport(self, viewport: Sequence[float], background: Color = None) -> "Camera3D":
        camera = self.copy()
        camera.set_viewport(viewport)
        if background is not None:
            camera.background = background.copy()
        return camera

    # -- projection -----------------------------------------------------------
    def project(self, point: Vec3) -> Optional[Tuple[float, float, float]]:
        """Screen position and depth for a world point, or ``None`` if behind."""
        delta = point - self.eye
        depth = delta.dot(self.forward)
        if depth <= self.near:
            return None
        x = delta.dot(self.right)
        # `up` points towards the top of the screen, while screen Y grows
        # downwards, hence the subtraction.
        y = delta.dot(self.up)
        if self.projection == "orthographic":
            return (self.center.x + x * self.ortho_scale,
                    self.center.y - y * self.ortho_scale, depth)
        return (self.center.x + x / depth * self.focal,
                self.center.y - y / depth * self.focal, depth)

    def depth_of(self, point: Vec3) -> Optional[float]:
        result = self.project(point)
        return None if result is None else result[2]

    def pixels_per_unit(self, depth: float) -> float:
        if self.projection == "orthographic":
            return self.ortho_scale
        return self.focal / max(self.near, depth)

    def fog_factor(self, depth: float) -> float:
        """How much distance haze to blend in at ``depth`` (0..0.9)."""
        if self.fog_end <= self.fog_start:
            return 0.0
        span = self.fog_end - self.fog_start
        return clamp((depth - self.fog_start) / span, 0.0, 1.0) * 0.9

    def screen_to_plane(self, screen: Vec2, plane_z: float = 0.0) -> Optional[Vec3]:
        """Unproject a screen point onto the horizontal plane at ``plane_z``."""
        dx = screen.x - self.center.x
        dy = screen.y - self.center.y
        if self.projection == "orthographic":
            direction = self.forward
        else:
            direction = (self.forward * self.focal
                         + self.right * dx
                         - self.up * dy)
        direction = direction.normalized()
        if abs(direction.z) < 1e-6:
            return None
        t = (plane_z - self.eye.z) / direction.z
        if t <= 0:
            return None
        hit = self.eye + direction * t
        return Vec3(hit.x, hit.y, plane_z)


class Light3D:
    """A single directional light used for flat-shaded meshes.

    ``yaw`` turns the light around the vertical axis, ``elevation`` lifts it
    above the scene (90 = straight overhead).  ``direction`` points from a
    surface towards the light, so a face is bright when its normal agrees with
    it.  Unlit areas keep ``ambient`` of their colour, which is what stops the
    dark side of a box from turning black and unreadable.
    """

    def __init__(self, yaw: float = -35.0, elevation: float = 52.0,
                 color: Color = None, intensity: float = 1.0,
                 ambient: float = 0.42):
        self.yaw = float(yaw)
        self.elevation = clamp(float(elevation), -89.0, 89.0)
        self.color = color.copy() if color is not None else Color.white()
        self.intensity = max(0.0, float(intensity))
        self.ambient = clamp(float(ambient), 0.0, 1.0)
        self.direction = Vec3(0.0, -1.0, 0.0)
        self.update()

    def update(self) -> "Light3D":
        yaw = math.radians(self.yaw)
        lift = math.radians(clamp(self.elevation, -89.0, 89.0))
        # Y points down on screen, so -sin(lift) is "above the scene"; -cos(lift)
        # brings the light round to the front where the camera is.
        self.direction = Vec3(
            math.cos(lift) * math.sin(yaw),
            -math.sin(lift),
            -math.cos(lift) * math.cos(yaw),
        ).normalized()
        return self

    def factor(self, normal: Vec3) -> float:
        """Brightness multiplier for a face with the given (unit) normal."""
        lambert = max(0.0, normal.normalized().dot(self.direction))
        return clamp(self.ambient + (1.0 - self.ambient) * lambert * self.intensity,
                     0.0, 1.0)

    def shade(self, color: Color, normal: Vec3) -> Color:
        """``color`` lit by this light for a face facing ``normal``."""
        factor = self.factor(normal)
        return Color(
            clamp(color.r * self.color.r * factor, 0.0, 1.0),
            clamp(color.g * self.color.g * factor, 0.0, 1.0),
            clamp(color.b * self.color.b * factor, 0.0, 1.0),
            color.a,
        )


class Renderer3D:
    """Draws a scene through a :class:`Camera3D` with a depth-sorted pipeline.

    Every visible thing — mesh faces, sprites, shapes, tilemaps, text and
    particles — is projected into screen space, tagged with its distance from
    the camera and pushed into one queue.  At the end of the frame the queue is
    sorted far-to-near (inside each sorting layer) and painted, so boxes,
    characters and effects occlude each other in the right order instead of
    every object being drawn in a single flat pass.

    Sprites and shapes are camera-facing billboards, the way a 3D engine shows
    sprite art: they stay readable from every angle and never collapse to a
    line when the camera orbits edge-on.  Meshes are solid, back-face culled and
    flat-shaded by the scene's directional light.
    """

    def __init__(self, assets=None):
        self.assets = assets
        self.camera = Camera3D()
        self.light = Light3D()
        self.viewport_size = (1280.0, 720.0)
        self.painter: Optional[QPainter] = None
        self.draw_calls = 0
        self._queue: List[tuple] = []
        self._sequence = 0
        self._flip_cache = {}

    # -- frame ---------------------------------------------------------------
    def begin(self, painter: QPainter, viewport_size: Sequence[float],
              camera: Camera3D, clear: bool = True) -> None:
        self.painter = painter
        self.viewport_size = (float(viewport_size[0]), float(viewport_size[1]))
        self.camera = camera
        self.draw_calls = 0
        self._queue = []
        self._sequence = 0
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if clear:
            self._paint_sky(painter)

    def end(self) -> None:
        painter = self.painter
        if painter is None:
            return
        self._queue.sort(key=lambda item: item[:3])
        for _layer, _depth, _sequence, draw in self._queue:
            try:
                draw(painter)
            except Exception:
                continue
        self._queue = []
        painter.restore()
        self.painter = None

    def _paint_sky(self, painter: QPainter) -> None:
        """A soft vertical gradient behind the scene, so 3D reads as open space."""
        width, height = self.viewport_size
        base = self.camera.background
        top = Color(base.r * 0.35, base.g * 0.42, base.b * 0.58, 1.0)
        horizon = Color(clamp(base.r * 1.45 + 0.03, 0.0, 1.0),
                        clamp(base.g * 1.45 + 0.03, 0.0, 1.0),
                        clamp(base.b * 1.35 + 0.04, 0.0, 1.0), 1.0)
        gradient = QLinearGradient(0.0, 0.0, 0.0, height)
        gradient.setColorAt(0.0, _qcolor(top))
        gradient.setColorAt(0.62, _qcolor(base))
        gradient.setColorAt(1.0, _qcolor(horizon))
        painter.fillRect(QRectF(0.0, 0.0, width, height), QBrush(gradient))

    def _submit(self, depth: float, layer: int, draw) -> None:
        # Sorting layers lead and distance breaks ties inside a layer.  Depth-first
        # ordering looks tempting, but a huge floor plane would then paint over
        # whatever stands further along it.
        self._queue.append((int(layer), -float(depth), self._sequence, draw))
        self._sequence += 1

    # -- helpers -------------------------------------------------------------
    def depth_of(self, position: Vec3) -> Optional[float]:
        return self.camera.depth_of(position)

    def _flipped(self, pixmap: QPixmap, flip_x: bool, flip_y: bool) -> QPixmap:
        if not flip_x and not flip_y:
            return pixmap
        key = (pixmap.cacheKey(), flip_x, flip_y)
        cached = self._flip_cache.get(key)
        if cached is not None:
            return cached
        flipped = pixmap.transformed(
            QTransform(-1 if flip_x else 1, 0, 0, -1 if flip_y else 1, 0, 0))
        if len(self._flip_cache) > 128:
            self._flip_cache.clear()
        self._flip_cache[key] = flipped
        return flipped

    @staticmethod
    def _is_tinted(color: Color) -> bool:
        return color.r < 0.999 or color.g < 0.999 or color.b < 0.999

    def _paint_tinted(self, painter: QPainter, rect: QRectF, color: Color) -> None:
        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
        painter.fillRect(rect, _qcolor(Color(color.r, color.g, color.b, 1.0), 1.0))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

    def _project_polygon(self, points: Sequence[Vec3]):
        """Project a world polygon, clipping it against the near plane.

        Returns ``(screen_points, depth)`` or ``None``.  The depth is the mean
        camera-space Z of the clipped polygon, which is what the queue sorts by.
        """
        camera = self.camera
        if len(points) < 3:
            return None
        near = camera.near
        eye = camera.eye
        camera_space = []
        for point in points:
            delta = point - eye
            camera_space.append((delta.dot(camera.right),
                                 delta.dot(camera.up),
                                 delta.dot(camera.forward)))
        clipped = []
        for index, current in enumerate(camera_space):
            previous = camera_space[index - 1]
            current_in = current[2] >= near
            previous_in = previous[2] >= near
            if current_in != previous_in:
                span = current[2] - previous[2]
                t = 0.0 if abs(span) < 1e-9 else (near - previous[2]) / span
                clipped.append((previous[0] + (current[0] - previous[0]) * t,
                                previous[1] + (current[1] - previous[1]) * t,
                                near))
            if current_in:
                clipped.append(current)
        if len(clipped) < 3:
            return None
        depth = sum(point[2] for point in clipped) / len(clipped)
        orthographic = camera.projection == "orthographic"
        center = camera.center
        screen: List[QPointF] = []
        for x, y, z in clipped:
            if orthographic:
                screen.append(QPointF(center.x + x * camera.ortho_scale,
                                      center.y - y * camera.ortho_scale))
            else:
                screen.append(QPointF(center.x + x / z * camera.focal,
                                      center.y - y / z * camera.focal))
        return screen, depth

    @staticmethod
    def _face_center(corners: Sequence[Vec3]) -> Vec3:
        count = float(len(corners)) or 1.0
        return Vec3(sum(point.x for point in corners) / count,
                    sum(point.y for point in corners) / count,
                    sum(point.z for point in corners) / count)

    @staticmethod
    def _paint_polygon(painter: QPainter, screen: List[QPointF], color: Color,
                       outline: Optional[Color] = None) -> None:
        polygon = QPolygonF(screen)
        # A hairline of the fill colour closes the antialiasing seams between
        # neighbouring faces, which otherwise show the sky through a box.
        edge = QPen(_qcolor(color))
        edge.setWidthF(0.9)
        edge.setJoinStyle(Qt.RoundJoin)
        painter.save()
        painter.setPen(edge)
        painter.setBrush(QBrush(_qcolor(color)))
        painter.drawPolygon(polygon)
        if outline is not None:
            pen = QPen(_qcolor(outline))
            pen.setWidthF(1.1)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(polygon)
        painter.restore()

    # -- meshes --------------------------------------------------------------
    def mesh_space(self, comp):
        """Local space of a mesh: placement, orientation and half extents."""
        transform = comp.transform
        half_w = max(0.005, abs(comp.size.x) * 0.5)
        half_h = max(0.005, abs(comp.size.y) * 0.5)
        half_d = max(0.005, abs(float(comp.depth))) * 0.5
        yaw = math.radians(float(comp.yaw))
        pitch = math.radians(float(getattr(comp, "pitch", 0.0) or 0.0))
        roll = math.radians(float(getattr(comp, "roll", 0.0) or 0.0))
        cos_y, sin_y = math.cos(yaw), math.sin(yaw)
        cos_p, sin_p = math.cos(pitch), math.sin(pitch)
        cos_r, sin_r = math.cos(roll), math.sin(roll)
        matrix = transform.world_matrix()
        base_z = transform.world_z
        # A yawed mesh has to scale along all three of its own axes, or the
        # width a part scales up swaps places with a depth that never does and
        # the model changes shape as it turns.
        a, b, c, d, _tx, _ty = matrix
        scale_z = 0.5 * (math.hypot(a, c) + math.hypot(b, d)) or 1.0

        def turn(x: float, y: float, z: float):
            if roll:
                x, y = x * cos_r - y * sin_r, x * sin_r + y * cos_r
            if pitch:
                y, z = y * cos_p - z * sin_p, y * sin_p + z * cos_p
            if yaw:
                x, z = x * cos_y + z * sin_y, -x * sin_y + z * cos_y
            return (x, y, z)

        def place(x: float, y: float, z: float) -> Vec3:
            world = mat_apply(matrix, Vec2(x, y))
            return Vec3(world.x, world.y, base_z + z * scale_z)

        return turn, place, half_w, half_h, half_d

    @staticmethod
    def _ring(half_w: float, half_d: float, segments: int) -> List[Tuple[float, float]]:
        return [(half_w * math.cos(math.tau * index / segments),
                 half_d * math.sin(math.tau * index / segments))
                for index in range(segments)]

    def _cylinder_faces(self, comp, turn, place, half_w, half_h, half_d):
        """An upright column: ``segments`` side quads plus a cap at each end."""
        segments = max(3, min(48, int(getattr(comp, "segments", 16) or 16)))
        ring = self._ring(half_w, half_d, segments)
        faces = []
        for index, (x0, z0) in enumerate(ring):
            x1, z1 = ring[(index + 1) % segments]
            angle = math.tau * (index + 0.5) / segments
            normal = Vec3(*turn(math.cos(angle) / half_w, 0.0,
                                math.sin(angle) / half_d)).normalized()
            faces.append((normal, [
                place(*turn(x0, -half_h, z0)), place(*turn(x1, -half_h, z1)),
                place(*turn(x1, half_h, z1)), place(*turn(x0, half_h, z0)),
            ]))
        faces.append((Vec3(*turn(0.0, -1.0, 0.0)),
                      [place(*turn(x, -half_h, z)) for x, z in ring]))
        faces.append((Vec3(*turn(0.0, 1.0, 0.0)),
                      [place(*turn(x, half_h, z)) for x, z in reversed(ring)]))
        return faces

    def _wedge_faces(self, turn, place, half_w, half_h, half_d):
        """A ramp: a triangular prism whose slope climbs towards local -X."""
        length = math.hypot(half_w, half_h) or 1.0
        slope_x, slope_y = half_h / length, -half_w / length
        return [
            (Vec3(*turn(0.0, 1.0, 0.0)), [
                place(*turn(-half_w, half_h, -half_d)),
                place(*turn(half_w, half_h, -half_d)),
                place(*turn(half_w, half_h, half_d)),
                place(*turn(-half_w, half_h, half_d)),
            ]),
            (Vec3(*turn(-1.0, 0.0, 0.0)), [
                place(*turn(-half_w, -half_h, half_d)),
                place(*turn(-half_w, -half_h, -half_d)),
                place(*turn(-half_w, half_h, -half_d)),
                place(*turn(-half_w, half_h, half_d)),
            ]),
            (Vec3(*turn(slope_x, slope_y, 0.0)).normalized(), [
                place(*turn(-half_w, -half_h, -half_d)),
                place(*turn(-half_w, -half_h, half_d)),
                place(*turn(half_w, half_h, half_d)),
                place(*turn(half_w, half_h, -half_d)),
            ]),
            (Vec3(*turn(0.0, 0.0, -1.0)), [
                place(*turn(-half_w, -half_h, -half_d)),
                place(*turn(-half_w, half_h, -half_d)),
                place(*turn(half_w, half_h, -half_d)),
            ]),
            (Vec3(*turn(0.0, 0.0, 1.0)), [
                place(*turn(-half_w, -half_h, half_d)),
                place(*turn(half_w, half_h, half_d)),
                place(*turn(-half_w, half_h, half_d)),
            ]),
        ]

    def _pyramid_faces(self, turn, place, half_w, half_h, half_d):
        """A four-sided spike: a square base at +Y with the point straight up."""
        apex = place(*turn(0.0, -half_h, 0.0))
        origin = place(*turn(0.0, 0.0, 0.0))
        ring = ((-half_w, -half_d), (half_w, -half_d),
                (half_w, half_d), (-half_w, half_d))
        faces = []
        for index, (x0, z0) in enumerate(ring):
            x1, z1 = ring[(index + 1) % 4]
            p0 = place(*turn(x0, half_h, z0))
            p1 = place(*turn(x1, half_h, z1))
            normal = (p1 - p0).cross(apex - p0).normalized()
            face_center = Vec3((p0.x + p1.x + apex.x) / 3.0,
                               (p0.y + p1.y + apex.y) / 3.0,
                               (p0.z + p1.z + apex.z) / 3.0)
            if normal.dot(face_center - origin) < 0:
                normal = -normal
            faces.append((normal, [p0, p1, apex]))
        faces.append((Vec3(*turn(0.0, 1.0, 0.0)).normalized(),
                      [place(*turn(x, half_h, z)) for x, z in reversed(ring)]))
        return faces

    def mesh_faces(self, comp) -> List[Tuple[Vec3, List[Vec3]]]:
        """World-space faces of a :class:`MeshRenderer`, as (normal, corners)."""
        turn, place, half_w, half_h, half_d = self.mesh_space(comp)

        if comp.mesh == "cylinder":
            return self._cylinder_faces(comp, turn, place, half_w, half_h, half_d)

        if comp.mesh == "wedge":
            return self._wedge_faces(turn, place, half_w, half_h, half_d)

        if comp.mesh == "pyramid":
            return self._pyramid_faces(turn, place, half_w, half_h, half_d)

        if comp.mesh == "floor":
            corners = [turn(-half_w, 0.0, -half_d), turn(half_w, 0.0, -half_d),
                       turn(half_w, 0.0, half_d), turn(-half_w, 0.0, half_d)]
            return [(Vec3(*turn(0.0, -1.0, 0.0)), [place(*corner) for corner in corners])]

        specs = (
            ((0.0, 0.0, -1.0), ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1))),
            ((0.0, 0.0, 1.0), ((1, -1, 1), (-1, -1, 1), (-1, 1, 1), (1, 1, 1))),
            ((-1.0, 0.0, 0.0), ((-1, -1, 1), (-1, -1, -1), (-1, 1, -1), (-1, 1, 1))),
            ((1.0, 0.0, 0.0), ((1, -1, -1), (1, -1, 1), (1, 1, 1), (1, 1, -1))),
            ((0.0, -1.0, 0.0), ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1))),
            ((0.0, 1.0, 0.0), ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1))),
        )
        faces = []
        for normal, signs in specs:
            normal_vector = Vec3(*turn(*normal)).normalized()
            corners = [place(*turn(sx * half_w, sy * half_h, sz * half_d))
                       for sx, sy, sz in signs]
            faces.append((normal_vector, corners))
        return faces

    def shadow_polygon(self, comp) -> Optional[List[Vec3]]:
        """World-space contact shadow of a mesh, or ``None`` when it has none."""
        if comp.mesh == "floor" or not getattr(comp, "shadow", True):
            return None
        turn, place, half_w, half_h, half_d = self.mesh_space(comp)
        corners = [place(*turn(sx * half_w, sy * half_h, sz * half_d))
                   for sx in (-1.0, 1.0) for sy in (-1.0, 1.0) for sz in (-1.0, 1.0)]
        base_y = max(point.y for point in corners)
        lift = self.light.direction
        flat = []
        for point in corners:
            height = base_y - point.y
            scale = min(height / max(1e-3, abs(lift.y)), height * 4.0)
            flat.append((point.x - scale * lift.x, point.z - scale * lift.z))
        hull = _convex_hull(flat)
        if len(hull) < 3:
            return None
        return [Vec3(x, base_y, z) for x, z in hull]

    def _submit_shadow(self, comp, points: Sequence[Vec3]) -> None:
        projected = self._project_polygon(points)
        if projected is None:
            return
        screen, depth = projected
        strength = clamp(float(getattr(comp, "shadow_strength", 0.45)), 0.0, 1.0)
        alpha = strength * comp.color.a
        if alpha <= 0.01:
            return
        xs = [point.x() for point in screen]
        ys = [point.y() for point in screen]
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        if span_x < 1.0 and span_y < 1.0:
            return
        center = QPointF((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)
        radius = max(2.0, math.hypot(span_x, span_y) * 0.55)
        dark = Color(0.02, 0.03, 0.06)
        gradient = QRadialGradient(center, radius)
        gradient.setColorAt(0.0, _qcolor(dark, alpha))
        gradient.setColorAt(0.6, _qcolor(dark, alpha * 0.55))
        gradient.setColorAt(1.0, _qcolor(dark, 0.0))

        def paint(painter: QPainter) -> None:
            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(gradient))
            painter.drawPolygon(QPolygonF(screen))
            painter.restore()
            self.draw_calls += 1

        # Ties with the floor it lies on go to the shadow, not the floor.
        self._submit(depth * 0.999, int(getattr(comp, "sorting_layer", 0)), paint)

    def draw_mesh_component(self, comp) -> None:
        """Queue a solid primitive, back-face culled and flat shaded."""
        if not comp.visible:
            return
        silhouette = self.shadow_polygon(comp)
        if silhouette is not None:
            self._submit_shadow(comp, silhouette)
        eye = self.camera.eye
        layer = int(getattr(comp, "sorting_layer", 0))
        edge = Color(0.04, 0.05, 0.08, comp.color.a)
        for normal, corners in self.mesh_faces(comp):
            to_face = self._face_center(corners) - eye
            if normal.dot(to_face) >= -1e-4:
                continue  # facing away from the camera
            # A big floor quad is chopped into cells so each one sorts by its own
            # distance; sorting a 56-unit plane by its centre would make it
            # swallow, or be swallowed by, anything standing on it.
            chunks = self._split_quad(corners) if comp.mesh == "floor" else (corners,)
            for chunk in chunks:
                projected = self._project_polygon(chunk)
                if projected is None:
                    continue
                screen, depth = projected
                color = self.light.shade(comp.color, normal) if comp.shaded else comp.color
                color = self._fogged(color, depth)
                outline = color.lerp(edge, 0.55) if comp.outline else None
                self._submit(depth, layer,
                             lambda painter, s=screen, c=color, o=outline:
                             self._paint_mesh_face(painter, s, c, o))

    @staticmethod
    def _split_quad(corners, cell: float = 6.0):
        """Slice a floor quad into a grid of smaller quads, in world space."""
        p0, p1, p2, p3 = corners
        across = math.ceil((p1 - p0).length() / cell)
        along = math.ceil((p3 - p0).length() / cell)
        if across <= 1 and along <= 1:
            return (corners,)
        across = max(1, min(16, across))
        along = max(1, min(16, along))

        def at(u: float, v: float):
            near = p0 + (p1 - p0) * u
            far = p3 + (p2 - p3) * u
            return near + (far - near) * v

        cells = []
        for i in range(across):
            u0, u1 = i / across, (i + 1) / across
            for j in range(along):
                v0, v1 = j / along, (j + 1) / along
                cells.append([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)])
        return cells

    def _fogged(self, color: Color, depth: float) -> Color:
        """Blend a surface towards the sky with distance (aerial perspective)."""
        amount = self.camera.fog_factor(depth)
        if amount <= 0.001:
            return color
        base = self.camera.background
        return color.lerp(Color(base.r, base.g, base.b, color.a), amount)

    def _paint_mesh_face(self, painter: QPainter, screen, color: Color,
                         outline: Optional[Color]) -> None:
        self._paint_polygon(painter, screen, color, outline)
        self.draw_calls += 1

    # -- billboards ----------------------------------------------------------
    def _billboard_axes(self, rotation: float):
        """Screen-space right/down vectors for a camera-facing quad."""
        camera = self.camera
        radians = math.radians(rotation)
        cos_a, sin_a = math.cos(radians), math.sin(radians)
        axis_x = camera.right * cos_a - camera.up * sin_a
        axis_y = camera.right * (-sin_a) - camera.up * cos_a
        return axis_x, axis_y

    def _billboard_quad(self, position: Vec3, size: Vec2, rotation: float,
                        pivot: Vec2) -> Optional[List[QPointF]]:
        """Corners of a camera-facing quad, or ``None`` if it crosses the camera."""
        axis_x, axis_y = self._billboard_axes(rotation)
        left = -size.x * pivot.x
        top = -size.y * pivot.y
        local = ((left, top), (left + size.x, top),
                 (left + size.x, top + size.y), (left, top + size.y))
        corners = []
        for x, y in local:
            world = position + axis_x * x + axis_y * y
            projected = self.camera.project(world)
            if projected is None:
                return None
            corners.append(QPointF(projected[0], projected[1]))
        return corners

    def _texture_quad(self, pixmap: QPixmap, corners: List[QPointF], source_w: float,
                      source_h: float, color: Color, opacity: float,
                      smoothing: bool, fog: float = 0.0) -> None:
        painter = self.painter
        if painter is None:
            return
        source = QPolygonF([QPointF(0, 0), QPointF(source_w, 0),
                            QPointF(source_w, source_h), QPointF(0, source_h)])
        frame = quad_transform(source, QPolygonF(corners))
        if frame is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, bool(smoothing))
        painter.setTransform(frame, True)
        painter.setOpacity(clamp(color.a * opacity, 0.0, 1.0))
        target = QRectF(0, 0, source_w, source_h)
        painter.drawPixmap(target, pixmap, target)
        if self._is_tinted(color):
            self._paint_tinted(painter, target, color)
        if fog > 0.01:
            painter.fillRect(target, _qcolor(self.camera.background, fog))
        painter.restore()
        self.draw_calls += 1

    def draw_sprite(self, sprite: str, position: Vec3, size: Vec2,
                    rotation: float = 0.0, color: Color = None,
                    flip_x: bool = False, flip_y: bool = False,
                    pivot: Vec2 = None, smoothing: bool = False,
                    opacity: float = 1.0, billboard: bool = True) -> None:
        """Queue a sprite as a camera-facing billboard in world space."""
        if not sprite or self.assets is None:
            return
        pixmap = self.assets.texture(sprite)
        if pixmap.isNull():
            return
        tint = color or Color.white()
        pivot = pivot or Vec2(0.5, 0.5)
        corners = self._billboard_quad(position, size, rotation, pivot)
        if corners is None:
            return
        projected = self.camera.project(position)
        depth = projected[2] if projected is not None else 1.0
        pixmap = self._flipped(pixmap, flip_x, flip_y)
        self._submit(depth, 0,
                     lambda painter, p=pixmap, c=corners, t=tint,
                     w=pixmap.width(), h=pixmap.height(), o=opacity,
                     s=smoothing, f=self.camera.fog_factor(depth):
                     self._texture_quad(p, c, w, h, t, o, s, f))

    def draw_sprite_component(self, comp, assets=None) -> None:
        assets = assets or self.assets
        if assets is None or not comp.sprite or not comp.visible:
            return
        world = comp.transform.world_position
        position = Vec3(world.x, world.y, comp.transform.world_z)
        size = comp.world_size(assets)
        scale = comp.transform.world_scale
        size = Vec2(size.x * abs(scale.x), size.y * abs(scale.y))
        pixmap = assets.texture(comp.sprite)
        if pixmap.isNull():
            return
        tint = comp.color
        pivot = comp.pivot
        corners = self._billboard_quad(position, size, comp.transform.world_rotation, pivot)
        if corners is None:
            return
        projected = self.camera.project(position)
        depth = projected[2] if projected is not None else 1.0
        pixmap = self._flipped(pixmap, comp.flip_x, comp.flip_y)
        self._submit(depth, int(getattr(comp, "sorting_layer", 0)),
                     lambda painter, p=pixmap, c=corners, t=tint,
                     w=pixmap.width(), h=pixmap.height(),
                     o=1.0, s=not comp.pixel_art, f=self.camera.fog_factor(depth):
                     self._texture_quad(p, c, w, h, t, o, s, f))

    # -- shapes --------------------------------------------------------------
    def draw_shape_component(self, comp) -> None:
        if not comp.visible:
            return
        world = comp.transform.world_position
        center = Vec3(world.x, world.y, comp.transform.world_z)
        scale = comp.transform.world_scale
        rotation = comp.transform.world_rotation
        axis_x, axis_y = self._billboard_axes(rotation)
        layer = int(getattr(comp, "sorting_layer", 0))
        projected = self.camera.project(center)
        if projected is None:
            return
        depth = projected[2]
        color = comp.color

        def point(x: float, y: float) -> Vec3:
            return center + axis_x * (x * abs(scale.x)) + axis_y * (-y * abs(scale.y))

        if comp.shape == "circle":
            radius = abs(comp.radius)
            segments = 30
            corners = [point(math.cos(math.tau * i / segments) * radius,
                             math.sin(math.tau * i / segments) * radius)
                       for i in range(segments)]
            projected_poly = self._project_polygon(corners)
            if projected_poly is None:
                return
            screen, poly_depth = projected_poly
            self._submit(poly_depth, layer,
                         lambda painter, s=screen, c=color:
                         self._paint_shape(painter, s, c, True, 1.0))
            return

        if comp.shape == "line":
            start = self.camera.project(point(-comp.size.x * 0.5, 0.0))
            end = self.camera.project(point(comp.size.x * 0.5, 0.0))
            if start is None or end is None:
                return
            line = (QPointF(start[0], start[1]), QPointF(end[0], end[1]))
            self._submit(depth, layer,
                         lambda painter, l=line, c=color:
                         self._paint_line(painter, l, c))

        if comp.shape == "rectangle":
            points = [point(-comp.size.x * 0.5, -comp.size.y * 0.5),
                      point(comp.size.x * 0.5, -comp.size.y * 0.5),
                      point(comp.size.x * 0.5, comp.size.y * 0.5),
                      point(-comp.size.x * 0.5, comp.size.y * 0.5)]
        elif comp.shape == "polygon":
            points = [point(item.x, item.y) for item in comp.points]
        else:
            return
        projected_poly = self._project_polygon(points)
        if projected_poly is None:
            return
        screen, poly_depth = projected_poly
        self._submit(poly_depth, layer,
                     lambda painter, s=screen, c=color, f=comp.filled:
                     self._paint_shape(painter, s, c, f, comp.line_width))

    def _paint_shape(self, painter: QPainter, screen, color: Color, filled: bool,
                     line_width: float) -> None:
        if len(screen) < 2:
            return
        painter.save()
        painter.setBrush(QBrush(_qcolor(color)) if filled else Qt.NoBrush)
        if filled:
            painter.setPen(Qt.NoPen)
        else:
            pen = QPen(_qcolor(color))
            pen.setWidthF(max(0.8, line_width * 0.5))
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
        painter.drawPolygon(QPolygonF(screen))
        painter.restore()
        self.draw_calls += 1

    def _paint_line(self, painter: QPainter, line, color: Color) -> None:
        pen = QPen(_qcolor(color))
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.RoundCap)
        painter.save()
        painter.setPen(pen)
        painter.drawLine(line[0], line[1])
        painter.restore()
        self.draw_calls += 1

    # -- text ----------------------------------------------------------------
    def draw_text(self, text: str, screen_position: Vec2, size_px: float,
                  color: Color = None, font: str = "", align: str = "center",
                  width_px: float = 0.0, bold: bool = False, italic: bool = False,
                  line_spacing: float = 1.15, rotation: float = 0.0,
                  opacity: float = 1.0) -> None:
        """Draw text immediately, in screen space (used by the editor overlay)."""
        painter = self.painter
        if painter is None or not text:
            return
        self._paint_text(painter, text, screen_position, size_px, color or Color.white(),
                         font, align, width_px, bold, italic, line_spacing, rotation,
                         opacity)

    def _paint_text(self, painter: QPainter, text: str, screen_position: Vec2,
                    size_px: float, color: Color, font: str, align: str,
                    width_px: float, bold: bool, italic: bool,
                    line_spacing: float, rotation: float, opacity: float) -> None:
        layout = layout_text(text, font, max(4.0, float(size_px)), bold, italic,
                             float(width_px) or None, align, line_spacing)
        painter.save()
        painter.translate(screen_position.x, screen_position.y)
        if rotation:
            painter.rotate(rotation)
        painter.setOpacity(clamp(color.a * opacity, 0.0, 1.0))
        baseline = -layout.height / 2.0 + layout.ascent
        brush = QBrush(_qcolor(color))
        for path in layout.lines:
            painter.save()
            painter.translate(0.0, baseline)
            painter.fillPath(path, brush)
            painter.restore()
        painter.restore()
        self.draw_calls += 1

    def draw_text_component(self, comp: TextRenderer) -> None:
        if not comp.visible:
            return
        world = comp.transform.world_position
        projected = self.camera.project(
            Vec3(world.x, world.y, comp.transform.world_z))
        if projected is None:
            return
        screen_x, screen_y, depth = projected
        ppu = self.camera.pixels_per_unit(depth)
        scale = abs(comp.transform.world_scale.y)
        size = comp.size * scale * ppu / PIXELS_PER_UNIT
        width = comp.width * ppu / PIXELS_PER_UNIT
        self._submit(int(getattr(comp, "sorting_layer", 0)), 0,
                     lambda painter: self._paint_text(
                         painter, comp.text, Vec2(screen_x, screen_y), size,
                         comp.color, comp.font, comp.align, width, comp.bold,
                         comp.italic, comp.line_spacing,
                         comp.transform.world_rotation, 1.0))

    # -- tilemap -------------------------------------------------------------
    def draw_tilemap(self, comp: Tilemap, assets=None) -> None:
        assets = assets or self.assets
        if assets is None or not comp.tileset or not comp.data or not comp.visible:
            return
        pixmap = assets.texture(comp.tileset)
        if pixmap.isNull():
            return
        columns = comp.columns
        rows = comp.rows
        if columns <= 0 or rows <= 0:
            return
        matrix = comp.transform.world_matrix()
        z = comp.transform.world_z
        width_units = columns * comp.tile_width / PIXELS_PER_UNIT
        height_units = rows * comp.tile_height / PIXELS_PER_UNIT
        corners_units = [Vec2(0, 0), Vec2(width_units, 0),
                         Vec2(width_units, height_units), Vec2(0, height_units)]
        screen_corners = []
        depths = []
        for corner in corners_units:
            world = mat_apply(matrix, corner)
            projected = self.camera.project(Vec3(world.x, world.y, z))
            if projected is None:
                return  # crosses the near plane; skip rather than smear
            screen_corners.append(QPointF(projected[0], projected[1]))
            depths.append(projected[2])
        grid_w = width_units * PIXELS_PER_UNIT
        grid_h = height_units * PIXELS_PER_UNIT
        source = QPolygonF([QPointF(0, 0), QPointF(grid_w, 0),
                            QPointF(grid_w, grid_h), QPointF(0, grid_h)])
        transform = quad_transform(source, QPolygonF(screen_corners))
        if transform is None:
            return
        columns_in_tileset = comp.tileset_columns(assets)

        def paint(painter: QPainter) -> None:
            painter.save()
            painter.setTransform(transform, True)
            painter.setClipRect(QRectF(0, 0, grid_w, grid_h))
            painter.setRenderHint(QPainter.SmoothPixmapTransform, not comp.pixel_art)
            painter.setOpacity(clamp(comp.color.a, 0.0, 1.0))
            for row in range(rows):
                line = comp.data[row] if row < len(comp.data) else []
                for col in range(min(columns, len(line))):
                    tile = int(line[col])
                    if tile <= 0:
                        continue
                    index = tile - 1
                    sx = (index % columns_in_tileset) * comp.tile_width
                    sy = (index // columns_in_tileset) * comp.tile_height
                    if (sx + comp.tile_width > pixmap.width() or
                            sy + comp.tile_height > pixmap.height()):
                        continue
                    painter.drawPixmap(
                        QRectF(col * comp.tile_width, row * comp.tile_height,
                               comp.tile_width, comp.tile_height),
                        pixmap,
                        QRectF(sx, sy, comp.tile_width, comp.tile_height),
                    )
            painter.restore()
            self.draw_calls += 1

        self._submit(sum(depths) / len(depths), int(getattr(comp, "sorting_layer", 0)),
                     paint)

    # -- particles -----------------------------------------------------------
    def draw_particles(self, emitter: ParticleEmitter, assets=None) -> None:
        assets = assets or self.assets
        if not emitter.particles:
            return
        matrix = emitter.transform.world_matrix()
        base_z = emitter.transform.world_z
        layer = int(getattr(emitter, "sorting_layer", 0))
        for particle in emitter.particles:
            local = particle.position
            if emitter.local_space:
                world = mat_apply(matrix, local)
                position = Vec3(world.x, world.y, base_z)
            else:
                position = Vec3(local.x, local.y, base_z)
            projected = self.camera.project(position)
            if projected is None:
                continue
            screen_x, screen_y, depth = projected
            ppu = self.camera.pixels_per_unit(depth)
            world_size = emitter.particle_size(particle) / PIXELS_PER_UNIT
            size_px = world_size * ppu
            if size_px < 0.6:
                continue
            color = emitter.particle_color(particle)
            if emitter.texture and assets is not None:
                pixmap = assets.texture(emitter.texture)
                if not pixmap.isNull():
                    corners = self._billboard_quad(
                        position, Vec2(world_size, world_size), particle.rotation,
                        Vec2(0.5, 0.5))
                    if corners is None:
                        continue
                    self._submit(depth, layer,
                                 lambda painter, p=pixmap, c=corners, t=color,
                                 w=pixmap.width(), h=pixmap.height(),
                                 f=self.camera.fog_factor(depth):
                                 self._texture_quad(p, c, w, h, t, 1.0, False, f))
                    continue
            self._submit(depth, layer,
                         lambda painter, x=screen_x, y=screen_y, r=size_px * 0.5,
                         c=color: self._paint_particle(painter, x, y, r, c))

    def _paint_particle(self, painter: QPainter, x: float, y: float, radius: float,
                        color: Color) -> None:
        if radius < 0.4:
            return
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(_qcolor(color)))
        painter.drawEllipse(QPointF(x, y), radius, radius)
        painter.restore()
        self.draw_calls += 1
