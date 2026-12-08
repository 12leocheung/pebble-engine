"""Pebble - a friendly 2D game engine for Python and visual scripting.

Typical game script::

    from pebble import Behaviour, RigidBody, Vec2

    class Player(Behaviour):
        properties = {"speed": 320.0, "jump": 460.0}

        def start(self):
            self.body = self.get_component(RigidBody)

        def update(self, dt):
            self.body.velocity.x = self.input.axis("a", "d") * self.values["speed"]
            if self.input.key_down("space") and self.body.grounded:
                self.body.velocity.y = -self.values["jump"]
"""

from __future__ import annotations

from .constants import ENGINE_NAME, ENGINE_VERSION, PIXELS_PER_UNIT

from .math2d import (
    Color, Rect, Vec2, clamp, lerp, move_towards, wrap_angle, angle_delta,
    mat_apply, mat_inverse, mat_mult, mat_from_trs, mat_decompose,
)
from .math3d import Vec3
from .scene import (
    Component, GameObject, Property, Scene, Transform, encode_value, decode_value,
)
from .component_registry import (
    register_component, component_types, get_component_type, create_component,
)

# Register all built-in component types by importing their modules.
from . import physics
from .physics import (
    BoxCollider, CircleCollider, Collider, PhysicsWorld, RaycastHit, RigidBody,
)
from . import components
from .components import (
    AudioSource, Camera, MeshRenderer, ParticleEmitter, ScriptComponent,
    ShapeRenderer, SpriteAnimator, SpriteRenderer, TextRenderer, Tilemap,
    VisualScript,
)
from . import ui
from .ui import Canvas, UIButton, UIImage, UIPanel, UIText

from . import vscript
from .vscript import GraphRunner, NODE_DEFS, get_node_def
from .scripting import Behaviour
from .assets import AssetDatabase
from .runtime import Runtime, TimeState

__all__ = [
    "ENGINE_NAME", "ENGINE_VERSION", "PIXELS_PER_UNIT",
    "Vec2", "Vec3", "Color", "Rect", "clamp", "lerp", "move_towards", "wrap_angle",
    "angle_delta", "mat_apply", "mat_inverse", "mat_mult", "mat_from_trs",
    "mat_decompose",
    "Scene", "GameObject", "Component", "Transform", "Property",
    "encode_value", "decode_value",
    "register_component", "component_types", "get_component_type", "create_component",
    "RigidBody", "BoxCollider", "CircleCollider", "Collider", "PhysicsWorld",
    "RaycastHit",
    "Camera", "SpriteRenderer", "SpriteAnimator", "TextRenderer",
    "ShapeRenderer", "MeshRenderer", "ParticleEmitter", "Tilemap", "AudioSource",
    "VisualScript", "ScriptComponent",
    "Canvas", "UIPanel", "UIImage", "UIText", "UIButton",
    "GraphRunner", "NODE_DEFS", "get_node_def",
    "Behaviour", "AssetDatabase", "Runtime", "TimeState",
]

__version__ = ENGINE_VERSION
