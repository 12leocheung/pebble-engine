"""Impulse-based 2D physics.

Features
--------
* Circle and box colliders (boxes may be rotated).
* Static, kinematic and dynamic rigid bodies with mass, gravity scale,
  friction, restitution, damping and free rotation control.
* Trigger colliders that report overlap without resolving contacts.
* Enter / stay / exit collision events dispatched by :class:`Runtime`.
* Raycasts, point queries and overlap queries.

The solver is a compact sequential-impulse solver with positional correction,
which is more than enough for platformers, top-down games and simulations.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .component_registry import register_component
from .math2d import (
    EPSILON, Rect, Vec2, mat_apply, mat_apply_vector, mat_inverse,
)
from .scene import Component, GameObject, Property

__all__ = [
    "Collider", "BoxCollider", "CircleCollider", "RigidBody",
    "PhysicsWorld", "RaycastHit", "CollisionManifold",
]

STATIC = "static"
DYNAMIC = "dynamic"
KINEMATIC = "kinematic"


# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------

class Collider(Component):
    type_name = "Collider"
    label = "Collider"
    category = "Physics"
    icon = "collider"
    PROPS = [
        Property("offset", "vec2", Vec2(0, 0), "Offset"),
        Property("is_trigger", "bool", False, "Is Trigger",
                 tooltip="Triggers report overlaps but do not block movement"),
        Property("depth", "float", 0.0, "Depth (Z)", min=0.0, step=0.1,
                 tooltip=("Triggers also need to overlap in depth, so you can walk "
                          "around them in 3D.  0 ignores depth.")),
    ]
    shape = "box"

    def __init__(self):
        super().__init__()
        self.offset = Vec2(0, 0)
        self.is_trigger = False
        self.depth = 0.0

    # -- geometry -------------------------------------------------------------
    def world_center(self) -> Vec2:
        return mat_apply(self.transform.world_matrix(), self.offset)

    def world_rotation(self) -> float:
        return self.transform.world_rotation

    def world_scale(self) -> Vec2:
        return self.transform.world_scale

    def half_extents(self) -> Vec2:
        return Vec2(0.5, 0.5)

    def world_radius(self) -> float:
        return 0.5

    def bounds(self) -> Rect:
        center = self.world_center()
        if self.shape == "circle":
            radius = self.world_radius()
            return Rect(center.x - radius, center.y - radius, radius * 2, radius * 2)
        half = self.half_extents()
        return Rect.from_center(center, Vec2(half.x * 2, half.y * 2)).expanded(0.02)

    def world_points(self) -> List[Vec2]:
        """World-space corners for box shapes."""
        center = self.world_center()
        half = self.half_extents()
        angle = self.world_rotation()
        return [
            center + Vec2(-half.x, -half.y).rotated(angle),
            center + Vec2(half.x, -half.y).rotated(angle),
            center + Vec2(half.x, half.y).rotated(angle),
            center + Vec2(-half.x, half.y).rotated(angle),
        ]

    def contains_point(self, point: Vec2) -> bool:
        if self.shape == "circle":
            return point.distance_to(self.world_center()) <= self.world_radius()
        local = (point - self.world_center()).rotated(-self.world_rotation())
        half = self.half_extents()
        return abs(local.x) <= half.x and abs(local.y) <= half.y

    def size_vec(self) -> Vec2:
        if self.shape == "circle":
            r = self.world_radius() * 2
            return Vec2(r, r)
        half = self.half_extents()
        return Vec2(half.x * 2, half.y * 2)

    def __repr__(self) -> str:
        return f"<{self.type_name} {self.shape}>"


@register_component(category="Physics")
class BoxCollider(Collider):
    type_name = "BoxCollider"
    label = "Box Collider"
    icon = "collider"
    category = "Physics"
    shape = "box"
    PROPS = Collider.PROPS + [
        Property("size", "vec2", Vec2(1, 1), "Size", min=0.001, step=0.05),
    ]

    def __init__(self):
        super().__init__()
        self.size = Vec2(1, 1)

    def half_extents(self) -> Vec2:
        scale = self.world_scale()
        return Vec2(abs(self.size.x * scale.x) * 0.5, abs(self.size.y * scale.y) * 0.5)


@register_component(category="Physics")
class CircleCollider(Collider):
    type_name = "CircleCollider"
    label = "Circle Collider"
    icon = "circle_collider"
    category = "Physics"
    shape = "circle"
    PROPS = Collider.PROPS + [
        Property("radius", "float", 0.5, "Radius", min=0.001, step=0.05),
    ]

    def __init__(self):
        super().__init__()
        self.radius = 0.5

    def world_radius(self) -> float:
        scale = self.world_scale()
        return abs(self.radius) * max(abs(scale.x), abs(scale.y))


@register_component(category="Physics")
class RigidBody(Component):
    type_name = "RigidBody"
    label = "Rigid Body"
    icon = "rigidbody"
    category = "Physics"
    PROPS = [
        Property("body_type", "enum", "dynamic", "Body Type",
                 options=["dynamic", "kinematic", "static"]),
        Property("mass", "float", 1.0, "Mass", min=0.001, step=0.1),
        Property("gravity_scale", "float", 1.0, "Gravity Scale", step=0.1),
        Property("velocity", "vec2", Vec2(0, 0), "Velocity", step=0.1),
        Property("angular_velocity", "float", 0.0, "Angular Velocity", step=1.0, suffix="\u00b0/s"),
        Property("friction", "float", 0.4, "Friction", min=0.0, max=1.0, step=0.05),
        Property("restitution", "float", 0.0, "Bounciness", min=0.0, max=1.0, step=0.05),
        Property("linear_damping", "float", 0.0, "Linear Damping", min=0.0, max=20.0, step=0.1),
        Property("angular_damping", "float", 2.0, "Angular Damping", min=0.0, max=20.0, step=0.1),
        Property("freeze_rotation", "bool", False, "Freeze Rotation"),
    ]

    def __init__(self):
        super().__init__()
        self.body_type = "dynamic"
        self.mass = 1.0
        self.gravity_scale = 1.0
        self.velocity = Vec2(0, 0)
        self.angular_velocity = 0.0
        self.friction = 0.4
        self.restitution = 0.0
        self.linear_damping = 0.0
        self.angular_damping = 2.0
        self.freeze_rotation = False
        # Runtime-only
        self.grounded = False
        self.max_speed = 0.0
        self.sleeping = False
        self._sleep_time = 0.0

    @property
    def is_dynamic(self) -> bool:
        return self.body_type == "dynamic"

    @property
    def is_kinematic(self) -> bool:
        return self.body_type == "kinematic"

    def add_force(self, force: Vec2) -> None:
        if self.is_dynamic:
            self.velocity = self.velocity + force * (1.0 / max(self.mass, EPSILON) * 0.016)

    def apply_impulse(self, impulse: Vec2) -> None:
        if self.is_dynamic:
            self.velocity = self.velocity + impulse * (1.0 / max(self.mass, EPSILON))

    def move_by(self, delta: Vec2) -> None:
        if self.game_object is None:
            return
        self.transform.world_position = self.transform.world_position + delta


# ---------------------------------------------------------------------------
# Collision math
# ---------------------------------------------------------------------------

@dataclass
class RaycastHit:
    game_object: GameObject
    collider: Collider
    point: Vec2
    normal: Vec2
    distance: float

    def __repr__(self) -> str:
        return f"<RaycastHit {self.game_object.name} d={self.distance:.2f}>"


@dataclass
class CollisionManifold:
    a: "BodyProxy"
    b: "BodyProxy"
    normal: Vec2          # from a to b
    depth: float
    point: Vec2

    @property
    def is_trigger(self) -> bool:
        return self.a.trigger or self.b.trigger


class BodyProxy:
    """Per-step snapshot of a collider plus its rigid body state."""

    __slots__ = (
        "obj", "collider", "shape", "center", "radius", "half", "angle",
        "inv_mass", "inv_inertia", "velocity", "angular_velocity",
        "friction", "restitution", "trigger", "is_dynamic", "is_kinematic",
        "rigidbody", "mass", "sleeping",
    )

    def __init__(self, collider: Collider, rigidbody: Optional[RigidBody]):
        self.obj = collider.game_object
        self.collider = collider
        self.shape = collider.shape
        self.center = collider.world_center()
        self.radius = collider.world_radius()
        self.half = collider.half_extents()
        self.angle = collider.world_rotation()
        self.trigger = bool(collider.is_trigger)
        self.rigidbody = rigidbody
        self.is_dynamic = bool(rigidbody is not None and rigidbody.body_type == "dynamic")
        self.is_kinematic = bool(rigidbody is not None and rigidbody.body_type == "kinematic")
        self.sleeping = bool(rigidbody is not None and getattr(rigidbody, "sleeping", False))
        mass = max(rigidbody.mass, 0.0001) if rigidbody is not None else 0.0
        self.mass = mass
        if self.is_dynamic:
            self.inv_mass = 1.0 / mass
            inertia = self._inertia(mass)
            self.inv_inertia = 1.0 / inertia if inertia > EPSILON else 0.0
            self.velocity = rigidbody.velocity.copy()
            self.angular_velocity = float(rigidbody.angular_velocity)
            self.friction = float(rigidbody.friction)
            self.restitution = float(rigidbody.restitution)
        else:
            self.inv_mass = 0.0
            self.inv_inertia = 0.0
            self.velocity = rigidbody.velocity.copy() if (rigidbody is not None and self.is_kinematic) else Vec2()
            self.angular_velocity = 0.0
            self.friction = float(rigidbody.friction) if rigidbody is not None else 0.4
            self.restitution = float(rigidbody.restitution) if rigidbody is not None else 0.0

    def _inertia(self, mass: float) -> float:
        if self.shape == "circle":
            return 0.5 * mass * self.radius * self.radius
        width = max(self.half.x * 2, 0.001)
        height = max(self.half.y * 2, 0.001)
        return mass * (width * width + height * height) / 12.0

    def bounds(self) -> Rect:
        if self.shape == "circle":
            return Rect(self.center.x - self.radius, self.center.y - self.radius,
                        self.radius * 2, self.radius * 2)
        points = self.points()
        return Rect.from_points(points)

    def points(self) -> List[Vec2]:
        return [
            self.center + Vec2(-self.half.x, -self.half.y).rotated(self.angle),
            self.center + Vec2(self.half.x, -self.half.y).rotated(self.angle),
            self.center + Vec2(self.half.x, self.half.y).rotated(self.angle),
            self.center + Vec2(-self.half.x, self.half.y).rotated(self.angle),
        ]

    def axes(self) -> List[Vec2]:
        right = Vec2.from_angle(self.angle).normalized()
        down = Vec2.from_angle(self.angle + 90).normalized()
        return [right, down]

    def support(self, direction: Vec2) -> Vec2:
        if self.shape == "circle":
            return self.center + direction.normalized() * self.radius
        best = None
        best_dot = -1e18
        for point in self.points():
            value = point.dot(direction)
            if value > best_dot:
                best_dot = value
                best = point
        return best if best is not None else self.center

    def velocity_at(self, point: Vec2) -> Vec2:
        r = point - self.center
        return self.velocity + Vec2(-r.y, r.x) * self.angular_velocity


def _project(points: List[Vec2], axis: Vec2) -> Tuple[float, float]:
    values = [p.dot(axis) for p in points]
    return min(values), max(values)


def _collide_circle_circle(a: BodyProxy, b: BodyProxy) -> Optional[CollisionManifold]:
    delta = b.center - a.center
    distance = delta.length()
    min_distance = a.radius + b.radius
    if distance >= min_distance:
        return None
    if distance <= EPSILON:
        normal = Vec2(0, -1)
        point = a.center.copy()
    else:
        normal = delta * (1.0 / distance)
        point = a.center + normal * a.radius
    return CollisionManifold(a, b, normal, min_distance - distance, point)


def _collide_circle_box(circle: BodyProxy, box: BodyProxy) -> Optional[CollisionManifold]:
    # Work in box-local space.
    local = (circle.center - box.center).rotated(-box.angle)
    half = box.half
    closest = Vec2(
        max(-half.x, min(local.x, half.x)),
        max(-half.y, min(local.y, half.y)),
    )
    delta = local - closest
    distance_sq = delta.length_squared()
    inside = distance_sq <= EPSILON
    if inside:
        # Circle center is inside the box: push out along the nearest face.
        dx = half.x - abs(local.x)
        dy = half.y - abs(local.y)
        if dx < dy:
            local_normal = Vec2(1.0 if local.x >= 0 else -1.0, 0.0)
            depth = dx + circle.radius
        else:
            local_normal = Vec2(0.0, 1.0 if local.y >= 0 else -1.0)
            depth = dy + circle.radius
        normal = local_normal.rotated(box.angle)
        contact_local = local - local_normal * abs(dx if dx < dy else dy)
        point = box.center + contact_local.rotated(box.angle)
        return CollisionManifold(box, circle, normal, depth, point)

    distance = math.sqrt(distance_sq)
    if distance >= circle.radius:
        return None
    local_normal = delta * (1.0 / distance)
    normal_from_box = local_normal.rotated(box.angle)
    depth = circle.radius - distance
    point_local = closest
    point = box.center + point_local.rotated(box.angle)
    return CollisionManifold(box, circle, normal_from_box, depth, point)


def _box_box_contact_point(a: BodyProxy, b: BodyProxy, normal: Vec2) -> Vec2:
    """A stable contact point for two boxes.

    Using raw support points picks far-away corners, which creates enormous
    fake torque and makes resting boxes jitter or slide through floors.  The
    contact should sit in the middle of the overlapping span along the
    contact tangent, on the surface of A.
    """
    tangent = Vec2(-normal.y, normal.x)
    points_a = a.points()
    points_b = b.points()
    min_a, max_a = _project(points_a, tangent)
    min_b, max_b = _project(points_b, tangent)
    low = max(min_a, min_b)
    high = min(max_a, max_b)
    mid = (low + high) * 0.5
    base = a.support(normal)
    return base + tangent * (mid - base.dot(tangent))


def _collide_box_box(a: BodyProxy, b: BodyProxy) -> Optional[CollisionManifold]:
    axes = a.axes() + b.axes()
    points_a = a.points()
    points_b = b.points()
    best_depth = float("inf")
    best_axis = Vec2(0, -1)
    for axis in axes:
        axis = axis.normalized()
        min_a, max_a = _project(points_a, axis)
        min_b, max_b = _project(points_b, axis)
        overlap = min(max_a, max_b) - max(min_a, min_b)
        if overlap <= 0:
            return None
        if overlap < best_depth:
            best_depth = overlap
            best_axis = axis
    # Ensure the axis points from a to b.
    if (b.center - a.center).dot(best_axis) < 0:
        best_axis = -best_axis
    contact = _box_box_contact_point(a, b, best_axis)
    return CollisionManifold(a, b, best_axis, best_depth, contact)


def collide(a: BodyProxy, b: BodyProxy) -> Optional[CollisionManifold]:
    if a.shape == "circle" and b.shape == "circle":
        return _collide_circle_circle(a, b)
    if a.shape == "box" and b.shape == "circle":
        # _collide_circle_box returns (box, circle) with normal box -> circle.
        return _collide_circle_box(b, a)
    if a.shape == "circle" and b.shape == "box":
        manifold = _collide_circle_box(a, b)
        if manifold is None:
            return None
        # Swap back to (circle, box) and flip the normal so it points a -> b.
        return CollisionManifold(a, b, -manifold.normal, manifold.depth, manifold.point)
    return _collide_box_box(a, b)


def _resolve_manifold(manifold: CollisionManifold, apply_impulse: bool = True,
                      apply_position: bool = True) -> None:
    a, b = manifold.a, manifold.b
    if a.inv_mass + b.inv_mass <= 0:
        return
    normal = manifold.normal
    depth = max(manifold.depth, 0.0)
    if depth <= 0:
        return

    # Positional correction (Baumgarte-style).  Callers re-detect contacts
    # between iterations, so depth is always fresh and corrections converge.
    slop = 0.003
    percent = 0.8
    inv_sum = a.inv_mass + b.inv_mass
    if apply_position:
        correction = max(depth - slop, 0.0) * percent / inv_sum
        if correction > 0:
            a.center = a.center - normal * (correction * a.inv_mass)
            b.center = b.center + normal * (correction * b.inv_mass)

    if not apply_impulse:
        return

    contact = manifold.point
    ra = contact - a.center
    rb = contact - b.center
    vel_a = a.velocity_at(contact)
    vel_b = b.velocity_at(contact)
    relative = vel_b - vel_a
    velocity_along_normal = relative.dot(normal)
    if velocity_along_normal > 0:
        return

    ra_cross_n = ra.cross(normal)
    rb_cross_n = rb.cross(normal)
    denominator = (
        a.inv_mass + b.inv_mass
        + ra_cross_n * ra_cross_n * a.inv_inertia
        + rb_cross_n * rb_cross_n * b.inv_inertia
    )
    if denominator <= EPSILON:
        return

    restitution = max(a.restitution, b.restitution)
    if abs(velocity_along_normal) < 1.2:
        restitution = 0.0  # avoid jitter for resting contacts
    impulse_magnitude = -(1.0 + restitution) * velocity_along_normal / denominator
    impulse = normal * impulse_magnitude

    a.velocity = a.velocity - impulse * a.inv_mass
    b.velocity = b.velocity + impulse * b.inv_mass
    a.angular_velocity -= ra.cross(impulse) * a.inv_inertia
    b.angular_velocity += rb.cross(impulse) * b.inv_inertia

    # Friction.
    relative = b.velocity_at(contact) - a.velocity_at(contact)
    tangent = relative - normal * relative.dot(normal)
    if tangent.length_squared() > EPSILON * EPSILON:
        tangent = tangent.normalized()
        ra_cross_t = ra.cross(tangent)
        rb_cross_t = rb.cross(tangent)
        tangent_denominator = (
            a.inv_mass + b.inv_mass
            + ra_cross_t * ra_cross_t * a.inv_inertia
            + rb_cross_t * rb_cross_t * b.inv_inertia
        )
        if tangent_denominator > EPSILON:
            friction_impulse = -relative.dot(tangent) / tangent_denominator
            mu = math.sqrt(max(a.friction, 0.0) * max(b.friction, 0.0))
            max_friction = abs(impulse_magnitude) * mu
            friction_impulse = max(-max_friction, min(friction_impulse, max_friction))
            friction = tangent * friction_impulse
            a.velocity = a.velocity - friction * a.inv_mass
            b.velocity = b.velocity + friction * b.inv_mass
            a.angular_velocity -= ra.cross(friction) * a.inv_inertia
            b.angular_velocity += rb.cross(friction) * b.inv_inertia

    # Keep kinematic velocity intact; dynamic bodies get the impulse result.
    if not a.is_dynamic:
        a.velocity = Vec2()
        a.angular_velocity = 0.0
    if not b.is_dynamic:
        b.velocity = Vec2()
        b.angular_velocity = 0.0


# ---------------------------------------------------------------------------
# Ray helpers
# ---------------------------------------------------------------------------

def _ray_circle(origin: Vec2, direction: Vec2, center: Vec2, radius: float) -> Optional[float]:
    oc = origin - center
    b = oc.dot(direction)
    c = oc.length_squared() - radius * radius
    discriminant = b * b - c
    if discriminant < 0:
        return None
    sqrt_d = math.sqrt(discriminant)
    t1 = -b - sqrt_d
    t2 = -b + sqrt_d
    if t1 >= 0:
        return t1
    if t2 >= 0:
        return t2
    return None


def _ray_box(origin: Vec2, direction: Vec2, center: Vec2, half: Vec2, angle: float) -> Optional[float]:
    local_origin = (origin - center).rotated(-angle)
    local_dir = direction.rotated(-angle)
    tmin = -1e18
    tmax = 1e18
    for origin_axis, dir_axis, half_axis in (
        (local_origin.x, local_dir.x, half.x),
        (local_origin.y, local_dir.y, half.y),
    ):
        if abs(dir_axis) < 1e-9:
            if abs(origin_axis) > half_axis:
                return None
            continue
        inv = 1.0 / dir_axis
        t1 = (-half_axis - origin_axis) * inv
        t2 = (half_axis - origin_axis) * inv
        if t1 > t2:
            t1, t2 = t2, t1
        tmin = max(tmin, t1)
        tmax = min(tmax, t2)
        if tmin > tmax:
            return None
    if tmax < 0:
        return None
    return tmin if tmin >= 0 else tmax


# ---------------------------------------------------------------------------
# World
# ---------------------------------------------------------------------------

class PhysicsWorld:
    def __init__(self, scene):
        self.scene = scene
        self.gravity = Vec2(0, 980)
        self.iterations = 8
        self.position_iterations = 4
        self.max_substeps = 32
        self.enabled = True
        self.events: List[tuple] = []
        self._contacts: Dict[tuple, tuple] = {}
        self._proxies_by_collider: Dict[str, BodyProxy] = {}
        self.last_step_ms = 0.0

    # -- setup ----------------------------------------------------------------
    def sync_from_scene(self) -> None:
        if self.scene is not None:
            self.gravity = self.scene.gravity.copy()

    def _collect(self) -> List[BodyProxy]:
        proxies: List[BodyProxy] = []
        self._proxies_by_collider.clear()
        if self.scene is None:
            return proxies
        for obj in self.scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            rigidbody = obj.get_component(RigidBody)
            for comp in obj.components:
                if isinstance(comp, Collider) and comp.enabled:
                    proxy = BodyProxy(comp, rigidbody)
                    proxies.append(proxy)
                    self._proxies_by_collider[comp.cid] = proxy
        return proxies

    # -- integration ----------------------------------------------------------
    def _integrate(self, proxies: List[BodyProxy], dt: float) -> None:
        gravity = self.gravity
        for proxy in proxies:
            if not proxy.is_dynamic or proxy.trigger:
                continue
            body = proxy.rigidbody
            if body.sleeping:
                # Wake up if gameplay code changed the body's motion.
                if body.velocity.length() > 0.01 or abs(body.angular_velocity) > 1.0:
                    body.sleeping = False
                    body._sleep_time = 0.0
                else:
                    continue
            body.grounded = False
            acceleration = gravity * body.gravity_scale
            proxy.velocity = proxy.velocity + acceleration * dt
            if body.linear_damping > 0:
                damping = max(0.0, 1.0 - body.linear_damping * dt)
                proxy.velocity = proxy.velocity * damping
            if body.max_speed and proxy.velocity.length() > body.max_speed:
                proxy.velocity = proxy.velocity.clamped_length(body.max_speed)
            if not body.freeze_rotation:
                proxy.angular_velocity *= max(0.0, 1.0 - body.angular_damping * dt)
            else:
                proxy.angular_velocity = 0.0

            transform = proxy.collider.transform
            world_position = transform.world_position + proxy.velocity * dt
            transform.world_position = world_position
            if not body.freeze_rotation and abs(proxy.angular_velocity) > EPSILON:
                transform.world_rotation = transform.world_rotation + proxy.angular_velocity * dt

            proxy.center = proxy.collider.world_center()
            proxy.angle = proxy.collider.world_rotation()

            body.velocity = proxy.velocity
            body.angular_velocity = proxy.angular_velocity

    # -- broadphase -----------------------------------------------------------
    @staticmethod
    def _pairs(proxies: List[BodyProxy]) -> List[Tuple[BodyProxy, BodyProxy]]:
        if len(proxies) < 2:
            return []

        def active(proxy: BodyProxy) -> bool:
            if proxy.is_dynamic:
                return not proxy.sleeping
            if proxy.is_kinematic:
                return proxy.velocity.length() > 0.001
            return False

        if len(proxies) < 2:
            return []
        if not any(active(p) or p.trigger for p in proxies):
            return []

        if len(proxies) <= 12:
            pairs = []
            for index, a in enumerate(proxies):
                rect_a = a.bounds()
                for b in proxies[index + 1:]:
                    if a.obj is b.obj:
                        continue
                    if not active(a) and not active(b) and not (a.trigger or b.trigger):
                        continue
                    if rect_a.overlaps(b.bounds()) and PhysicsWorld._depth_overlap(a, b):
                        pairs.append((a, b))
            return pairs

        cell_size = 2.0
        grid: Dict[Tuple[int, int], List[BodyProxy]] = {}
        bounds = {}
        for proxy in proxies:
            rect = proxy.bounds()
            bounds[id(proxy)] = rect
            min_x = int(math.floor(rect.left / cell_size))
            max_x = int(math.floor(rect.right / cell_size))
            min_y = int(math.floor(rect.top / cell_size))
            max_y = int(math.floor(rect.bottom / cell_size))
            # Guard against huge colliders flooding the grid.
            if (max_x - min_x) * (max_y - min_y) > 4096:
                min_x = max_x = int(math.floor(rect.center.x / cell_size))
                min_y = max_y = int(math.floor(rect.center.y / cell_size))
            for cx in range(min_x, max_x + 1):
                for cy in range(min_y, max_y + 1):
                    grid.setdefault((cx, cy), []).append(proxy)

        seen = set()
        pairs = []
        for bucket in grid.values():
            for i, a in enumerate(bucket):
                for b in bucket[i + 1:]:
                    key = (a.collider.cid, b.collider.cid)
                    if a.collider.cid == b.collider.cid or key in seen:
                        continue
                    if a.obj is b.obj:
                        continue
                    if not active(a) and not active(b) and not (a.trigger or b.trigger):
                        continue
                    seen.add(key)
                    if (bounds[id(a)].overlaps(bounds[id(b)])
                            and PhysicsWorld._depth_overlap(a, b)):
                        pairs.append((a, b))
        return pairs

    @staticmethod
    def _pair_key(a: BodyProxy, b: BodyProxy) -> tuple:
        first, second = sorted([a.collider.cid, b.collider.cid])
        return (first, second)

    # -- step -----------------------------------------------------------------
    def _substep_count(self, proxies: List[BodyProxy], dt: float) -> int:
        """Adaptive substepping prevents fast bodies tunnelling through thin
        geometry.  We allow at most half a body's smallest dimension of travel
        per substep."""
        count = 1
        for proxy in proxies:
            if not proxy.is_dynamic:
                continue
            size = proxy.radius * 2.0 if proxy.shape == "circle" else max(
                0.05, min(proxy.half.x, proxy.half.y) * 2.0
            )
            speed = proxy.velocity.length() + abs(proxy.angular_velocity) * max(
                proxy.half.x, proxy.half.y, proxy.radius
            )
            travel = speed * dt
            limit = max(0.02, size * 0.4)
            if travel > limit:
                count = max(count, int(math.ceil(travel / limit)))
        return max(1, min(count, self.max_substeps))

    def step(self, dt: float) -> List[tuple]:
        if not self.enabled or dt <= 0:
            return []
        import time

        started = time.perf_counter()
        self.events = []
        proxies = self._collect()
        substeps = self._substep_count(proxies, dt)
        sub_dt = dt / substeps
        touched: Dict[tuple, CollisionManifold] = {}

        for _step_index in range(substeps):
            self._integrate(proxies, sub_dt)
            substep_contacts: Dict[tuple, CollisionManifold] = {}
            solved: set = set()
            candidate_pairs = self._pairs(proxies)
            for _iteration in range(max(1, self.iterations)):
                manifolds: List[CollisionManifold] = []
                for a, b in candidate_pairs:
                    manifold = collide(a, b)
                    if manifold is not None:
                        manifolds.append(manifold)
                        substep_contacts[self._pair_key(a, b)] = manifold
                if not manifolds:
                    break
                # Resolve the lowest contacts first so stacks settle instead of
                # pushing each other back into the floor.
                manifolds.sort(key=lambda m: -(m.a.center.y + m.b.center.y))
                for manifold in manifolds:
                    if manifold.is_trigger:
                        continue
                    for sleeper, mover in ((manifold.a, manifold.b), (manifold.b, manifold.a)):
                        if sleeper.sleeping and sleeper.rigidbody is not None:
                            if (mover.is_dynamic and not mover.sleeping) or mover.is_kinematic:
                                sleeper.sleeping = False
                                sleeper.rigidbody.sleeping = False
                                sleeper.rigidbody._sleep_time = 0.0
                    key = self._pair_key(manifold.a, manifold.b)
                    apply_impulse = key not in solved
                    solved.add(key)
                    _resolve_manifold(manifold, apply_impulse=apply_impulse)
            # Extra position-only passes tighten stacks without paying for
            # full impulse iterations.  This is what keeps crates from
            # visibly sinking into each other.
            for _position_pass in range(max(0, self.position_iterations)):
                corrected = False
                for a, b in candidate_pairs:
                    manifold = collide(a, b)
                    if manifold is not None and not manifold.is_trigger:
                        _resolve_manifold(manifold, apply_impulse=False)
                        corrected = True
                if not corrected:
                    break
            self._writeback(proxies)
            touched.update(substep_contacts)

        self._emit_events(list(touched.values()))
        self._update_sleep(proxies, dt)
        self.last_step_ms = (time.perf_counter() - started) * 1000.0
        return self.events

    def _writeback(self, proxies: List[BodyProxy]) -> None:
        # Every dynamic proxy may have been moved by positional correction,
        # including ones whose contact became separated during the iteration
        # (in which case their last correction still has to reach the scene).
        for proxy in proxies:
            if not proxy.is_dynamic or proxy.sleeping:
                continue
            proxy.collider.transform.world_position = proxy.center
            proxy.collider.transform.world_rotation = proxy.angle
            if proxy.rigidbody is not None:
                proxy.rigidbody.velocity = proxy.velocity
                proxy.rigidbody.angular_velocity = proxy.angular_velocity

    def _update_sleep(self, proxies: List[BodyProxy], dt: float) -> None:
        for proxy in proxies:
            if not proxy.is_dynamic:
                continue
            body = proxy.rigidbody
            if body is None or body.sleeping:
                continue
            speed = proxy.velocity.length()
            if speed < 0.12 and abs(proxy.angular_velocity) < 3.0 and body.grounded:
                body._sleep_time = getattr(body, "_sleep_time", 0.0) + dt
                if body._sleep_time > 0.8:
                    body.sleeping = True
                    proxy.velocity = Vec2()
                    proxy.angular_velocity = 0.0
                    body.velocity = Vec2()
                    body.angular_velocity = 0.0
            else:
                body._sleep_time = 0.0

    def _emit_events(self, manifolds: List[CollisionManifold]) -> None:
        current: Dict[tuple, CollisionManifold] = {}
        for manifold in manifolds:
            # Physics is 2D, so a trigger that does not overlap in depth is not
            # an overlap at all: it is skipped before enter/stay/exit are built.
            if manifold.is_trigger and not self._depth_overlap(manifold.a, manifold.b):
                continue
            key = self._pair_key(manifold.a, manifold.b)
            current[key] = manifold

        previous = self._contacts
        for key, manifold in current.items():
            a, b = manifold.a, manifold.b
            # Order the manifold normal so it is consistent with a/b objects.
            normal = manifold.normal
            point = manifold.point
            kind = "trigger" if manifold.is_trigger else "collision"
            if key in previous:
                self.events.append((f"{kind}_stay", a.obj, b.obj, normal, point))
            else:
                self.events.append((f"{kind}_enter", a.obj, b.obj, normal, point))
            if not manifold.is_trigger:
                # Normal points a -> b.  A dynamic `a` with a downward normal
                # is standing on `b`; a dynamic `b` with an upward normal is
                # standing on `a`.
                if a.is_dynamic and a.rigidbody is not None and normal.y > 0.55:
                    a.rigidbody.grounded = True
                if b.is_dynamic and b.rigidbody is not None and normal.y < -0.55:
                    b.rigidbody.grounded = True
        for key, (obj_a, obj_b, _normal, is_trigger) in previous.items():
            if key not in current:
                kind = "trigger" if is_trigger else "collision"
                self.events.append((f"{kind}_exit", obj_a, obj_b, Vec2(), Vec2()))

        self._contacts = {
            key: (m.a.obj, m.b.obj, m.normal, m.is_trigger) for key, m in current.items()
        }

    @staticmethod
    def _depth_overlap(a: BodyProxy, b: BodyProxy) -> bool:
        """Whether two colliders share depth (a depth of 0 ignores Z entirely)."""
        depth_a = float(getattr(a.collider, "depth", 0.0) or 0.0)
        depth_b = float(getattr(b.collider, "depth", 0.0) or 0.0)
        if depth_a <= 0.0 or depth_b <= 0.0:
            return True
        gap = a.obj.transform.world_z - b.obj.transform.world_z
        return abs(gap) <= (depth_a + depth_b) * 0.5

    # -- queries --------------------------------------------------------------
    def raycast(self, origin: Vec2, direction: Vec2, max_distance: float = 1000.0,
                include_triggers: bool = False, ignore: Optional[GameObject] = None) -> Optional[RaycastHit]:
        direction = direction.normalized()
        if direction.length_squared() <= EPSILON:
            return None
        best_hit: Optional[RaycastHit] = None
        for proxy in self._collect():
            if proxy.obj is ignore:
                continue
            if proxy.trigger and not include_triggers:
                continue
            if proxy.shape == "circle":
                distance = _ray_circle(origin, direction, proxy.center, proxy.radius)
                normal = (origin + direction * (distance or 0) - proxy.center).normalized() if distance is not None else Vec2()
            else:
                distance = _ray_box(origin, direction, proxy.center, proxy.half, proxy.angle)
                if distance is not None:
                    point = origin + direction * distance
                    local = (point - proxy.center).rotated(-proxy.angle)
                    if abs(abs(local.x) - proxy.half.x) >= abs(abs(local.y) - proxy.half.y):
                        normal = Vec2(1 if local.x > 0 else -1, 0).rotated(proxy.angle)
                    else:
                        normal = Vec2(0, 1 if local.y > 0 else -1).rotated(proxy.angle)
                else:
                    normal = Vec2()
            if distance is None or distance < 0 or distance > max_distance:
                continue
            if best_hit is None or distance < best_hit.distance:
                best_hit = RaycastHit(
                    proxy.obj, proxy.collider,
                    origin + direction * distance, normal, distance,
                )
        return best_hit

    def raycast_all(self, origin: Vec2, direction: Vec2, max_distance: float = 1000.0,
                    include_triggers: bool = False) -> List[RaycastHit]:
        hits: List[RaycastHit] = []
        for proxy in self._collect():
            if proxy.trigger and not include_triggers:
                continue
            if proxy.shape == "circle":
                distance = _ray_circle(origin, direction.normalized(), proxy.center, proxy.radius)
                normal = Vec2()
            else:
                distance = _ray_box(origin, direction.normalized(), proxy.center, proxy.half, proxy.angle)
                normal = Vec2()
            if distance is not None and 0 <= distance <= max_distance:
                hits.append(RaycastHit(proxy.obj, proxy.collider,
                                       origin + direction.normalized() * distance,
                                       normal, distance))
        return sorted(hits, key=lambda h: h.distance)

    def overlap_circle(self, center: Vec2, radius: float) -> List[GameObject]:
        found: List[GameObject] = []
        temp = BodyProxy.__new__(BodyProxy)
        for proxy in self._collect():
            if proxy.shape == "circle":
                if center.distance_to(proxy.center) <= radius + proxy.radius:
                    found.append(proxy.obj)
            else:
                # Reuse circle-box test with a synthetic circle proxy.
                temp.shape = "circle"
                temp.center = center
                temp.radius = radius
                temp.half = Vec2()
                temp.angle = 0.0
                temp.collider = proxy.collider
                temp.obj = proxy.obj
                if _collide_circle_box(temp, proxy) is not None:
                    found.append(proxy.obj)
        return found

    def collider_at(self, point: Vec2) -> Optional[GameObject]:
        for proxy in self._collect():
            if proxy.shape == "circle":
                if point.distance_to(proxy.center) <= proxy.radius:
                    return proxy.obj
            else:
                local = (point - proxy.center).rotated(-proxy.angle)
                if abs(local.x) <= proxy.half.x and abs(local.y) <= proxy.half.y:
                    return proxy.obj
        return None
