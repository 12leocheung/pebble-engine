"""Minimal 3D math for Pebble's perspective camera.

Only what the renderer needs: a small :class:`Vec3` and angle helpers.  The
engine keeps its 2D conventions (+X right, +Y down, clockwise degrees), so a
3D scene is the familiar XY plane with **+Z going into the screen**: z = 0 is
the plane a 2D game lives on, and larger z sits further from the camera.
"""

from __future__ import annotations

import math
from typing import Iterator

__all__ = ["Vec3"]


class Vec3:
    """A three-component vector with the handful of operations we need."""

    __slots__ = ("x", "y", "z")

    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0):
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    # -- construction ---------------------------------------------------------
    @staticmethod
    def zero() -> "Vec3":
        return Vec3(0.0, 0.0, 0.0)

    @classmethod
    def from_any(cls, value, default: "Vec3 | None" = None) -> "Vec3":
        if isinstance(value, Vec3):
            return value.copy()
        if isinstance(value, (int, float)):
            return cls(float(value), float(value), float(value))
        if isinstance(value, (tuple, list)):
            if len(value) >= 3:
                return cls(value[0], value[1], value[2])
            if len(value) == 2:
                return cls(value[0], value[1], 0.0)
        return default.copy() if default is not None else cls()

    # -- python protocol ------------------------------------------------------
    def __iter__(self) -> Iterator[float]:
        yield self.x
        yield self.y
        yield self.z

    def __len__(self) -> int:
        return 3

    def __getitem__(self, index: int) -> float:
        return (self.x, self.y, self.z)[index]

    def __add__(self, other: "Vec3") -> "Vec3":
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other: "Vec3") -> "Vec3":
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, other) -> "Vec3":
        if isinstance(other, Vec3):
            return Vec3(self.x * other.x, self.y * other.y, self.z * other.z)
        return Vec3(self.x * other, self.y * other, self.z * other)

    __rmul__ = __mul__

    def __truediv__(self, other: float) -> "Vec3":
        if other == 0:
            return Vec3()
        return Vec3(self.x / other, self.y / other, self.z / other)

    def __neg__(self) -> "Vec3":
        return Vec3(-self.x, -self.y, -self.z)

    def __eq__(self, other) -> bool:
        if not isinstance(other, Vec3):
            return NotImplemented
        return (self.x, self.y, self.z) == (other.x, other.y, other.z)

    def __hash__(self) -> int:
        return hash((self.x, self.y, self.z))

    def __repr__(self) -> str:
        return f"Vec3({self.x:g}, {self.y:g}, {self.z:g})"

    # -- math -----------------------------------------------------------------
    def copy(self) -> "Vec3":
        return Vec3(self.x, self.y, self.z)

    def to_tuple(self) -> tuple:
        return (self.x, self.y, self.z)

    def dot(self, other: "Vec3") -> float:
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other: "Vec3") -> "Vec3":
        return Vec3(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def length(self) -> float:
        return math.sqrt(self.length_squared())

    def length_squared(self) -> float:
        return self.x * self.x + self.y * self.y + self.z * self.z

    def normalized(self) -> "Vec3":
        length = self.length()
        if length < 1e-9:
            return Vec3()
        return Vec3(self.x / length, self.y / length, self.z / length)

    def with_z(self, z: float) -> "Vec3":
        return Vec3(self.x, self.y, z)
