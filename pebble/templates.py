"""New project templates.

``build(project, template)`` populates a freshly created project.  Templates
ship with generated art/audio so they run immediately and demonstrate the
engine's features: scene graph, sprites, physics, camera follow, Python
scripts, visual scripting, UI canvas, prefabs and 3D mode.
"""

from __future__ import annotations

import os
from typing import Dict, List

from .builtin_art import write_art_pack, write_audio_pack
from .components import (
    AudioSource, Bobbing, Camera, DirectionalLight, MeshRenderer, ParticleEmitter,
    ShapeRenderer, SpriteAnimator, SpriteRenderer, TextRenderer, Tilemap,
    VisualScript, ScriptComponent,
)
from .math2d import Color, Vec2
from .physics import BoxCollider, CircleCollider, RigidBody
from .scene import GameObject, Scene
from .ui import Canvas, UIImage, UIPanel, UIText

__all__ = ["build", "TEMPLATES", "create_coin_graph", "create_hazard_graph",
           "create_goal_graph"]

TEMPLATES = {
    "blank": {
        "name": "Blank 2D",
        "description": "A camera, a background and an empty scene ready for your ideas.",
        "accent": "#5aa9e6",
    },
    "blank3d": {
        "name": "Blank 3D",
        "description": "An empty stage in 3D mode: a sun, a floor and a perspective camera.",
        "accent": "#5aa9e6",
    },
    "platformer": {
        "name": "Platformer",
        "description": "A complete side-scrolling game with coins, hazards, HUD and win flag.",
        "accent": "#7bd88f",
    },
    "depth3d": {
        "name": "2.5D Depth Runner",
        "description": "A playful scene in 3D mode: pitched chase camera, depth layers and orbit controls.",
        "accent": "#a78bfa",
    },
    "world3d": {
        "name": "3D Blocks (Third Person)",
        "description": "A lit level built from solid 3D boxes: real geometry, a directional sun and a chase camera.",
        "accent": "#f0a35e",
    },
    "world3d_fps": {
        "name": "3D Blocks (First Person)",
        "description": "The same lit level seen through the player's eyes: mouse look, crosshair and solid 3D blocks.",
        "accent": "#f0a35e",
    },
}


def _edge(from_node: str, from_port: str, to_node: str, to_port: str) -> dict:
    return {"from": from_node, "from_port": from_port, "to": to_node, "to_port": to_port}


def _graph(nodes: List[dict], edges: List[dict], variables: dict | None = None) -> dict:
    return {
        "format": "pebble.graph/1",
        "nodes": nodes,
        "edges": edges,
        "variables": variables or {},
    }


def create_coin_graph(coin_clip: str = "assets/coin.wav", label: str = "Score: ") -> dict:
    nodes = [
        {"id": "event", "type": "event_trigger_enter", "x": 40, "y": 60,
         "props": {"filter_tag": "Player"}},
        {"id": "change", "type": "var_change", "x": 330, "y": 60,
         "props": {"name": "score", "scope": "global"}},
        {"id": "find", "type": "get_object_by_name", "x": 40, "y": 240,
         "props": {"name": "Score Text"}},
        {"id": "get", "type": "var_get", "x": 40, "y": 340,
         "props": {"name": "score", "scope": "global"}},
        {"id": "label", "type": "value_string", "x": 40, "y": 450,
         "props": {"value": label}},
        {"id": "join", "type": "text_join", "x": 320, "y": 400, "props": {}},
        {"id": "settext", "type": "action_set_text", "x": 610, "y": 60, "props": {}},
        {"id": "sound", "type": "action_play_sound", "x": 610, "y": 210,
         "props": {"clip": coin_clip, "volume": 0.45}},
        {"id": "destroy", "type": "action_destroy", "x": 610, "y": 340, "props": {}},
    ]
    edges = [
        _edge("event", "then", "change", "in"),
        _edge("change", "then", "settext", "in"),
        _edge("settext", "then", "sound", "in"),
        _edge("sound", "then", "destroy", "in"),
        _edge("find", "value", "settext", "target"),
        _edge("get", "value", "join", "b"),
        _edge("label", "value", "join", "a"),
        _edge("join", "result", "settext", "text"),
    ]
    return _graph(nodes, edges, {"score": 0})


def create_hazard_graph(start: Vec2) -> dict:
    nodes = [
        {"id": "event", "type": "event_trigger_enter", "x": 40, "y": 60,
         "props": {"filter_tag": "Player"}},
        {"id": "find", "type": "get_object_by_name", "x": 40, "y": 220,
         "props": {"name": "Player"}},
        {"id": "start", "type": "value_vec2", "x": 40, "y": 360,
         "props": {"x": start.x, "y": start.y}},
        {"id": "zero", "type": "value_vec2", "x": 40, "y": 470,
         "props": {"x": 0.0, "y": 0.0}},
        {"id": "setpos", "type": "action_set_position", "x": 340, "y": 60, "props": {}},
        {"id": "setvel", "type": "action_set_velocity", "x": 600, "y": 60, "props": {}},
        {"id": "sound", "type": "action_play_sound", "x": 600, "y": 240,
         "props": {"clip": "assets/hit.wav", "volume": 0.5}},
    ]
    edges = [
        _edge("event", "then", "setpos", "in"),
        _edge("setpos", "then", "setvel", "in"),
        _edge("setvel", "then", "sound", "in"),
        _edge("find", "value", "setpos", "target"),
        _edge("start", "value", "setpos", "position"),
        _edge("find", "value", "setvel", "target"),
        _edge("zero", "value", "setvel", "velocity"),
    ]
    return _graph(nodes, edges)


def create_goal_graph(win_clip: str = "assets/win.wav") -> dict:
    nodes = [
        {"id": "event", "type": "event_trigger_enter", "x": 40, "y": 60,
         "props": {"filter_tag": "Player"}},
        {"id": "find", "type": "get_object_by_name", "x": 40, "y": 240,
         "props": {"name": "Score Text"}},
        {"id": "label", "type": "value_string", "x": 40, "y": 380,
         "props": {"value": "You Win!  \u2b50"}},
        {"id": "settext", "type": "action_set_text", "x": 340, "y": 60, "props": {}},
        {"id": "sound", "type": "action_play_sound", "x": 620, "y": 60,
         "props": {"clip": win_clip, "volume": 0.6}},
        {"id": "print", "type": "action_print", "x": 620, "y": 200,
         "props": {}},
    ]
    edges = [
        _edge("event", "then", "settext", "in"),
        _edge("settext", "then", "sound", "in"),
        _edge("sound", "then", "print", "in"),
        _edge("find", "value", "settext", "target"),
        _edge("label", "value", "settext", "text"),
    ]
    return _graph(nodes, edges)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sprite(scene: Scene, name: str, texture: str, position: Vec2,
            size_px: Vec2, sorting_layer: int = 0, parent: GameObject = None) -> GameObject:
    obj = scene.create_object(name, parent)
    obj.transform.position = position
    renderer = obj.add_component(SpriteRenderer)
    renderer.sprite = texture
    renderer.size = size_px
    renderer.sorting_layer = sorting_layer
    return obj


def _make_script(project, rel_path: str, source: str) -> str:
    path = project.absolute(rel_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    return rel_path


PLAYER_SCRIPT = '''"""Platformer player controller - edit the values in the Inspector."""

from pebble import Behaviour, RigidBody, SpriteRenderer, Vec2


class Player(Behaviour):
    properties = {
        "speed": 6.5,
        "jump_force": 12.0,
        "max_fall_speed": 26.0,
    }

    def start(self):
        self.body = self.get_component(RigidBody)
        self.sprite = self.get_component(SpriteRenderer)
        self.start_position = self.position.copy()
        self.coyote = 0.0

    def update(self, dt):
        if self.body is None:
            return
        move = self.input.axis("a", "d") or self.input.axis("left", "right")
        self.body.velocity.x = move * self.values["speed"]
        if self.sprite is not None and move != 0:
            self.sprite.flip_x = move < 0

        if self.body.grounded:
            self.coyote = 0.12
        else:
            self.coyote = max(0.0, self.coyote - dt)

        jump_pressed = (self.input.key_down("space") or self.input.key_down("w")
                        or self.input.key_down("up"))
        if jump_pressed and self.coyote > 0:
            self.body.velocity.y = -self.values["jump_force"]
            self.body.sleeping = False
            self.coyote = 0.0
            self.play_sound("assets/jump.wav", 0.45)

        # Short taps make smaller jumps.
        jump_held = self.input.key("space") or self.input.key("w") or self.input.key("up")
        if not jump_held and self.body.velocity.y < -3.0:
            self.body.velocity.y += 32.0 * dt

        if self.body.velocity.y > self.values["max_fall_speed"]:
            self.body.velocity.y = self.values["max_fall_speed"]

        # Squash and stretch.
        target = Vec2(1.0, 1.0) if self.body.grounded else Vec2(0.9, 1.1)
        scale = self.transform.scale
        self.transform.scale = scale.lerp(target, min(1.0, dt * 12.0))

        if self.position.y > 16.0:
            self.respawn()

    def respawn(self):
        self.transform.world_position = self.start_position
        self.body.velocity = Vec2()
        self.body.sleeping = False
        self.play_sound("assets/hit.wav", 0.4)
'''

PARALLAX_SCRIPT = '''"""Parallax background that follows the camera with a configurable factor."""

from pebble import Behaviour, Vec2


class Parallax(Behaviour):
    properties = {"factor": 0.25, "vertical_offset": -0.6, "horizontal_offset": 0.0}

    def start(self):
        self.origin = self.position.copy()

    def late_update(self, dt):
        camera = self.camera()
        if camera is None:
            return
        position = camera.transform.world_position
        self.transform.world_position = Vec2(
            position.x * self.values["factor"] + self.values["horizontal_offset"],
            position.y * self.values["factor"] + self.values["vertical_offset"],
        )
'''

DEPTH_CAMERA_SCRIPT = '''"""Chase camera for the 2.5D scene.

The scene renders in 3D mode, so this camera sits back and tilts down a little
to show depth.  Q / E orbit around the player, and the view eases back to its
rest angle when you let go.
"""

from pebble import Behaviour, Camera


class DepthCamera(Behaviour):
    properties = {
        "orbit_speed": 55.0,
        "max_yaw": 38.0,
        "return_speed": 2.0,
    }

    def start(self):
        self.camera_component = self.get_component(Camera)
        self.home_yaw = (self.camera_component.yaw
                         if self.camera_component is not None else 0.0)

    def update(self, dt):
        if self.camera_component is None:
            return
        orbit = self.input.axis("q", "e")
        limit = self.values["max_yaw"]
        if orbit:
            yaw = self.camera_component.yaw + orbit * self.values["orbit_speed"] * dt
            self.camera_component.yaw = max(-limit, min(limit, yaw))
        else:
            step = min(1.0, dt * self.values["return_speed"])
            self.camera_component.yaw += (self.home_yaw - self.camera_component.yaw) * step
'''


CAMERA_LOOK_SCRIPT = '''"""Mouse look for the 3D templates.

The view captures the mouse, so the pointer never stops at the edge of the
screen: moving the mouse turns the camera and the cursor stays hidden in the
middle.  Esc gives the cursor back, and clicking the game captures it again.
Q / E turn from the keyboard as well.

On a first-person camera this aims your eyes.  On a third-person camera it
orbits around the follow target.
"""

from pebble import Behaviour, Camera, SpriteRenderer


class CameraLook(Behaviour):
    properties = {
        "sensitivity": 0.16,
        "turn_speed": 110.0,
        "min_pitch": -34.0,
        "max_pitch": 34.0,
        "hide_body": True,
        "capture_mouse": True,
    }

    def start(self):
        self.camera_component = self.get_component(Camera)
        if self.camera_component is None:
            return
        self.yaw = self.camera_component.yaw
        self.pitch = self.camera_component.pitch
        if self.values["capture_mouse"]:
            self.input.lock_mouse(True)
        if not self.values["hide_body"]:
            return
        # Your own body would fill the screen from inside your head: hide the
        # Model group (and any sprite, for scenes that still use one).
        body = self.camera_component.target
        if body is None:
            return
        for child in body.children:
            if child.name == "Model":
                child.active = False
        sprite = body.get_component(SpriteRenderer)
        if sprite is not None:
            sprite.visible = False

    def update(self, dt):
        camera = self.camera_component
        if camera is None:
            return
        mouse = self.input.mouse_delta
        self.yaw += mouse.x * self.values["sensitivity"]
        self.pitch += mouse.y * self.values["sensitivity"]
        self.yaw += self.input.axis("q", "e") * self.values["turn_speed"] * dt
        self.pitch = max(self.values["min_pitch"],
                         min(self.values["max_pitch"], self.pitch))
        camera.yaw = self.yaw
        camera.pitch = self.pitch
'''


PLAYER3D_SCRIPT = '''"""Camera-relative controller for the 3D templates.

W / S / Up / Down walk away from and towards the camera, A / D / Left / Right
strafe, and Space jumps.  Turning the camera with the mouse turns where
forward is, so the controls always match what you are looking at.

Physics runs on the XY plane, so depth (Z) is moved here by hand and kept on
the level with ``walk_half_depth``.
"""

import math

from pebble import Behaviour, MeshRenderer, RigidBody, Vec2


class Player3D(Behaviour):
    properties = {
        "speed": 6.5,
        "jump_force": 12.0,
        "max_fall_speed": 26.0,
        "walk_half_depth": 4.0,
        "turn_speed": 540.0,
    }

    def start(self):
        self.body = self.get_component(RigidBody)
        self.model = None
        for child in self.game_object.children:
            if child.name == "Model":
                self.model = child
        # Remember where each part sits, so the whole body can be spun around
        # the vertical axis to any angle instead of only flipped left or right.
        self.parts = []
        self.limbs = {}
        if self.model is not None:
            for child in self.model.children:
                mesh = child.get_component(MeshRenderer)
                self.parts.append((child, child.transform.position.x,
                                   child.transform.position_z, mesh))
                if mesh is not None:
                    self.limbs[child.name] = (child, mesh, float(mesh.roll),
                                              float(mesh.pitch),
                                              child.transform.position.y)
        self.facing = 90.0          # the model is built facing +X, like yaw 90
        self.target_facing = 90.0
        self.model_height = self.model.transform.position.y if self.model is not None else 0.0
        self.stride = 0.0           # walk-cycle phase, in radians
        self.swing = 0.0            # how much of the walk pose is showing, 0..1
        self.start_position = self.position.copy()
        self.coyote = 0.0

    def face(self, angle):
        """Ask the modelled body to turn to ``angle`` (camera yaw degrees)."""
        self.target_facing = angle

    def turn(self, dt):
        """Ease the body round to the heading it is walking towards.

        Turning at a fixed rate instead of snapping means the character sweeps
        through every angle in between, so it never jumps between headings.
        """
        if self.model is None:
            return
        delta = (self.target_facing - self.facing + 180.0) % 360.0 - 180.0
        if abs(delta) < 0.01:
            return
        step = min(abs(delta), self.values.get("turn_speed", 540.0) * dt)
        self.facing = (self.facing + math.copysign(step, delta)) % 360.0
        self.apply_facing()

    def apply_facing(self):
        """Place every part for the current heading, keeping the body rigid."""
        turn = math.radians(self.facing - 90.0)
        cos_turn = math.cos(turn)
        sin_turn = math.sin(turn)
        for child, rest_x, rest_z, mesh in self.parts:
            # Rotate the part's whole offset around the body and turn the part
            # itself by the same angle, so the model stays a rigid object.
            child.transform.position.x = rest_x * cos_turn + rest_z * sin_turn
            child.transform.position_z = -rest_x * sin_turn + rest_z * cos_turn
            if mesh is not None:
                mesh.yaw = self.facing - 90.0

    def animate(self, dt, walking):
        """Swing the arms and legs so walking reads as walking, not sliding.

        Limbs roll about their own forward axis, which swings them front to
        back in the plane the body walks in; opposite limbs get opposite
        phases.  Standing still eases the pose back to the rest stance.
        """
        if not self.limbs:
            return
        target = 1.0 if walking else 0.0
        self.swing += (target - self.swing) * min(1.0, dt * 12.0)
        if walking:
            self.stride += dt * 13.0
        phase = math.sin(self.stride) * self.swing
        swing = {"Arm Left": -34.0, "Arm Right": 34.0,
                 "Leg Left": 26.0, "Leg Right": -26.0}
        for name, (child, mesh, rest_roll, rest_pitch, rest_y) in self.limbs.items():
            amount = swing.get(name)
            if amount is None:
                continue
            mesh.roll = rest_roll + amount * phase
            # A little sway out to the side and a lift on each swing, so the
            # walk reads from behind the character as well as from the side.
            mesh.pitch = rest_pitch + amount * 0.55 * phase
            child.transform.position.y = rest_y + amount * 0.0016 * phase
        if self.model is not None:
            # A shallow bob on every step, so the body has weight.
            self.model.transform.position.y = self.model_height - abs(phase) * 0.045

    def update(self, dt):
        if self.body is None:
            return
        forward = self.input.axis("s", "w") + self.input.axis("down", "up")
        strafe = self.input.axis("a", "d") + self.input.axis("left", "right")
        forward = max(-1.0, min(1.0, forward))
        strafe = max(-1.0, min(1.0, strafe))

        camera = self.camera()
        yaw = math.radians(camera.yaw if camera is not None else 0.0)
        # Yaw 90 looks towards +X and yaw 0 towards +Z; screen right on the
        # play plane is (cos yaw, -sin yaw).
        wish_x = math.sin(yaw) * forward + math.cos(yaw) * strafe
        wish_z = math.cos(yaw) * forward - math.sin(yaw) * strafe
        length = math.hypot(wish_x, wish_z)
        if length > 1.0:
            wish_x /= length
            wish_z /= length

        speed = self.values["speed"]
        self.body.velocity.x = wish_x * speed
        if self.body.velocity.x:
            self.body.sleeping = False
        # Face the way the body is travelling, not the way the camera looks:
        # orbiting the view leaves the character standing as it was, and
        # walking turns it to the direction it actually moves in.
        if length > 0.001:
            self.face(math.degrees(math.atan2(-wish_z, wish_x)) + 90.0)
        self.turn(dt)
        self.animate(dt, length > 0.001 and self.body.grounded)

        if wish_z:
            limit = max(0.0, self.values["walk_half_depth"])
            depth = self.transform.position_z + wish_z * speed * dt
            self.transform.position_z = max(-limit, min(limit, depth))

        if self.body.grounded:
            self.coyote = 0.12
        else:
            self.coyote = max(0.0, self.coyote - dt)

        if self.input.key_down("space") and self.coyote > 0:
            self.body.velocity.y = -self.values["jump_force"]
            self.body.sleeping = False
            self.coyote = 0.0
            self.play_sound("assets/jump.wav", 0.45)

        # Short taps make smaller jumps.
        if not self.input.key("space") and self.body.velocity.y < -3.0:
            self.body.velocity.y += 32.0 * dt

        if self.body.velocity.y > self.values["max_fall_speed"]:
            self.body.velocity.y = self.values["max_fall_speed"]

        target = Vec2(1.0, 1.0) if self.body.grounded else Vec2(0.9, 1.1)
        scale = self.transform.scale
        self.transform.scale = scale.lerp(target, min(1.0, dt * 12.0))

        if self.position.y > 16.0:
            self.respawn()

    def respawn(self):
        self.transform.world_position = self.start_position
        self.transform.position_z = 0.0
        self.body.velocity = Vec2()
        self.body.sleeping = False
        self.play_sound("assets/hit.wav", 0.4)
'''


# ---------------------------------------------------------------------------
# Template builder
# ---------------------------------------------------------------------------

def build(project, template: str = "blank") -> None:
    template = template if template in TEMPLATES else "blank"
    art = write_art_pack(project.assets)
    audio = write_audio_pack(project.assets)
    if template == "platformer":
        _build_platformer(project, art, audio)
    elif template == "blank3d":
        _build_blank3d(project, art)
    elif template == "depth3d":
        _build_depth3d(project, art, audio)
    elif template in ("world3d", "world3d_fps"):
        _build_world3d(project, art, audio, first_person=template == "world3d_fps")
    else:
        _build_blank(project, art)
    project.assets.invalidate()


def _add_camera(scene: Scene, position: Vec2, height: float, target: GameObject = None,
                smoothing: float = 6.0) -> GameObject:
    obj = scene.create_object("Main Camera")
    obj.transform.position = position
    camera = obj.add_component(Camera)
    camera.ortho_height = height
    camera.background = scene.background.copy()
    if target is not None:
        camera.target = target
        camera.follow_smoothing = smoothing
    return obj


def _add_hud(scene: Scene) -> GameObject:
    canvas_obj = scene.create_object("HUD")
    canvas = canvas_obj.add_component(Canvas)
    canvas.reference = Vec2(1280, 720)
    canvas.scale_mode = "fit_height"

    score = scene.create_object("Score Text", canvas_obj)
    text = score.add_component(UIText)
    text.text = "Score: 0"
    text.font_size = 34
    text.anchor = "top_left"
    text.offset = Vec2(30, 24)
    text.size = Vec2(520, 54)
    text.shadow = True
    text.bold = True

    hint = scene.create_object("Hint Text", canvas_obj)
    hint_text = hint.add_component(UIText)
    hint_text.text = "A / D to move     Space to jump"
    hint_text.font_size = 20
    hint_text.color = Color.from_hex("#c9d8ea")
    hint_text.anchor = "bottom_left"
    hint_text.offset = Vec2(30, -22)
    hint_text.size = Vec2(700, 36)
    return canvas_obj


def _build_blank(project, art: Dict[str, str]) -> None:
    scene = Scene("Main")
    scene.background = Color.from_hex("#141a23")
    scene.gravity = Vec2(0, 980)

    background = _sprite(scene, "Background", art["background.png"], Vec2(0, 0),
                         Vec2(2000, 1160), -20)
    background.get_component(SpriteRenderer).pixel_art = False
    camera_obj = scene.create_object("Main Camera")
    camera = camera_obj.add_component(Camera)
    camera.ortho_height = 10.0
    camera.background = scene.background

    title = scene.create_object("Title")
    title.transform.position = Vec2(0, -1.2)
    text = title.add_component(TextRenderer)
    text.text = "Hello, Pebble!"
    text.size = 64
    text.color = Color.from_hex("#eaf2ff")
    text.bold = True

    subtitle = scene.create_object("Subtitle")
    subtitle.transform.position = Vec2(0, -0.2)
    sub = subtitle.add_component(TextRenderer)
    sub.text = "Add objects with the toolbar, or drag art from the Assets panel."
    sub.size = 26
    sub.color = Color.from_hex("#8fa6c4")

    icon = _sprite(scene, "Mascot", art["player.png"], Vec2(0, 0.8), Vec2(96, 96), 1)
    icon.add_component(SpriteAnimator)
    project.save_scene(scene, "scenes/Main.pebblescene")
    project.start_scene = "scenes/Main.pebblescene"


def _build_blank3d(project, art: Dict[str, str]) -> None:
    """An empty stage in 3D mode: a sun, a floor and a perspective camera.

    The 3D counterpart of the blank 2D project - there is no player, no HUD and
    no scripts, just a lit stage to build on.
    """
    scene = Scene("Main")
    scene.background = Color.from_hex("#101823")
    scene.gravity = Vec2(0, 32)
    scene.render_mode = "3d"

    sun = scene.create_object("Sun")
    light = sun.add_component(DirectionalLight)
    light.yaw = -40.0
    light.elevation = 52.0
    light.color = Color.from_hex("#fff2dc")
    light.ambient = 0.45

    floor = scene.create_object("Floor")
    floor.transform.position = Vec2(0, 4.0)
    mesh = floor.add_component(MeshRenderer)
    mesh.size = Vec2(24, 1.0)
    mesh.depth = 10.0
    mesh.color = Color.from_hex("#4f6d8c")
    mesh.sorting_layer = -6
    mesh.shadow = False
    collider = floor.add_component(BoxCollider)
    collider.size = Vec2(24, 1.0)

    mascot = _sprite(scene, "Mascot", art["player.png"], Vec2(0, 3.82),
                     Vec2(64, 64), 2)


    camera_obj = scene.create_object("Main Camera")
    camera_obj.transform.position = Vec2(0, 3.2)
    camera = camera_obj.add_component(Camera)
    camera.background = scene.background.copy()
    camera.projection = "perspective"
    camera.yaw = 90.0
    camera.pitch = 16.0
    camera.distance = 9.0
    camera.field_of_view = 62.0

    project.save_scene(scene, "scenes/Main.pebblescene")
    project.start_scene = "scenes/Main.pebblescene"
    project.gravity = Vec2(0, 32)
    project.viewport = (1280, 720)


def _build_platformer(project, art: Dict[str, str], audio: Dict[str, str]) -> None:
    scene = Scene("Main")
    scene.background = Color.from_hex("#1b2a44")
    scene.gravity = Vec2(0, 32)

    _make_script(project, "scripts/player.py", PLAYER_SCRIPT)
    _make_script(project, "scripts/parallax.py", PARALLAX_SCRIPT)

    background = _sprite(scene, "Background", art["background.png"], Vec2(0, -0.4),
                         Vec2(3400, 1400), -20)
    background_renderer = background.get_component(SpriteRenderer)
    background_renderer.pixel_art = False
    parallax = background.add_component(ScriptComponent)
    parallax.script = "scripts/parallax.py"
    parallax.values = {"factor": 0.22, "vertical_offset": -0.4}

    # Ground: seamless dirt fill plus a separate grass cap so the grass does
    # not repeat down the whole ground body.
    ground = _sprite(scene, "Ground", art["dirt.png"], Vec2(0, 3.6),
                     Vec2(4000, 160), -5)
    ground_renderer = ground.get_component(SpriteRenderer)
    ground_renderer.draw_mode = "tiled"
    ground_collider = ground.add_component(BoxCollider)
    ground_collider.size = Vec2(40, 1.6)
    grass = _sprite(scene, "Grass Top", art["grass_strip.png"], Vec2(0, -0.92),
                    Vec2(4000, 24), -4, ground)
    grass.get_component(SpriteRenderer).draw_mode = "tiled"

    # Platforms
    platform_specs = [
        ("Platform A", Vec2(-2.6, 1.5), Vec2(320, 48)),
        ("Platform B", Vec2(1.4, 0.2), Vec2(260, 48)),
        ("Platform C", Vec2(5.4, 1.2), Vec2(300, 48)),
        ("Platform D", Vec2(-7.4, 0.5), Vec2(220, 48)),
    ]
    for name, position, size in platform_specs:
        platform = _sprite(scene, name, art["platform.png"], position, size, -2)
        collider = platform.add_component(BoxCollider)
        collider.size = Vec2(size.x / 100.0, size.y / 100.0)
        collider.offset = Vec2(0, 0)

    # Player
    player = scene.create_object("Player")
    player.tag = "Player"
    player.transform.position = Vec2(-8.6, 1.4)
    player_sprite = player.add_component(SpriteRenderer)
    player_sprite.sprite = art["player.png"]
    player_sprite.size = Vec2(64, 64)
    player_sprite.sorting_layer = 2
    body_collider = player.add_component(BoxCollider)
    body_collider.size = Vec2(0.52, 0.64)
    body = player.add_component(RigidBody)
    body.freeze_rotation = True
    body.friction = 0.0
    body.restitution = 0.0
    body.mass = 1.0
    script = player.add_component(ScriptComponent)
    script.script = "scripts/player.py"
    script.values = {"speed": 6.5, "jump_force": 12.0, "max_fall_speed": 26.0}

    dust = scene.create_object("Dust", player)
    dust.transform.position = Vec2(0, 0.32)
    emitter = dust.add_component(ParticleEmitter)
    emitter.texture = art["particle.png"]
    emitter.emitting = False
    emitter.rate = 30
    emitter.burst = 0
    emitter.lifetime = 0.6
    emitter.speed = 2.2
    emitter.angle = -90
    emitter.spread = 70
    emitter.gravity = Vec2(0, 3)
    emitter.start_size = 14
    emitter.end_size = 0
    emitter.start_color = Color.from_hex("#bfe9ff")
    emitter.end_color = Color(0.6, 0.8, 1.0, 0.0)
    emitter.max_particles = 80

    camera_obj = _add_camera(scene, Vec2(-8.6, 1.8), 8.5, player, smoothing=5.0)
    camera_obj.transform.position = Vec2(-8.6, 1.8)

    # Coins
    coin_positions = [
        Vec2(-9.6, 2.3), Vec2(-7.6, 2.3), Vec2(-5.4, 2.2),
        Vec2(-2.8, 0.8), Vec2(-1.9, 0.8), Vec2(1.2, -0.6),
        Vec2(2.0, -0.6), Vec2(5.2, 0.5), Vec2(6.0, 0.5),
        Vec2(8.4, 2.2),
    ]
    coin_graph = create_coin_graph(audio["coin.wav"])
    for index, position in enumerate(coin_positions):
        coin = _sprite(scene, f"Coin {index + 1}", art["coin.png"], position, Vec2(32, 32), 3)
        coin.tag = "Coin"
        collider = coin.add_component(CircleCollider)
        collider.radius = 0.2
        collider.is_trigger = True
        script_comp = coin.add_component(VisualScript)
        script_comp.graph = _deep_copy(coin_graph)
        bobbing = coin.add_component(Bobbing)
        bobbing.amplitude = 0.09
        bobbing.speed = 2.4 + index * 0.13
        bobbing.phase = index * 0.7

    # Hazards
    hazard_graph = create_hazard_graph(Vec2(-8.6, 1.4))
    for index, position in enumerate((Vec2(3.4, 2.66), Vec2(-4.2, 2.66))):
        spike = _sprite(scene, f"Spikes {index + 1}", art["spike.png"], position, Vec2(64, 32), 1)
        spike.tag = "Hazard"
        collider = spike.add_component(BoxCollider)
        collider.size = Vec2(0.6, 0.26)
        collider.is_trigger = True
        script_comp = spike.add_component(VisualScript)
        script_comp.graph = _deep_copy(hazard_graph)

    # Goal flag
    goal = _sprite(scene, "Goal", art["flag.png"], Vec2(9.8, 2.1), Vec2(48, 72), 1)
    goal.tag = "Goal"
    goal_collider = goal.add_component(BoxCollider)
    goal_collider.size = Vec2(0.5, 0.7)
    goal_collider.is_trigger = True
    goal_script = goal.add_component(VisualScript)
    goal_script.graph = create_goal_graph(audio["win.wav"])

    # Ambient stars / fireflies (visual polish)
    ambient = scene.create_object("Fireflies")
    ambient.transform.position = Vec2(-4, -1)
    ambient_emitter = ambient.add_component(ParticleEmitter)
    ambient_emitter.texture = art["particle.png"]
    ambient_emitter.rate = 8
    ambient_emitter.lifetime = 4.0
    ambient_emitter.lifetime_variance = 0.4
    ambient_emitter.speed = 0.35
    ambient_emitter.speed_variance = 0.3
    ambient_emitter.angle = -90
    ambient_emitter.spread = 360
    ambient_emitter.gravity = Vec2(0, -0.2)
    ambient_emitter.start_size = 7
    ambient_emitter.end_size = 2
    ambient_emitter.start_color = Color.from_hex("#ffe9a8")
    ambient_emitter.end_color = Color(1.0, 0.9, 0.6, 0.0)
    ambient_emitter.max_particles = 90
    ambient_emitter.sorting_layer = -4

    _add_hud(scene)

    project.save_scene(scene, "scenes/Main.pebblescene")
    project.start_scene = "scenes/Main.pebblescene"
    project.gravity = Vec2(0, 32)
    project.viewport = (1280, 720)


def _add_depth_hud(scene: Scene) -> GameObject:
    canvas_obj = scene.create_object("HUD")
    canvas = canvas_obj.add_component(Canvas)
    canvas.reference = Vec2(1280, 720)
    canvas.scale_mode = "fit_height"

    score = scene.create_object("Score Text", canvas_obj)
    text = score.add_component(UIText)
    text.text = "Coins: 0"
    text.font_size = 34
    text.anchor = "top_left"
    text.offset = Vec2(30, 24)
    text.size = Vec2(520, 54)
    text.shadow = True
    text.bold = True

    hint = scene.create_object("Hint Text", canvas_obj)
    hint_text = hint.add_component(UIText)
    hint_text.text = "A / D  move      Space  jump      Q / E  orbit the view"
    hint_text.font_size = 20
    hint_text.color = Color.from_hex("#b8c7dd")
    hint_text.anchor = "bottom_left"
    hint_text.offset = Vec2(30, -22)
    hint_text.size = Vec2(820, 36)
    return canvas_obj


def _build_depth3d(project, art: Dict[str, str], audio: Dict[str, str]) -> None:
    """A side-scrolling 2.5D demo: 3D mode, a pitched chase camera and depth layers.

    Gameplay stays on the Z 0 plane so physics and collisions keep working; the
    scenery behind and in front uses Z to give the flat scene real depth.
    """
    scene = Scene("Main")
    scene.background = Color.from_hex("#081120")
    scene.gravity = Vec2(0, 32)
    scene.render_mode = "3d"

    _make_script(project, "scripts/player.py", PLAYER_SCRIPT)
    _make_script(project, "scripts/parallax.py", PARALLAX_SCRIPT)
    _make_script(project, "scripts/depth_camera.py", DEPTH_CAMERA_SCRIPT)

    scenery = scene.create_object("Scenery")
    level = scene.create_object("Level")
    pickups = scene.create_object("Pickups")
    hazards = scene.create_object("Hazards")

    # -- depth scenery --------------------------------------------------------
    # A sky group that follows the camera with a little parallax, holding the
    # moon and clouds far behind the level.
    sky = scene.create_object("Sky")
    sky_script = sky.add_component(ScriptComponent)
    sky_script.script = "scripts/parallax.py"
    sky_script.values = {"factor": 0.85, "vertical_offset": 0.0, "horizontal_offset": 2.0}

    moon = scene.create_object("Moon", sky)
    moon.transform.position = Vec2(0.5, -4.4)
    moon.transform.position_z = 9.2
    moon_shape = moon.add_component(ShapeRenderer)
    moon_shape.shape = "circle"
    moon_shape.radius = 1.4
    moon_shape.color = Color.from_hex("#e9eefc")
    moon_shape.sorting_layer = -38

    # A skyline of flat blocks, each a little further away, so orbiting the
    # camera shows real parallax instead of a flat backdrop.
    blocks = [
        (-15.0, 5.2, 5.0, 4.4, "#1c3350"),
        (-9.0, 4.4, 3.4, 3.2, "#22405e"),
        (-2.0, 5.8, 6.0, 5.0, "#182b44"),
        (4.0, 4.0, 4.2, 3.6, "#24486a"),
        (11.0, 5.0, 5.4, 4.6, "#1d3550"),
        (18.0, 4.2, 4.0, 3.4, "#234464"),
        (24.0, 5.8, 7.0, 5.2, "#172940"),
    ]
    for index, (x, z, width, height, shade) in enumerate(blocks):
        block = scene.create_object(f"Building {index + 1}", scenery)
        block.transform.position = Vec2(x, 4.4 - height * 0.5)
        block.transform.position_z = z
        shape = block.add_component(ShapeRenderer)
        shape.shape = "rectangle"
        shape.size = Vec2(width, height)
        shape.filled = True
        shape.color = Color.from_hex(shade)
        shape.sorting_layer = -20 - index

    # Floating islands drifting behind the level.
    for name, position, size, depth in (
        ("Island Near", Vec2(-1.6, -2.7), Vec2(500, 125), 3.0),
        ("Island Far", Vec2(7.6, -1.8), Vec2(560, 140), 3.8),
    ):
        island = _sprite(scene, name, art["platform.png"], position, size, -12, scenery)
        island.transform.position_z = depth

    # -- ground plane (Z 0, where the physics lives) -------------------------
    ground = _sprite(scene, "Ground", art["dirt.png"], Vec2(6, 3.6),
                     Vec2(4400, 160), -5, level)
    ground_renderer = ground.get_component(SpriteRenderer)
    ground_renderer.draw_mode = "tiled"
    ground_collider = ground.add_component(BoxCollider)
    ground_collider.size = Vec2(44, 1.6)
    grass = _sprite(scene, "Grass Top", art["grass_strip.png"], Vec2(0, -0.92),
                    Vec2(4400, 24), -4, ground)
    grass.get_component(SpriteRenderer).draw_mode = "tiled"
    grass.transform.position_z = -0.05

    platform_specs = [
        ("Ledge A", Vec2(-2.6, 1.5), Vec2(320, 48)),
        ("Ledge B", Vec2(1.4, 0.2), Vec2(260, 48)),
        ("Ledge C", Vec2(5.4, 1.2), Vec2(300, 48)),
        ("Ledge D", Vec2(9.0, 1.5), Vec2(240, 48)),
    ]
    for name, position, size in platform_specs:
        platform = _sprite(scene, name, art["platform.png"], position, size, -2, level)
        collider = platform.add_component(BoxCollider)
        collider.size = Vec2(size.x / 100.0, size.y / 100.0)

    # -- player ---------------------------------------------------------------
    player = scene.create_object("Player")
    player.tag = "Player"
    player.transform.position = Vec2(-10, 1.4)
    player_sprite = player.add_component(SpriteRenderer)
    player_sprite.sprite = art["player.png"]
    player_sprite.size = Vec2(64, 64)
    player_sprite.sorting_layer = 2
    body_collider = player.add_component(BoxCollider)
    body_collider.size = Vec2(0.52, 0.64)
    body = player.add_component(RigidBody)
    body.freeze_rotation = True
    body.friction = 0.0
    body.restitution = 0.0
    body.mass = 1.0
    script = player.add_component(ScriptComponent)
    script.script = "scripts/player.py"
    script.values = {"speed": 6.5, "jump_force": 12.0, "max_fall_speed": 26.0}

    dust = scene.create_object("Dust", player)
    dust.transform.position = Vec2(0, 0.32)
    emitter = dust.add_component(ParticleEmitter)
    emitter.texture = art["particle.png"]
    emitter.emitting = False
    emitter.rate = 30
    emitter.burst = 0
    emitter.lifetime = 0.6
    emitter.speed = 2.2
    emitter.angle = -90
    emitter.spread = 70
    emitter.gravity = Vec2(0, 3)
    emitter.start_size = 14
    emitter.end_size = 0
    emitter.start_color = Color.from_hex("#bfe9ff")
    emitter.end_color = Color(0.6, 0.8, 1.0, 0.0)
    emitter.max_particles = 80

    # -- camera ---------------------------------------------------------------
    camera_obj = scene.create_object("Main Camera")
    camera_obj.transform.position = Vec2(-8.5, 1.9)
    camera = camera_obj.add_component(Camera)
    camera.ortho_height = 9.5
    camera.background = scene.background
    camera.projection = "perspective"
    camera.field_of_view = 55.0
    camera.distance = 11.0
    camera.yaw = 0.0
    camera.pitch = 22.0
    camera.target = player
    camera.target_offset = Vec2(1.6, 0.0)
    camera.follow_smoothing = 5.0
    # Keeping Y fixed keeps the horizon steady while the player jumps.
    camera.follow_y = False
    camera_script = camera_obj.add_component(ScriptComponent)
    camera_script.script = "scripts/depth_camera.py"
    camera_script.values = {"orbit_speed": 55.0, "max_yaw": 38.0, "return_speed": 2.0}

    # -- pickups, hazards and goal --------------------------------------------
    coin_positions = [
        Vec2(-9.4, 2.3), Vec2(-7.4, 2.3), Vec2(-5.4, 2.25),
        Vec2(-2.8, 0.8), Vec2(-1.9, 0.8), Vec2(1.2, -0.6),
        Vec2(2.0, -0.6), Vec2(5.2, 0.5), Vec2(6.0, 0.5),
        Vec2(9.0, 0.7), Vec2(9.8, 0.7),
    ]
    coin_graph = create_coin_graph(audio["coin.wav"], "Coins: ")
    for index, position in enumerate(coin_positions):
        coin = _sprite(scene, f"Coin {index + 1}", art["coin.png"], position, Vec2(32, 32), 3,
                       pickups)
        coin.tag = "Coin"
        collider = coin.add_component(CircleCollider)
        collider.radius = 0.2
        collider.is_trigger = True
        coin_script = coin.add_component(VisualScript)
        coin_script.graph = _deep_copy(coin_graph)
        bobbing = coin.add_component(Bobbing)
        bobbing.amplitude = 0.09
        bobbing.speed = 2.4 + index * 0.13
        bobbing.phase = index * 0.7

    hazard_graph = create_hazard_graph(Vec2(-10, 1.4))
    for index, position in enumerate((Vec2(3.4, 2.66), Vec2(-4.2, 2.66))):
        spike = _sprite(scene, f"Spikes {index + 1}", art["spike.png"], position, Vec2(64, 32), 1,
                        hazards)
        spike.tag = "Hazard"
        collider = spike.add_component(BoxCollider)
        collider.size = Vec2(0.6, 0.26)
        collider.is_trigger = True
        spike_script = spike.add_component(VisualScript)
        spike_script.graph = _deep_copy(hazard_graph)

    goal = _sprite(scene, "Goal", art["flag.png"], Vec2(11.8, 2.1), Vec2(48, 72), 1)
    goal.tag = "Goal"
    goal_collider = goal.add_component(BoxCollider)
    goal_collider.size = Vec2(0.5, 0.7)
    goal_collider.is_trigger = True
    goal_script = goal.add_component(VisualScript)
    goal_script.graph = create_goal_graph(audio["win.wav"])

    _add_depth_hud(scene)

    project.save_scene(scene, "scenes/Main.pebblescene")
    project.start_scene = "scenes/Main.pebblescene"
    project.gravity = Vec2(0, 32)
    project.viewport = (1280, 720)


def _add_world3d_hud(scene: Scene, first_person: bool = False) -> GameObject:
    canvas_obj = scene.create_object("HUD")
    canvas = canvas_obj.add_component(Canvas)
    canvas.reference = Vec2(1280, 720)
    canvas.scale_mode = "fit_height"

    score = scene.create_object("Score Text", canvas_obj)
    text = score.add_component(UIText)
    text.text = "Coins: 0"
    text.font_size = 34
    text.anchor = "top_left"
    text.offset = Vec2(30, 24)
    text.size = Vec2(520, 54)
    text.shadow = True
    text.bold = True

    if first_person:
        crosshair = scene.create_object("Crosshair", canvas_obj)
        dot = crosshair.add_component(UIPanel)
        dot.anchor = "center"
        dot.offset = Vec2(0, 0)
        dot.size = Vec2(8, 8)
        dot.corner_radius = 4
        dot.color = Color(1.0, 1.0, 1.0, 0.72)
        dot.blocks_input = False

    hint = scene.create_object("Hint Text", canvas_obj)
    hint_text = hint.add_component(UIText)
    hint_text.text = ("W / S  walk      A / D  strafe      mouse  look      "
                      "Space  jump      Esc  free the mouse" if first_person
                      else "W / S  walk      A / D  strafe      mouse  orbit      "
                           "Space  jump      Esc  free the mouse")
    hint_text.font_size = 19
    hint_text.color = Color.from_hex("#c3d2e4")
    hint_text.anchor = "bottom_left"
    hint_text.offset = Vec2(30, -22)
    hint_text.size = Vec2(1160, 36)
    return canvas_obj


def _build_world3d(project, art: Dict[str, str], audio: Dict[str, str],
                   first_person: bool = False) -> None:
    """A playable 3D level: a lit plaza with a raised route through it.

    The ground is a real horizontal slab at Y 0 and every platform, pillar and
    crate is solid geometry the camera can walk around.  Gameplay collision is
    still the engine's X/Y solver, so each platform is deep enough in Z to
    stand anywhere across the walkable width; depth is where the level's
    parallax, framing and side decorations live.

    ``first_person`` swaps the chase camera for a camera standing in the
    player's head, which is the same level with a different point of view.
    """
    scene = Scene("Main")
    scene.background = Color.from_hex("#101c2b")
    scene.gravity = Vec2(0, 32)
    scene.render_mode = "3d"

    _make_script(project, "scripts/player3d.py", PLAYER3D_SCRIPT)
    _make_script(project, "scripts/camera_look.py", CAMERA_LOOK_SCRIPT)

    sun = scene.create_object("Sun")
    light = sun.add_component(DirectionalLight)
    light.yaw = -42.0
    light.elevation = 52.0
    light.color = Color.from_hex("#fff4e0")
    light.intensity = 1.0
    light.ambient = 0.42

    def block(name: str, position: Vec2, size: Vec2, depth: float,
              color: str, layer: int = 0, solid: bool = False,
              yaw: float = 0.0, pitch: float = 0.0,
              parent: GameObject = None) -> GameObject:
        obj = scene.create_object(name, parent)
        obj.transform.position = position
        mesh = obj.add_component(MeshRenderer)
        mesh.size = size
        mesh.depth = depth
        mesh.color = Color.from_hex(color)
        mesh.sorting_layer = layer
        mesh.yaw = yaw
        mesh.pitch = pitch
        if solid:
            collider = obj.add_component(BoxCollider)
            collider.size = size
        return obj

    def part(parent: GameObject, name: str, position: Vec2, size: Vec2,
             depth: float, color: str, yaw: float = 0.0, pitch: float = 0.0,
             roll: float = 0.0, shadow: bool = False, z: float = 0.0) -> GameObject:
        """A mesh child: the building blocks of the player, spikes and flag.

        Parts do not cast their own shadows by default: a dozen overlapping
        blobs under one character read as a smudge instead of a body.
        """
        obj = scene.create_object(name, parent)
        obj.transform.position = position
        obj.transform.position_z = z
        mesh = obj.add_component(MeshRenderer)
        mesh.size = size
        mesh.depth = depth
        mesh.color = Color.from_hex(color)
        mesh.yaw = yaw
        mesh.pitch = pitch
        mesh.roll = roll
        mesh.shadow = shadow
        return obj

    def group(name: str) -> GameObject:
        """An empty folder object: no components, just a branch in the tree."""
        return scene.create_object(name)

    environment = group("Environment")
    route = group("Route")
    scenery = group("Scenery")
    props = group("Props")
    pickups = group("Pickups")
    hazards = group("Hazards")

    # -- the plaza -----------------------------------------------------------
    # The top of the ground sits exactly on Y 0, so the world grid is the floor.
    # It is deliberately huge: a 3D level should not end at a visible cliff.
    ground = block("Ground", Vec2(0, 0.8), Vec2(56, 1.6), 56, "#3f5b75", -6, solid=True,
                  parent=environment)
    ground.get_component(BoxCollider).depth = 56.0   # it really is 56 units deep
    ground.get_component(MeshRenderer).shadow = False

    # Flat plates break up the plaza without adding collision or draw cost.
    for name, x, z, width, depth, shade in (
        ("Path", 0.0, 0.0, 36.0, 9.0, "#4a6784"),
        ("Plaza Patch West", -17.0, -9.0, 10.0, 8.0, "#466279"),
        ("Plaza Patch East", 15.0, 10.0, 9.0, 7.0, "#466279"),
    ):
        plate = block(name, Vec2(x, -0.03), Vec2(width, 0.06), depth, shade, -5,
                      parent=environment)
        plate.transform.position_z = z
        plate.get_component(MeshRenderer).mesh = "floor"

    # A low parapet closes the route and gives the eye a horizon, and two side
    # rails frame the walkable width so the plaza reads as a room, not a plane.
    # The parapet closes the far end of the route in X, not the middle of it.
    block("Back Wall", Vec2(28.0, -0.6), Vec2(1.0, 1.2), 56.0, "#24384c", -8,
          parent=environment)
    for name, z in (        ("North Rail", 9.5), ("South Rail", -9.5)):
        rail = block(name, Vec2(0, -0.35), Vec2(40, 0.7), 0.7, "#33506e", -3,
                     parent=environment)
        rail.transform.position_z = z

    # -- the route -----------------------------------------------------------
    # The decks meet edge to edge: no crack to fall through and no protruding
    # lip, so each step reads as one clean terrace edge.
    decks = (
        ("Deck A", -12.5, 4.2, -0.4, "#6a8daf"),
        ("Deck B", -8.0, 4.8, -1.0, "#7c9cba"),
        ("Deck C", -3.5, 4.2, -1.6, "#5f82a4"),
        ("Deck D", 1.0, 4.8, -2.2, "#83a3c0"),
        ("Deck E", 6.0, 5.2, -2.8, "#698daf"),
        ("Deck F", 11.0, 4.8, -3.4, "#88a8c5"),
    )
    for name, x, width, top, shade in decks:
        # Each deck is a solid terrace from the ground up to its own top, so the
        # staircase has real walls instead of slabs floating in mid-air.
        deck = block(name, Vec2(x, top * 0.5), Vec2(width, -top), 9.0, shade, -2,
                     solid=True, parent=route)
        deck.get_component(BoxCollider).depth = 9.0
        # A lighter inset top breaks each slab into a readable surface.
        inlay = block(f"{name} Surface", Vec2(x, top - 0.02), Vec2(width - 0.6, 0.04),
                      8.2, "#86a7c6", -1, parent=route)
        inlay.get_component(MeshRenderer).mesh = "floor"

    # -- scenery behind the route -------------------------------------------
    pillars = (
        (-13.2, 4.6, 1.5, 10.0, "#33506e"),
        (-6.6, 6.2, 1.2, 9.4, "#2f4a66"),
        (0.4, 5.4, 1.8, 10.6, "#33506e"),
        (7.6, 7.0, 1.4, 9.0, "#2c4560"),
        (14.4, 5.0, 1.6, 10.2, "#33506e"),
    )
    for index, (x, height, width, z, shade) in enumerate(pillars):
        pillar = block(f"Pillar {index + 1}", Vec2(x, -height * 0.5),
                       Vec2(width, height), 1.6, shade, -4, parent=scenery)
        pillar.transform.position_z = z
        mesh = pillar.get_component(MeshRenderer)
        mesh.mesh = "cylinder"
        mesh.segments = 14
        mesh.shadow = False

    # The skyline sits far back: real parallax when the camera orbits.
    skyline = (
        (-19.5, 3.4, 9.0, 23.0, "#3a5674"),
        (-13.0, 4.2, 13.0, 25.0, "#35506c"),
        (-6.0, 3.0, 8.0, 21.0, "#3e5b79"),
        (2.0, 4.6, 15.0, 26.0, "#324c66"),
        (8.5, 3.2, 10.0, 22.0, "#3a5674"),
        (15.0, 4.0, 12.0, 24.0, "#35506c"),
        (21.0, 3.6, 9.5, 21.5, "#3e5b79"),
    )
    for index, (x, width, height, z, shade) in enumerate(skyline):
        tower = block(f"Skyline {index + 1}", Vec2(x, -height * 0.5),
                      Vec2(width, height), 1.5, shade, -24, parent=scenery)
        tower.transform.position_z = z
        tower.get_component(MeshRenderer).shadow = False

    # -- props in the plaza --------------------------------------------------
    for name, x, z, shade, yaw in (
        ("Crate A", -3.4, 7.0, "#b07a3f", 26.0),
        ("Crate B", -2.1, 7.6, "#9a6a34", -16.0),
        ("Crate C", 12.6, -6.8, "#a8743d", 12.0),
    ):
        crate = block(name, Vec2(x, -0.6), Vec2(1.2, 1.2), 1.2, shade, -3, yaw=yaw,
                      parent=props)
        crate.transform.position_z = z

    for name, x, z, shade in (
        ("Barrel A", 4.9, -7.6, "#8a7550"),
        ("Barrel B", 6.1, -8.2, "#776343"),
    ):
        barrel = block(name, Vec2(x, -0.5), Vec2(0.9, 1.0), 0.9, shade, -3,
                       parent=props)
        barrel.transform.position_z = z
        mesh = barrel.get_component(MeshRenderer)
        mesh.mesh = "cylinder"
        mesh.segments = 14

    ramp = block("Ramp", Vec2(-16.4, -0.55), Vec2(2.4, 1.1), 1.8, "#5d7d9b", -3,
                 parent=props)
    ramp.transform.position_z = -6.0
    ramp.get_component(MeshRenderer).mesh = "wedge"

    # One crate is turned on two axes, so the editor shows real 3D rotation.
    tilted = block("Tilted Block", Vec2(16.0, -0.9), Vec2(1.8, 1.8), 1.8,
                   "#5b7fa3", -3, yaw=32.0, pitch=14.0, parent=props)
    tilted.transform.position_z = 8.0

    # -- player --------------------------------------------------------------
    # The robot is modelled from solid parts, not a flat sprite, and every part
    # is measured in one frame, so there is nothing to guess about:
    #
    #   X  forward  — the direction the route runs and the way the body faces
    #   Y  down     — the engine's Y axis; the feet sit on Y 0
    #   Z  left     — across the shoulders
    #
    # `size` is length x height and `depth` is the width across the shoulders,
    # so the torso is long in X, tall in Y and wide in Z.  The model is built at
    # its final size with no scale on the group: a scaled group would stretch a
    # part that turned sideways, because a 2D matrix only scales X and Y.
    #
    # The Model group is the child the first-person look script hides.
    player = scene.create_object("Player")
    player.tag = "Player"
    player.transform.position = Vec2(-12.5, -0.72)
    model = scene.create_object("Model", player)
    # The collider is 0.64 tall about the player's centre, so its floor is at
    # +0.32 and the model's feet go there.
    model.transform.position = Vec2(0.0, 0.32)

    # name, forward, down, side, length, height, width, colour, shadow
    for name, forward, down, side, length, height, width, shade, shadow in (
        ("Leg Left", 0.0, -0.19, 0.12, 0.18, 0.38, 0.19, "#3c7bb0", False),
        ("Leg Right", 0.0, -0.19, -0.12, 0.18, 0.38, 0.19, "#3c7bb0", False),
        # The torso is the one part that casts a shadow, so the character reads
        # as a single body on the deck instead of a pile of dark blobs.
        ("Torso", 0.0, -0.58, 0.0, 0.36, 0.38, 0.54, "#79c9ff", True),
        ("Chest Plate", 0.19, -0.58, 0.0, 0.03, 0.21, 0.27, "#5fb0e8", False),
        ("Shoulder Left", 0.0, -0.40, 0.32, 0.18, 0.13, 0.21, "#5fb0e8", False),
        ("Shoulder Right", 0.0, -0.40, -0.32, 0.18, 0.13, 0.21, "#5fb0e8", False),
        ("Arm Left", 0.0, -0.59, 0.36, 0.14, 0.35, 0.16, "#4a8cc0", False),
        ("Arm Right", 0.0, -0.59, -0.36, 0.14, 0.35, 0.16, "#4a8cc0", False),
        ("Head", 0.0, -0.92, 0.0, 0.32, 0.30, 0.40, "#9ad8ff", False),
        ("Visor", 0.17, -0.92, 0.0, 0.03, 0.13, 0.27, "#12283a", False),
        ("Antenna", 0.0, -1.14, 0.0, 0.05, 0.14, 0.05, "#ffd257", False),
        ("Backpack", -0.23, -0.58, 0.0, 0.10, 0.24, 0.29, "#3f7fb0", False),
        ("Back Light", -0.29, -0.58, 0.0, 0.02, 0.10, 0.13, "#b6e8ff", False),
    ):
        piece = part(model, name, Vec2(forward, down), Vec2(length, height), width,
                     shade, shadow=shadow, z=side)
        if name == "Torso":
            piece.get_component(MeshRenderer).shadow_strength = 0.3
    body_collider = player.add_component(BoxCollider)
    body_collider.size = Vec2(0.52, 0.64)
    # Depth-aware triggers: coins and spikes only fire when you are lined up
    # with them, so you can walk past them in third person.
    body_collider.depth = 0.6
    body = player.add_component(RigidBody)
    body.freeze_rotation = True
    body.friction = 0.0
    body.restitution = 0.0
    body.mass = 1.0
    script = player.add_component(ScriptComponent)
    script.script = "scripts/player3d.py"
    script.values = {"speed": 6.5, "jump_force": 12.0, "max_fall_speed": 26.0,
                     "walk_half_depth": 4.0, "turn_speed": 540.0}

    camera_obj = scene.create_object("Main Camera")
    camera_obj.transform.position = Vec2(-24.5, -3.4)
    camera = camera_obj.add_component(Camera)
    camera.background = scene.background.copy()
    camera.projection = "perspective"
    camera.fog_start = 8.0
    camera.fog_end = 42.0
    camera.target = player
    camera.yaw = 90.0                # look along +X, the way the route runs
    look = camera_obj.add_component(ScriptComponent)
    look.script = "scripts/camera_look.py"
    if first_person:
        # The camera lives in the player's head: no orbit distance, no visible
        # body of your own, and the mouse turns your whole view.
        camera.first_person = True
        camera.pitch = 0.0
        camera.field_of_view = 72.0
        # The eye sits at the model's head, not at its chest.
        camera.target_offset = Vec2(0.0, -0.55)
        camera.follow_smoothing = 0.0   # the eye sits exactly in the head
        look.values = {"sensitivity": 0.16, "turn_speed": 110.0,
                       "min_pitch": -34.0, "max_pitch": 34.0,
                       "hide_body": True, "capture_mouse": True}
    else:
        # Behind the player looking down the route, so forward on the keyboard
        # is away from the camera and the mouse orbits around the character.
        camera.distance = 10.5
        camera.field_of_view = 58.0
        camera.pitch = 26.0
        camera.follow_smoothing = 8.0
        camera.follow_y = True
        camera.target_offset = Vec2(0.0, -1.3)
        look.values = {"sensitivity": 0.16, "turn_speed": 110.0,
                       "min_pitch": 8.0, "max_pitch": 55.0,
                       "hide_body": False, "capture_mouse": True}

    # -- pickups, hazards and the goal ---------------------------------------
    coin_graph = create_coin_graph(audio["coin.wav"], "Coins: ")
    coin_index = 0
    for _name, x, width, top, _shade in decks:
        for offset, z in ((-width * 0.24, -1.8), (width * 0.24, 1.8)):
            coin = scene.create_object(f"Coin {coin_index + 1}", pickups)
            coin.transform.position = Vec2(x + offset, top - 0.34)
            coin.transform.position_z = z
            coin.tag = "Coin"
            # A thin cylinder turned to stand upright: a real coin, not a sprite.
            coin_mesh = coin.add_component(MeshRenderer)
            coin_mesh.mesh = "cylinder"
            coin_mesh.size = Vec2(0.56, 0.12)
            coin_mesh.depth = 0.56
            coin_mesh.roll = 90.0
            coin_mesh.segments = 18
            coin_mesh.color = Color.from_hex("#ffd257")
            collider = coin.add_component(CircleCollider)
            collider.radius = 0.2
            collider.depth = 0.5
            collider.is_trigger = True
            coin_script = coin.add_component(VisualScript)
            coin_script.graph = _deep_copy(coin_graph)
            bobbing = coin.add_component(Bobbing)
            bobbing.amplitude = 0.09
            bobbing.speed = 2.3 + coin_index * 0.18
            bobbing.phase = coin_index * 0.6
            coin_index += 1

    hazard_graph = create_hazard_graph(Vec2(-12.5, -0.72))
    for index, (x, top) in enumerate(((-3.5, -1.6), (6.0, -2.8))):
        spike = scene.create_object(f"Spikes {index + 1}", hazards)
        spike.transform.position = Vec2(x, top - 0.31)
        spike.tag = "Hazard"
        # Three pyramids in a row: triangular spikes with real volume.
        for index, offset in enumerate((-0.55, 0.0, 0.55)):
            tooth = part(spike, f"Spike {index + 1}", Vec2(offset, 0.0),
                         Vec2(0.42, 0.62), 0.42, "#d7e6f5", yaw=45.0)
            tooth_mesh = tooth.get_component(MeshRenderer)
            tooth_mesh.mesh = "pyramid"
            tooth_mesh.shadow = False
        # One small trigger per tooth: only the spike you actually touch hurts.
        for offset in (-0.55, 0.0, 0.55):
            collider = spike.add_component(BoxCollider)
            collider.size = Vec2(0.3, 0.3)
            collider.offset = Vec2(offset, 0.0)
            collider.depth = 0.42
            collider.is_trigger = True
        spike_script = spike.add_component(VisualScript)
        spike_script.graph = _deep_copy(hazard_graph)

    goal = scene.create_object("Goal")
    goal.transform.position = Vec2(11.9, -3.8)
    goal.tag = "Goal"
    part(goal, "Pole", Vec2(0.0, 0.0), Vec2(0.06, 0.8), 0.06, "#dbe8f5")
    part(goal, "Flag", Vec2(0.24, -0.26), Vec2(0.44, 0.26), 0.04, "#ff7b6b")
    goal_collider = goal.add_component(BoxCollider)
    goal_collider.size = Vec2(0.5, 0.7)
    goal_collider.depth = 2.0             # forgiving: the flag is easy to touch
    goal_collider.is_trigger = True
    goal_script = goal.add_component(VisualScript)
    goal_script.graph = create_goal_graph(audio["win.wav"])

    _add_world3d_hud(scene, first_person)

    project.save_scene(scene, "scenes/Main.pebblescene")
    project.start_scene = "scenes/Main.pebblescene"
    project.gravity = Vec2(0, 32)
    project.viewport = (1280, 720)


def _deep_copy(value):
    import copy

    return copy.deepcopy(value)
