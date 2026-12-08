"""Perspective (3D) rendering for Pebble.

Scenes carry a ``render_mode``.  In ``"2d"`` mode everything uses the
orthographic renderer in :mod:`pebble.render2d`.  In ``"3d"`` mode the same
components are drawn through a perspective camera:

* objects keep their normal XY position and add ``position_z`` (depth),
* sprites are flat cards in the XY plane: their four corners are projected, so
  a pitched camera sees them recede and skew like a sprite standing inside a
  diorama (with pitch and yaw at 0 the result is pixel-identical to 2D),
* shapes and tilemaps use the same projected-quad maths, while text and
  particles are camera-facing billboards (labels and particles stay readable),
* items are drawn far-to-near, with ``sorting_layer`` still available for
  forced overlays.

Physics remains 2D on the XY plane; Z is a rendering/depth axis.
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QPainter, QPen, QPixmap, QPolygonF,
                           QRadialGradient, QTransform)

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
    """Draws scene components in screen space through a :class:`Camera3D`."""

    def __init__(self, assets=None):
        self.assets = assets
        self.camera = Camera3D()
        self.light = Light3D()
        self.viewport_size = (1280.0, 720.0)
        self.painter: Optional[QPainter] = None
        self.draw_calls = 0
        self._flip_cache = {}

    # -- frame ---------------------------------------------------------------
    def begin(self, painter: QPainter, viewport_size: Sequence[float],
              camera: Camera3D, clear: bool = True) -> None:
        self.painter = painter
        self.viewport_size = (float(viewport_size[0]), float(viewport_size[1]))
        self.camera = camera
        self.draw_calls = 0
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if clear:
            painter.fillRect(QRectF(0, 0, self.viewport_size[0], self.viewport_size[1]),
                             _qcolor(camera.background))

    def end(self) -> None:
        if self.painter is not None:
            self.painter.restore()
        self.painter = None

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

    def _project_polygon(self, points: Sequence[Vec3]) -> Optional[List[QPointF]]:
        """Project a world-space polygon, clipping it against the near plane.

        Cards are skipped when a corner crosses the near plane because a quad
        homography cannot express the clipped shape; a polygon can simply be
        cut, so meshes stay glued to the screen as the camera moves into them.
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
        result: List[QPointF] = []
        orthographic = camera.projection == "orthographic"
        center = camera.center
        for x, y, depth in clipped:
            if orthographic:
                result.append(QPointF(center.x + x * camera.ortho_scale,
                                      center.y - y * camera.ortho_scale))
            else:
                result.append(QPointF(center.x + x / depth * camera.focal,
                                      center.y - y / depth * camera.focal))
        return result

    # -- meshes --------------------------------------------------------------
    def _mesh_space(self, comp):
        """Shared local space of a mesh: yaw turn, world placement, half extents."""
        transform = comp.transform
        scale = transform.world_scale
        half_w = max(0.005, abs(comp.size.x * scale.x) * 0.5)
        half_h = max(0.005, abs(comp.size.y * scale.y) * 0.5)
        half_d = max(0.005, abs(float(comp.depth))) * 0.5
        yaw = math.radians(float(comp.yaw))
        cos_yaw, sin_yaw = math.cos(yaw), math.sin(yaw)
        matrix = transform.world_matrix()
        base_z = transform.world_z

        def turn(x: float, y: float, z: float) -> Tuple[float, float, float]:
            return (x * cos_yaw + z * sin_yaw, y, -x * sin_yaw + z * cos_yaw)

        def place(x: float, y: float, z: float) -> Vec3:
            world = mat_apply(matrix, Vec2(x, y))
            return Vec3(world.x, world.y, base_z + z)

        return turn, place, half_w, half_h, half_d

    @staticmethod
    def _ring(half_w: float, half_d: float, segments: int) -> List[Tuple[float, float]]:
        return [(half_w * math.cos(math.tau * index / segments),
                 half_d * math.sin(math.tau * index / segments))
                for index in range(segments)]

    def _cylinder_faces(self, comp, turn, place, half_w, half_h, half_d):
        """An upright column: ``segments`` side quads plus a cap at each end.

        The axis runs along Y, so a cylinder stands on the ground like a pillar
        or a barrel.  Width and depth set the ellipse radii, so a square
        footprint is a true round column and a narrow one is an oval.
        """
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
        """A ramp: a triangular prism whose slope climbs towards local -X.

        -X is up and to the left on screen, so the slope faces up and right;
        set yaw 180 to turn a ramp around when a level needs it the other way.
        """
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

    def mesh_faces(self, comp) -> List[Tuple[Vec3, List[Vec3]]]:
        """World-space faces of a :class:`MeshRenderer`, as (normal, corners).

        A box is six quads around the object's origin, a floor is one horizontal
        quad, a cylinder is a ring of side quads plus two caps and a wedge is a
        five-sided ramp.  ``yaw`` turns the mesh around its own vertical axis,
        which is what lets a pitched camera see two sides of the same shape.
        """
        turn, place, half_w, half_h, half_d = self._mesh_space(comp)

        if comp.mesh == "cylinder":
            return self._cylinder_faces(comp, turn, place, half_w, half_h, half_d)

        if comp.mesh == "wedge":
            return self._wedge_faces(turn, place, half_w, half_h, half_d)

        if comp.mesh == "floor":
            corners = [turn(-half_w, 0.0, -half_d), turn(half_w, 0.0, -half_d),
                       turn(half_w, 0.0, half_d), turn(-half_w, 0.0, half_d)]
            return [(Vec3(0.0, -1.0, 0.0), [place(*corner) for corner in corners])]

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
        """World-space contact shadow of a mesh, or ``None`` when it has none.

        The silhouette is projected along the light onto the plane the mesh's
        base sits on, so a tall block smears further than a flat one and the
        shadow always lands on the surface the block stands on rather than
        floating in the air.
        """
        if comp.mesh == "floor" or not getattr(comp, "shadow", True):
            return None
        turn, place, half_w, half_h, half_d = self._mesh_space(comp)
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

    def _draw_shadow(self, comp, points: Sequence[Vec3]) -> None:
        """Fill a soft radial shadow inside the projected silhouette."""
        painter = self.painter
        if painter is None:
            return
        screen = self._project_polygon(points)
        if screen is None or len(screen) < 3:
            return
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
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawPolygon(QPolygonF(screen))
        painter.restore()
        self.draw_calls += 1

    @staticmethod
    def _face_center(corners: Sequence[Vec3]) -> Vec3:
        count = float(len(corners)) or 1.0
        return Vec3(sum(point.x for point in corners) / count,
                    sum(point.y for point in corners) / count,
                    sum(point.z for point in corners) / count)

    def draw_mesh_component(self, comp) -> None:
        """Draw a solid primitive with back-face culling and flat shading."""
        painter = self.painter
        if painter is None:
            return
        silhouette = self.shadow_polygon(comp)
        if silhouette is not None:
            self._draw_shadow(comp, silhouette)
        eye = self.camera.eye
        visible = []
        for normal, corners in self.mesh_faces(comp):
            to_face = self._face_center(corners) - eye
            if normal.dot(to_face) >= -1e-4:
                continue  # facing away from the camera
            visible.append((to_face.length(), normal, corners))
        visible.sort(key=lambda face: -face[0])
        edge = Color(0.04, 0.05, 0.08, comp.color.a)
        for _distance, normal, corners in visible:
            screen = self._project_polygon(corners)
            if screen is None:
                continue
            color = self.light.shade(comp.color, normal) if comp.shaded else comp.color
            polygon = QPolygonF(screen)
            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(_qcolor(color)))
            painter.drawPolygon(polygon)
            if comp.outline:
                pen = QPen(_qcolor(color.lerp(edge, 0.55)))
                pen.setWidthF(1.1)
                pen.setJoinStyle(Qt.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawPolygon(polygon)
            painter.restore()
            self.draw_calls += 1

    # -- sprites -------------------------------------------------------------
    def draw_sprite(
        self,
        sprite: str,
        position: Vec3,
        size: Vec2,
        rotation: float = 0.0,
        color: Color = None,
        flip_x: bool = False,
        flip_y: bool = False,
        pivot: Vec2 = None,
        smoothing: bool = False,
        opacity: float = 1.0,
        billboard: bool = False,
    ) -> None:
        """Draw a sprite as a flat card in world space (or a camera-facing billboard).

        Cards are what make 3D read as 3D: a pitched camera sees them recede and
        skew, exactly like a sprite standing up inside a diorama.  Billboards are
        used for particles, which should always face the viewer.
        """
        painter = self.painter
        if painter is None or not sprite or self.assets is None:
            return
        pixmap = self.assets.texture(sprite)
        if pixmap.isNull():
            return
        tint = color or Color.white()
        pivot = pivot or Vec2(0.5, 0.5)
        if billboard:
            if self._draw_billboard(pixmap, position, size, rotation, tint,
                                    flip_x, flip_y, pivot, smoothing, opacity):
                self.draw_calls += 1
            return
        if self._draw_card(pixmap, position, size, rotation, tint,
                           flip_x, flip_y, pivot, smoothing, opacity):
            self.draw_calls += 1

    def _draw_billboard(self, pixmap: QPixmap, position: Vec3, size: Vec2,
                        rotation: float, color: Color, flip_x: bool, flip_y: bool,
                        pivot: Vec2, smoothing: bool, opacity: float) -> bool:
        painter = self.painter
        projected = self.camera.project(position)
        if painter is None or projected is None:
            return False
        screen_x, screen_y, depth = projected
        ppu = self.camera.pixels_per_unit(depth)
        width = size.x * ppu
        height = size.y * ppu
        if width < 0.6 or height < 0.6:
            return False
        view_w, view_h = self.viewport_size
        if (screen_x + width * 0.5 < -16 or screen_x - width * 0.5 > view_w + 16 or
                screen_y + height * 0.5 < -16 or screen_y - height * 0.5 > view_h + 16):
            return False
        pixmap = self._flipped(pixmap, flip_x, flip_y)
        painter.save()
        painter.translate(screen_x, screen_y)
        if rotation:
            painter.rotate(rotation)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, bool(smoothing))
        painter.setOpacity(clamp(color.a * opacity, 0.0, 1.0))
        rect = QRectF(-width * pivot.x, -height * pivot.y, width, height)
        painter.drawPixmap(rect, pixmap, QRectF(0, 0, pixmap.width(), pixmap.height()))
        if self._is_tinted(color):
            self._paint_tinted(painter, rect, color)
        painter.restore()
        return True

    def _project_card_corners(self, position: Vec3, size: Vec2, rotation: float,
                              pivot: Vec2):
        """Project the four corners of a flat XY card, or ``None`` if unusable."""
        radians = math.radians(rotation)
        cos_a, sin_a = math.cos(radians), math.sin(radians)
        local = (
            Vec2(-size.x * pivot.x, -size.y * pivot.y),
            Vec2(size.x * (1.0 - pivot.x), -size.y * pivot.y),
            Vec2(size.x * (1.0 - pivot.x), size.y * (1.0 - pivot.y)),
            Vec2(-size.x * pivot.x, size.y * (1.0 - pivot.y)),
        )
        corners = []
        for point in local:
            world_x = position.x + point.x * cos_a - point.y * sin_a
            world_y = position.y + point.x * sin_a + point.y * cos_a
            projected = self.camera.project(Vec3(world_x, world_y, position.z))
            if projected is None:
                return None  # crosses the near plane; skip rather than smear
            corners.append(QPointF(projected[0], projected[1]))
        view_w, view_h = self.viewport_size
        xs = [point.x() for point in corners]
        ys = [point.y() for point in corners]
        if (max(xs) < -16 or min(xs) > view_w + 16 or
                max(ys) < -16 or min(ys) > view_h + 16):
            return None
        return corners

    def _card_frame(self, position: Vec3, size: Vec2, rotation: float, pivot: Vec2,
                    source_w: float, source_h: float):
        """Transform mapping a ``source_w x source_h`` rect onto the projected card."""
        if source_w <= 0.01 or source_h <= 0.01:
            return None
        corners = self._project_card_corners(position, size, rotation, pivot)
        if corners is None:
            return None
        source = QPolygonF([QPointF(0, 0), QPointF(source_w, 0),
                            QPointF(source_w, source_h), QPointF(0, source_h)])
        return quad_transform(source, QPolygonF(corners))

    def _draw_card(self, pixmap: QPixmap, position: Vec3, size: Vec2,
                   rotation: float, color: Color, flip_x: bool, flip_y: bool,
                   pivot: Vec2, smoothing: bool, opacity: float) -> bool:
        painter = self.painter
        source_w, source_h = pixmap.width(), pixmap.height()
        frame = self._card_frame(position, size, rotation, pivot, source_w, source_h)
        if painter is None or frame is None:
            return False
        pixmap = self._flipped(pixmap, flip_x, flip_y)
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, bool(smoothing))
        painter.setTransform(frame, True)
        painter.setOpacity(clamp(color.a * opacity, 0.0, 1.0))
        target = QRectF(0, 0, source_w, source_h)
        painter.drawPixmap(target, pixmap, target)
        if self._is_tinted(color):
            self._paint_tinted(painter, target, color)
        painter.restore()
        return True

    def draw_sprite_component(self, comp, assets=None) -> None:
        assets = assets or self.assets
        if assets is None or not comp.sprite:
            return
        world = comp.transform.world_position
        position = Vec3(world.x, world.y, comp.transform.world_z)
        size = comp.world_size(assets)
        scale = comp.transform.world_scale
        size = Vec2(size.x * abs(scale.x), size.y * abs(scale.y))
        rotation = comp.transform.world_rotation
        if getattr(comp, "billboard", False):
            # Edge-on cards vanish when the camera looks along the play plane,
            # which is exactly what a first-person view does, so billboards
            # always turn to face the viewer.
            self.draw_sprite(
                comp.sprite, position, size, rotation, comp.color,
                comp.flip_x, comp.flip_y, comp.pivot,
                smoothing=not comp.pixel_art, billboard=True,
            )
        elif comp.draw_mode == "sliced" and comp.slice_border > 0:
            self._draw_sliced(comp, position, size, rotation)
        elif comp.draw_mode == "tiled":
            self._draw_tiled(comp, position, size, rotation)
        else:
            self.draw_sprite(
                comp.sprite, position, size, rotation, comp.color,
                comp.flip_x, comp.flip_y, comp.pivot,
                smoothing=not comp.pixel_art,
            )

    def _draw_sliced(self, comp, position: Vec3, size: Vec2, rotation: float) -> None:
        painter = self.painter
        assets = self.assets
        if painter is None or assets is None:
            return
        pixmap = assets.texture(comp.sprite)
        if pixmap.isNull():
            return
        source_w, source_h = pixmap.width(), pixmap.height()
        frame = self._card_frame(position, size, rotation, comp.pivot,
                                 source_w, source_h)
        if frame is None:
            return
        border = max(1, min(int(comp.slice_border), source_w // 2, source_h // 2))
        parts = [
            (0, 0, border, border), (border, 0, source_w - border * 2, border),
            (source_w - border, 0, border, border),
            (0, border, border, source_h - border * 2),
            (border, border, source_w - border * 2, source_h - border * 2),
            (source_w - border, border, border, source_h - border * 2),
            (0, source_h - border, border, border),
            (border, source_h - border, source_w - border * 2, border),
            (source_w - border, source_h - border, border, border),
        ]
        painter.save()
        painter.setTransform(frame, True)
        painter.setClipRect(QRectF(0, 0, source_w, source_h))
        painter.setOpacity(clamp(comp.color.a, 0.0, 1.0))
        for x0, y0, w0, h0 in parts:
            if w0 <= 0 or h0 <= 0:
                continue
            painter.drawPixmap(QRectF(x0, y0, w0, h0), pixmap,
                               QRectF(x0, y0, w0, h0))
        painter.restore()
        self.draw_calls += 1

    def _draw_tiled(self, comp, position: Vec3, size: Vec2, rotation: float) -> None:
        painter = self.painter
        assets = self.assets
        if painter is None or assets is None:
            return
        pixmap = assets.texture(comp.sprite)
        if pixmap.isNull():
            return
        # Work in texture pixels so tiles keep their native scale.
        card_w = max(1.0, size.x * PIXELS_PER_UNIT)
        card_h = max(1.0, size.y * PIXELS_PER_UNIT)
        frame = self._card_frame(position, size, rotation, comp.pivot, card_w, card_h)
        if frame is None:
            return
        tile_w = float(pixmap.width())
        tile_h = float(pixmap.height())
        if tile_w < 1 or tile_h < 1:
            return
        painter.save()
        painter.setTransform(frame, True)
        painter.setClipRect(QRectF(0, 0, card_w, card_h))
        painter.setOpacity(clamp(comp.color.a, 0.0, 1.0))
        y = 0.0
        while y < card_h:
            x = 0.0
            while x < card_w:
                painter.drawPixmap(QRectF(x, y, tile_w, tile_h), pixmap,
                                   QRectF(0, 0, tile_w, tile_h))
                x += tile_w
            y += tile_h
        painter.restore()
        self.draw_calls += 1

    # -- shapes --------------------------------------------------------------
    def draw_shape_component(self, comp) -> None:
        painter = self.painter
        if painter is None:
            return
        matrix = comp.transform.world_matrix()
        scale = comp.transform.world_scale
        z = comp.transform.world_z

        def project_local(point: Vec2):
            world = mat_apply(matrix, point)
            return self.camera.project(Vec3(world.x, world.y, z))

        world_center = comp.transform.world_position
        center = self.camera.project(Vec3(world_center.x, world_center.y, z))
        if center is None:
            return
        ppu = self.camera.pixels_per_unit(center[2])
        line_width = max(0.7, comp.line_width * ppu / PIXELS_PER_UNIT)

        if comp.shape == "rectangle":
            size = Vec2(comp.size.x * abs(scale.x), comp.size.y * abs(scale.y))
            corners = [Vec2(-size.x / 2, -size.y / 2), Vec2(size.x / 2, -size.y / 2),
                       Vec2(size.x / 2, size.y / 2), Vec2(-size.x / 2, size.y / 2)]
            points = [project_local(corner) for corner in corners]
            if any(point is None for point in points):
                return
            self._draw_polygon(points, comp.color, comp.filled, line_width)
        elif comp.shape == "circle":
            radius = comp.radius * max(abs(scale.x), abs(scale.y)) * ppu
            self._draw_circle(Vec2(center[0], center[1]), radius, comp.color,
                              comp.filled, line_width)
        elif comp.shape == "line":
            start = project_local(Vec2(-comp.size.x / 2, 0))
            end = project_local(Vec2(comp.size.x / 2, 0))
            if start is None or end is None:
                return
            self._draw_line(Vec2(start[0], start[1]), Vec2(end[0], end[1]),
                            comp.color, line_width)
        elif comp.shape == "polygon":
            points = [project_local(point) for point in comp.points]
            if not points or any(point is None for point in points):
                return
            self._draw_polygon(points, comp.color, comp.filled, line_width)

    def _set_pen_brush(self, color: Color, filled: bool, line_width: float) -> None:
        painter = self.painter
        if painter is None:
            return
        if filled:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(_qcolor(color)))
        else:
            pen = QPen(_qcolor(color))
            pen.setWidthF(max(0.5, line_width))
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)

    def _draw_polygon(self, points: List[tuple], color: Color, filled: bool,
                      line_width: float) -> None:
        painter = self.painter
        if painter is None or len(points) < 2:
            return
        self._set_pen_brush(color, filled, line_width)
        painter.drawPolygon(QPolygonF([QPointF(p[0], p[1]) for p in points]))
        self.draw_calls += 1

    def _draw_circle(self, center: Vec2, radius: float, color: Color, filled: bool,
                     line_width: float) -> None:
        painter = self.painter
        if painter is None or radius < 0.4:
            return
        self._set_pen_brush(color, filled, line_width)
        painter.drawEllipse(QPointF(center.x, center.y), radius, radius)
        self.draw_calls += 1

    def _draw_line(self, start: Vec2, end: Vec2, color: Color, line_width: float) -> None:
        painter = self.painter
        if painter is None:
            return
        pen = QPen(_qcolor(color))
        pen.setWidthF(max(0.5, line_width))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(QPointF(start.x, start.y), QPointF(end.x, end.y))
        self.draw_calls += 1

    # -- text ----------------------------------------------------------------
    def draw_text(
        self,
        text: str,
        screen_position: Vec2,
        size_px: float,
        color: Color = None,
        font: str = "",
        align: str = "center",
        width_px: float = 0.0,
        bold: bool = False,
        italic: bool = False,
        line_spacing: float = 1.15,
        rotation: float = 0.0,
        opacity: float = 1.0,
    ) -> None:
        painter = self.painter
        if painter is None or not text:
            return
        color = color or Color.white()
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
        world = comp.transform.world_position
        projected = self.camera.project(
            Vec3(world.x, world.y, comp.transform.world_z))
        if projected is None:
            return
        screen_x, screen_y, depth = projected
        ppu = self.camera.pixels_per_unit(depth)
        scale = abs(comp.transform.world_scale.y)
        self.draw_text(
            comp.text, Vec2(screen_x, screen_y),
            comp.size * scale * ppu / PIXELS_PER_UNIT, comp.color, comp.font,
            comp.align, comp.width * ppu / PIXELS_PER_UNIT, comp.bold,
            comp.italic, comp.line_spacing, comp.transform.world_rotation,
        )

    # -- tilemap -------------------------------------------------------------
    def draw_tilemap(self, comp: Tilemap, assets=None) -> None:
        painter = self.painter
        assets = assets or self.assets
        if painter is None or assets is None or not comp.tileset or not comp.data:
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
        for corner in corners_units:
            world = mat_apply(matrix, corner)
            projected = self.camera.project(Vec3(world.x, world.y, z))
            if projected is None:
                return  # crosses the near plane; skip rather than smear
            screen_corners.append(QPointF(projected[0], projected[1]))
        grid_w = width_units * PIXELS_PER_UNIT
        grid_h = height_units * PIXELS_PER_UNIT
        source = QPolygonF([QPointF(0, 0), QPointF(grid_w, 0),
                            QPointF(grid_w, grid_h), QPointF(0, grid_h)])
        transform = quad_transform(source, QPolygonF(screen_corners))
        if transform is None:
            return
        columns_in_tileset = comp.tileset_columns(assets)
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
                if sx + comp.tile_width > pixmap.width() or sy + comp.tile_height > pixmap.height():
                    continue
                painter.drawPixmap(
                    QRectF(col * comp.tile_width, row * comp.tile_height,
                           comp.tile_width, comp.tile_height),
                    pixmap,
                    QRectF(sx, sy, comp.tile_width, comp.tile_height),
                )
                self.draw_calls += 1
        painter.restore()

    # -- particles -----------------------------------------------------------
    def draw_particles(self, emitter: ParticleEmitter, assets=None) -> None:
        painter = self.painter
        assets = assets or self.assets
        if painter is None or not emitter.particles:
            return
        matrix = emitter.transform.world_matrix()
        base_z = emitter.transform.world_z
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
            if emitter.texture:
                self.draw_sprite(emitter.texture, position,
                                 Vec2(world_size, world_size),
                                 particle.rotation, color, smoothing=False,
                                 billboard=True)
            else:
                self._draw_circle(Vec2(screen_x, screen_y), size_px * 0.5,
                                  color, True, 1.0)
