"""Python gameplay scripting.

User scripts live in ``scripts/*.py`` and subclass :class:`Behaviour`::

    from pebble import Behaviour, Vec2

    class Player(Behaviour):
        properties = {"speed": 320.0, "jump_force": 420.0}

        def start(self):
            self.body = self.get_component(RigidBody)

        def update(self, dt):
            move = input.axis("a", "d")
            self.body.velocity.x = move * self.values["speed"]

``properties`` declared on the class appear automatically in the Inspector.
Scripts reload automatically when their file changes.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import traceback
from typing import Any, Dict, Optional

from .math2d import Color, Vec2

__all__ = ["Behaviour", "load_script_class", "peek_script_class", "key_names"]

_SCRIPT_CACHE: Dict[str, tuple] = {}


class _InputProxy:
    """``input`` global handed to scripts."""

    def __init__(self, runtime):
        self._runtime = runtime

    @property
    def _input(self):
        return self._runtime.input if self._runtime else None

    def key(self, name: str) -> bool:
        return bool(self._input and self._input.key(name))

    get_key = key

    def key_down(self, name: str) -> bool:
        return bool(self._input and self._input.key_down(name))

    get_key_down = key_down

    def key_up(self, name: str) -> bool:
        return bool(self._input and self._input.key_up(name))

    def axis(self, negative: str = "a", positive: str = "d") -> float:
        return self._input.axis(negative, positive) if self._input else 0.0

    def axis2d(self, left="a", right="d", up="w", down="s") -> Vec2:
        return self._input.axis2d(left, right, up, down) if self._input else Vec2()

    @property
    def mouse_position(self) -> Vec2:
        return self._input.mouse_position.copy() if self._input else Vec2()

    @property
    def mouse_world_position(self) -> Vec2:
        return self._input.mouse_world_position.copy() if self._input else Vec2()

    def mouse_button(self, button: int = 0) -> bool:
        return bool(self._input and self._input.mouse_button(button))

    def mouse_button_down(self, button: int = 0) -> bool:
        return bool(self._input and self._input.mouse_button_down(button))

    @property
    def mouse_delta(self) -> Vec2:
        return self._input.mouse_delta.copy() if self._input else Vec2()

    def lock_mouse(self, locked: bool = True) -> None:
        """Capture the pointer so mouse look never stops at a screen edge."""
        if self._input is not None:
            self._input.lock_mouse(locked)

    def unlock_mouse(self) -> None:
        if self._input is not None:
            self._input.unlock_mouse()

    @property
    def mouse_locked(self) -> bool:
        return bool(self._input and self._input.mouse_locked)


def key_names() -> list:
    return [
        "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m",
        "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
        "space", "left", "right", "up", "down", "enter", "esc", "shift",
        "ctrl", "alt", "tab", "backspace", "delete", "f1", "f2", "f3",
        "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    ]


class Behaviour:
    """Base class for Python gameplay scripts."""

    properties: Dict[str, Any] = {}

    def __init__(self):
        self.game_object = None
        self.component = None
        self.runtime = None
        self.scene = None
        self.values: Dict[str, Any] = {}
        self.enabled = True

    # -- convenience ----------------------------------------------------------
    @property
    def transform(self):
        return self.game_object.transform if self.game_object else None

    @property
    def position(self) -> Vec2:
        return self.transform.world_position.copy() if self.transform else Vec2()

    @position.setter
    def position(self, value: Vec2) -> None:
        if self.transform:
            self.transform.world_position = value

    @property
    def input(self) -> _InputProxy:
        return _InputProxy(self.runtime)

    @property
    def time(self):
        return self.runtime.time if self.runtime else None

    @property
    def audio(self):
        return self.runtime.audio if self.runtime else None

    @property
    def assets(self):
        return self.runtime.assets if self.runtime else None

    def get_component(self, cls):
        return self.game_object.get_component(cls) if self.game_object else None

    def get_components(self, cls):
        return self.game_object.get_components(cls) if self.game_object else []

    def find(self, name: str):
        return self.scene.find(name) if self.scene else None

    def find_with_tag(self, tag: str):
        return self.scene.find_with_tag(tag) if self.scene else None

    def find_objects_with_tag(self, tag: str):
        return self.scene.find_all_with_tag(tag) if self.scene else []

    def log(self, *args) -> None:
        message = " ".join(str(a) for a in args)
        if self.runtime:
            self.runtime.log(message)
        else:
            print(message)

    def spawn(self, prefab: str, position: Vec2, parent=None):
        if self.runtime:
            return self.runtime.spawn_prefab(prefab, position, parent)
        return None

    def instantiate(self, game_object):
        if self.runtime:
            return self.runtime.instantiate(game_object)
        return None

    def destroy(self, obj=None) -> None:
        target = obj or self.game_object
        if target is not None:
            target.destroy()

    def play_sound(self, clip: str, volume: float = 1.0) -> None:
        if self.audio:
            self.audio.play(clip, volume)

    def camera(self):
        return self.scene.camera() if self.scene else None

    def screen_to_world(self, point: Vec2) -> Vec2:
        if self.runtime:
            return self.runtime.camera_view.screen_to_world(point, self.runtime.viewport)
        return point

    def world_to_screen(self, point: Vec2) -> Vec2:
        if self.runtime:
            return self.runtime.camera_view.world_to_screen(point, self.runtime.viewport)
        return point

    def raycast(self, origin: Vec2, direction: Vec2, distance: float = 100.0):
        if self.runtime:
            return self.runtime.physics.raycast(origin, direction, distance, ignore=self.game_object)
        return None

    # -- lifecycle (override these) ------------------------------------------
    def start(self) -> None:
        pass

    def update(self, dt: float) -> None:
        pass

    def late_update(self, dt: float) -> None:
        pass

    def on_collision_enter(self, other, normal: Vec2, point: Vec2) -> None:
        pass

    def on_collision_exit(self, other) -> None:
        pass

    def on_trigger_enter(self, other) -> None:
        pass

    def on_trigger_exit(self, other) -> None:
        pass

    def on_ui_click(self) -> None:
        pass

    def on_destroy(self) -> None:
        pass

    def __repr__(self) -> str:
        name = self.game_object.name if self.game_object else "?"
        return f"<{type(self).__name__} on {name}>"


def _project_root(project_dir: str) -> str:
    if project_dir and os.path.isdir(project_dir):
        return os.path.abspath(project_dir)
    return os.getcwd()


def _script_path(rel_path: str, project_dir: str = "") -> str:
    if os.path.isabs(rel_path):
        return rel_path
    root = _project_root(project_dir)
    return os.path.join(root, rel_path.replace("/", os.sep))


def _module_globals(runtime=None) -> dict:
    from . import physics as physics_module
    from .math3d import Vec3

    return {
        "Behaviour": Behaviour,
        "Vec2": Vec2,
        "Vec3": Vec3,
        "Color": Color,
        "RigidBody": physics_module.RigidBody,
        "BoxCollider": physics_module.BoxCollider,
        "CircleCollider": physics_module.CircleCollider,
        "Collider": physics_module.Collider,
        "math": __import__("math"),
        "random": __import__("random"),
    }


def load_script_class(rel_path: str, project_dir: str = "", force: bool = False):
    """Load (and cache) the Behaviour subclass defined in a script file."""
    if not rel_path:
        return None
    path = _script_path(rel_path, project_dir)
    if not os.path.exists(path):
        return None
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    cached = _SCRIPT_CACHE.get(path)
    if cached is not None and cached[0] == mtime and not force:
        return cached[2]

    from .components import SpriteRenderer, SpriteAnimator, TextRenderer, AudioSource
    from .components import Camera, Tilemap, ParticleEmitter, ShapeRenderer, VisualScript
    from .components import ScriptComponent
    from .ui import Canvas, UIPanel, UIImage, UIText, UIButton

    module_name = f"pebble_user_{abs(hash(path)) & 0xFFFFFFFF:x}_{int(mtime)}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    game_globals = _module_globals()
    game_globals.update({
        "SpriteRenderer": SpriteRenderer,
        "SpriteAnimator": SpriteAnimator,
        "TextRenderer": TextRenderer,
        "AudioSource": AudioSource,
        "Camera": Camera,
        "Tilemap": Tilemap,
        "ParticleEmitter": ParticleEmitter,
        "ShapeRenderer": ShapeRenderer,
        "VisualScript": VisualScript,
        "ScriptComponent": ScriptComponent,
        "Canvas": Canvas,
        "UIPanel": UIPanel,
        "UIImage": UIImage,
        "UIText": UIText,
        "UIButton": UIButton,
    })
    module.__dict__.update(game_globals)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        traceback.print_exc()
        return None

    candidates = [
        value for value in vars(module).values()
        if isinstance(value, type) and issubclass(value, Behaviour)
        and value is not Behaviour and value.__module__ == module_name
    ]
    if not candidates:
        return None
    stem = os.path.splitext(os.path.basename(path))[0]
    chosen = None
    for candidate in candidates:
        if candidate.__name__.lower() == stem.lower():
            chosen = candidate
            break
    if chosen is None:
        chosen = candidates[0]
    _SCRIPT_CACHE[path] = (mtime, module, chosen)
    return chosen


def peek_script_class(rel_path: str, project_dir: str = ""):
    return load_script_class(rel_path, project_dir)


def clear_script_cache() -> None:
    _SCRIPT_CACHE.clear()
