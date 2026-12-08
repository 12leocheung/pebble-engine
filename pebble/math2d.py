"""Pebble math primitives.

Pure-python 2D math with no Qt dependency so the engine core can be tested
headlessly.  Angles are in degrees everywhere (matching the editor UI), and
the world uses screen-like axes: +X right, +Y down, positive rotation
clockwise.
"""

from __future__ import annotations

import math
from typing import Iterable, Iterator, List, Sequence

__all__ = [
    "Vec2", "Color", "Rect", "EPSILON", "clamp", "lerp", "inv_lerp",
    "move_towards", "smoothstep", "deg_to_rad", "rad_to_deg",
    "wrap_angle", "angle_delta", "approx", "sign",
    "mat_identity", "mat_from_trs", "mat_mult", "mat_apply",
    "mat_apply_vector", "mat_inverse", "mat_decompose",
]

EPSILON = 1e-9


def approx(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) <= tol


def clamp(value: float, low: float, high: float) -> float:
    if value < low:
        return low
    if value > high:
        return high
    return value


def sign(value: float) -> float:
    if value > 0:
        return 1.0
    if value < 0:
        return -1.0
    return 0.0


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def inv_lerp(a: float, b: float, value: float) -> float:
    if abs(b - a) < EPSILON:
        return 0.0
    return (value - a) / (b - a)


def smoothstep(edge0: float, edge1: float, value: float) -> float:
    t = clamp(inv_lerp(edge0, edge1, value), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def move_towards(current: float, target: float, max_delta: float) -> float:
    if abs(target - current) <= max_delta:
        return target
    return current + sign(target - current) * max_delta


def deg_to_rad(deg: float) -> float:
    return deg * math.pi / 180.0


def rad_to_deg(rad: float) -> float:
    return rad * 180.0 / math.pi


def wrap_angle(deg: float) -> float:
    """Wrap an angle into (-180, 180]."""
    deg = math.fmod(deg + 180.0, 360.0)
    if deg < 0:
        deg += 360.0
    return deg - 180.0


def angle_delta(a: float, b: float) -> float:
    """Shortest signed rotation from a to b in degrees."""
    return wrap_angle(b - a)


class Vec2:
    """A mutable 2D vector.  Operations return new vectors."""

    __slots__ = ("x", "y")

    def __init__(self, x: float = 0.0, y: float = 0.0):
        self.x = float(x)
        self.y = float(y)

    # -- construction helpers -------------------------------------------------
    @staticmethod
    def zero() -> "Vec2":
        return Vec2(0.0, 0.0)

    @staticmethod
    def one() -> "Vec2":
        return Vec2(1.0, 1.0)

    @staticmethod
    def up() -> "Vec2":
        return Vec2(0.0, -1.0)

    @staticmethod
    def down() -> "Vec2":
        return Vec2(0.0, 1.0)

    @staticmethod
    def left() -> "Vec2":
        return Vec2(-1.0, 0.0)

    @staticmethod
    def right() -> "Vec2":
        return Vec2(1.0, 0.0)

    @staticmethod
    def from_angle(deg: float, length: float = 1.0) -> "Vec2":
        rad = deg_to_rad(deg)
        return Vec2(math.cos(rad) * length, math.sin(rad) * length)

    @classmethod
    def from_any(cls, value, default: "Vec2 | None" = None) -> "Vec2":
        if value is None:
            return default.copy() if default is not None else Vec2()
        if isinstance(value, Vec2):
            return value.copy()
        if isinstance(value, (int, float)):
            return Vec2(float(value), float(value))
        if isinstance(value, dict):
            return Vec2(value.get("x", 0.0), value.get("y", 0.0))
        if isinstance(value, (tuple, list)) and len(value) >= 2:
            return Vec2(value[0], value[1])
        raise TypeError(f"Cannot convert {value!r} to Vec2")

    # -- dunder ---------------------------------------------------------------
    def __iter__(self) -> Iterator[float]:
        yield self.x
        yield self.y

    def __len__(self) -> int:
        return 2

    def __getitem__(self, index: int) -> float:
        return (self.x, self.y)[index]

    def __setitem__(self, index: int, value: float) -> None:
        if index == 0:
            self.x = float(value)
        elif index == 1:
            self.y = float(value)
        else:
            raise IndexError(index)

    def __add__(self, other) -> "Vec2":
        if isinstance(other, Vec2):
            return Vec2(self.x + other.x, self.y + other.y)
        return Vec2(self.x + other, self.y + other)

    __radd__ = __add__

    def __sub__(self, other) -> "Vec2":
        if isinstance(other, Vec2):
            return Vec2(self.x - other.x, self.y - other.y)
        return Vec2(self.x - other, self.y - other)

    def __rsub__(self, other) -> "Vec2":
        return Vec2(other - self.x, other - self.y)

    def __mul__(self, other) -> "Vec2":
        if isinstance(other, Vec2):
            return Vec2(self.x * other.x, self.y * other.y)
        return Vec2(self.x * other, self.y * other)

    __rmul__ = __mul__

    def __truediv__(self, other) -> "Vec2":
        if isinstance(other, Vec2):
            return Vec2(self.x / other.x, self.y / other.y)
        return Vec2(self.x / other, self.y / other)

    def __neg__(self) -> "Vec2":
        return Vec2(-self.x, -self.y)

    def __abs__(self) -> "Vec2":
        return Vec2(abs(self.x), abs(self.y))

    def __eq__(self, other) -> bool:
        if isinstance(other, Vec2):
            return approx(self.x, other.x) and approx(self.y, other.y)
        if isinstance(other, (tuple, list)) and len(other) == 2:
            return approx(self.x, float(other[0])) and approx(self.y, float(other[1]))
        return NotImplemented

    def __hash__(self) -> int:
        return hash((round(self.x, 6), round(self.y, 6)))

    def __repr__(self) -> str:
        return f"Vec2({self.x:g}, {self.y:g})"

    def __bool__(self) -> bool:
        return self.length_squared() > EPSILON

    # -- math -----------------------------------------------------------------
    def copy(self) -> "Vec2":
        return Vec2(self.x, self.y)

    def set(self, x: float, y: float) -> "Vec2":
        self.x = float(x)
        self.y = float(y)
        return self

    def to_tuple(self) -> tuple:
        return (self.x, self.y)

    def to_list(self) -> List[float]:
        return [self.x, self.y]

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y}

    def length_squared(self) -> float:
        return self.x * self.x + self.y * self.y

    def length(self) -> float:
        return math.hypot(self.x, self.y)

    def distance_to(self, other: "Vec2") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def normalized(self) -> "Vec2":
        length = self.length()
        if length <= EPSILON:
            return Vec2()
        return Vec2(self.x / length, self.y / length)

    def dot(self, other: "Vec2") -> float:
        return self.x * other.x + self.y * other.y

    def cross(self, other: "Vec2") -> float:
        return self.x * other.y - self.y * other.x

    def lerp(self, other: "Vec2", t: float) -> "Vec2":
        return Vec2(self.x + (other.x - self.x) * t, self.y + (other.y - self.y) * t)

    def rotated(self, degrees: float) -> "Vec2":
        rad = deg_to_rad(degrees)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        return Vec2(self.x * cos_a - self.y * sin_a, self.x * sin_a + self.y * cos_a)

    def angle_deg(self) -> float:
        return rad_to_deg(math.atan2(self.y, self.x))

    def perpendicular(self) -> "Vec2":
        return Vec2(-self.y, self.x)

    def clamped_length(self, max_length: float) -> "Vec2":
        length = self.length()
        if length > max_length and length > EPSILON:
            return Vec2(self.x / length * max_length, self.y / length * max_length)
        return self.copy()

    def scaled(self, factor: float) -> "Vec2":
        return Vec2(self.x * factor, self.y * factor)

    def moved_towards(self, target: "Vec2", max_delta: float) -> "Vec2":
        delta = target - self
        distance = delta.length()
        if distance <= max_delta or distance <= EPSILON:
            return target.copy()
        return self + delta * (max_delta / distance)

    def project(self, onto: "Vec2") -> "Vec2":
        denom = onto.length_squared()
        if denom <= EPSILON:
            return Vec2()
        return onto * (self.dot(onto) / denom)

    def reflect(self, normal: "Vec2") -> "Vec2":
        return self - normal * (2.0 * self.dot(normal))


class Color:
    """RGBA color with float channels in [0, 1]."""

    __slots__ = ("r", "g", "b", "a")

    def __init__(self, r: float = 0.0, g: float = 0.0, b: float = 0.0, a: float = 1.0):
        self.r = clamp(float(r), 0.0, 1.0)
        self.g = clamp(float(g), 0.0, 1.0)
        self.b = clamp(float(b), 0.0, 1.0)
        self.a = clamp(float(a), 0.0, 1.0)

    @staticmethod
    def white(a: float = 1.0) -> "Color":
        return Color(1.0, 1.0, 1.0, a)

    @staticmethod
    def black(a: float = 1.0) -> "Color":
        return Color(0.0, 0.0, 0.0, a)

    @staticmethod
    def clear() -> "Color":
        return Color(0.0, 0.0, 0.0, 0.0)

    @classmethod
    def from_hex(cls, value: str) -> "Color":
        text = str(value).strip()
        if text.startswith("#"):
            text = text[1:]
        if len(text) == 3:
            text = "".join(c * 2 for c in text)
        if len(text) == 6:
            text += "ff"
        if len(text) != 8:
            raise ValueError(f"Invalid color: {value!r}")
        r, g, b, a = (int(text[i:i + 2], 16) for i in (0, 2, 4, 6))
        return cls(r / 255.0, g / 255.0, b / 255.0, a / 255.0)

    @classmethod
    def from_any(cls, value, default: "Color | None" = None) -> "Color":
        if value is None:
            return (default or Color.white()).copy()
        if isinstance(value, Color):
            return value.copy()
        if isinstance(value, str):
            return cls.from_hex(value)
        if isinstance(value, (tuple, list)) and len(value) >= 3:
            alpha = value[3] if len(value) > 3 else 1.0
            return cls(value[0], value[1], value[2], alpha)
        if isinstance(value, dict):
            return cls(value.get("r", 1), value.get("g", 1), value.get("b", 1), value.get("a", 1))
        raise TypeError(f"Cannot convert {value!r} to Color")

    def copy(self) -> "Color":
        return Color(self.r, self.g, self.b, self.a)

    def to_hex(self, include_alpha: bool = True) -> str:
        parts = [int(round(c * 255)) for c in (self.r, self.g, self.b, self.a)]
        text = "#" + "".join(f"{p:02x}" for p in (parts if include_alpha else parts[:3]))
        return text

    def to_tuple(self) -> tuple:
        return (self.r, self.g, self.b, self.a)

    def with_alpha(self, alpha: float) -> "Color":
        return Color(self.r, self.g, self.b, alpha)

    def lerp(self, other: "Color", t: float) -> "Color":
        return Color(
            lerp(self.r, other.r, t),
            lerp(self.g, other.g, t),
            lerp(self.b, other.b, t),
            lerp(self.a, other.a, t),
        )

    def __eq__(self, other) -> bool:
        if isinstance(other, Color):
            return (
                approx(self.r, other.r, 1e-4)
                and approx(self.g, other.g, 1e-4)
                and approx(self.b, other.b, 1e-4)
                and approx(self.a, other.a, 1e-4)
            )
        return NotImplemented

    def __hash__(self) -> int:
        return hash((round(self.r, 4), round(self.g, 4), round(self.b, 4), round(self.a, 4)))

    def __repr__(self) -> str:
        return f"Color{self.to_hex()}"


class Rect:
    """Axis-aligned rectangle (x, y, width, height) in world units."""

    __slots__ = ("x", "y", "w", "h")

    def __init__(self, x: float = 0.0, y: float = 0.0, w: float = 0.0, h: float = 0.0):
        self.x = float(x)
        self.y = float(y)
        self.w = float(w)
        self.h = float(h)

    @staticmethod
    def from_center(center: Vec2, size: Vec2) -> "Rect":
        return Rect(center.x - size.x / 2, center.y - size.y / 2, size.x, size.y)

    @staticmethod
    def from_points(points: Iterable[Vec2]) -> "Rect":
        pts = list(points)
        if not pts:
            return Rect()
        min_x = min(p.x for p in pts)
        max_x = max(p.x for p in pts)
        min_y = min(p.y for p in pts)
        max_y = max(p.y for p in pts)
        return Rect(min_x, min_y, max_x - min_x, max_y - min_y)

    @property
    def left(self) -> float:
        return self.x

    @property
    def top(self) -> float:
        return self.y

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> Vec2:
        return Vec2(self.x + self.w / 2, self.y + self.h / 2)

    @property
    def size(self) -> Vec2:
        return Vec2(self.w, self.h)

    def contains(self, point: Vec2) -> bool:
        return self.left <= point.x <= self.right and self.top <= point.y <= self.bottom

    def overlaps(self, other: "Rect") -> bool:
        return not (
            self.right < other.left
            or other.right < self.left
            or self.bottom < other.top
            or other.bottom < self.top
        )

    def expanded(self, amount: float) -> "Rect":
        return Rect(self.x - amount, self.y - amount, self.w + amount * 2, self.h + amount * 2)

    def union(self, other: "Rect") -> "Rect":
        min_x = min(self.left, other.left)
        min_y = min(self.top, other.top)
        max_x = max(self.right, other.right)
        max_y = max(self.bottom, other.bottom)
        return Rect(min_x, min_y, max_x - min_x, max_y - min_y)

    def to_tuple(self) -> tuple:
        return (self.x, self.y, self.w, self.h)

    def corners(self) -> List[Vec2]:
        return [
            Vec2(self.left, self.top),
            Vec2(self.right, self.top),
            Vec2(self.right, self.bottom),
            Vec2(self.left, self.bottom),
        ]

    def __repr__(self) -> str:
        return f"Rect({self.x:g}, {self.y:g}, {self.w:g}, {self.h:g})"


# ---------------------------------------------------------------------------
# 2D affine matrices (a, b, c, d, tx, ty):
#   x' = a*x + b*y + tx
#   y' = c*x + d*y + ty
# ---------------------------------------------------------------------------

Matrix2D = Sequence[float]


def mat_identity() -> tuple:
    return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_from_trs(position: Vec2, rotation_deg: float, scale: Vec2) -> tuple:
    rad = deg_to_rad(rotation_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    return (
        cos_a * scale.x,
        -sin_a * scale.y,
        sin_a * scale.x,
        cos_a * scale.y,
        position.x,
        position.y,
    )


def mat_mult(parent: Matrix2D, local: Matrix2D) -> tuple:
    """Return parent * local (local applied first)."""
    pa, pb, pc, pd, ptx, pty = parent
    la, lb, lc, ld, ltx, lty = local
    return (
        pa * la + pb * lc,
        pa * lb + pb * ld,
        pc * la + pd * lc,
        pc * lb + pd * ld,
        pa * ltx + pb * lty + ptx,
        pc * ltx + pd * lty + pty,
    )


def mat_apply(matrix: Matrix2D, point: Vec2) -> Vec2:
    a, b, c, d, tx, ty = matrix
    return Vec2(a * point.x + b * point.y + tx, c * point.x + d * point.y + ty)


def mat_apply_vector(matrix: Matrix2D, vector: Vec2) -> Vec2:
    a, b, c, d, _tx, _ty = matrix
    return Vec2(a * vector.x + b * vector.y, c * vector.x + d * vector.y)


def mat_inverse(matrix: Matrix2D) -> tuple:
    a, b, c, d, tx, ty = matrix
    det = a * d - b * c
    if abs(det) < 1e-12:
        return mat_identity()
    inv_det = 1.0 / det
    ia = d * inv_det
    ib = -b * inv_det
    ic = -c * inv_det
    id_ = a * inv_det
    itx = -(ia * tx + ib * ty)
    ity = -(ic * tx + id_ * ty)
    return (ia, ib, ic, id_, itx, ity)


def mat_decompose(matrix: Matrix2D) -> tuple:
    """Return (position, rotation_deg, scale) for a TRS matrix."""
    a, b, c, d, tx, ty = matrix
    scale_x = math.hypot(a, c)
    scale_y = math.hypot(b, d)
    rotation = rad_to_deg(math.atan2(c, a))
    return Vec2(tx, ty), rotation, Vec2(scale_x, scale_y)
