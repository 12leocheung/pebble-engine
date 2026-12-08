"""Components that make up visible game objects."""

from __future__ import annotations

import math
import os
import random
from typing import Any, Dict, List, Optional

from .component_registry import register_component
from .constants import PIXELS_PER_UNIT
from .math2d import Color, Rect, Vec2, clamp
from .scene import Component, Property, encode_value, decode_value

__all__ = [
    "Camera", "SpriteRenderer", "SpriteAnimator", "TextRenderer",
    "ShapeRenderer", "MeshRenderer", "DirectionalLight", "ParticleEmitter",
    "Tilemap", "AudioSource", "VisualScript", "ScriptComponent", "Particle",
    "Bobbing",
]


# ---------------------------------------------------------------------------
# Camera
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class Camera(Component):
    type_name = "Camera"
    label = "Camera"
    icon = "camera"
    category = "Rendering"
    PROPS = [
        Property("primary", "bool", True, "Primary"),
        Property("background", "color", Color.from_hex("#151a22"), "Background"),
        Property("ortho_height", "float", 10.0, "Orthographic Size",
                 min=0.5, max=200.0, step=0.1,
                 tooltip="World units visible vertically"),
        Property("zoom", "float", 1.0, "Zoom", min=0.05, max=20.0, step=0.05),
        Property("projection", "enum", "perspective", "Projection",
                 options=["perspective", "orthographic"],
                 tooltip="How 3D scenes are projected"),
        Property("field_of_view", "float", 60.0, "Field of View",
                 min=15.0, max=110.0, step=1.0, suffix="\u00b0"),
        Property("distance", "float", 12.0, "3D Distance", min=0.5, max=500.0, step=0.5,
                 tooltip="How far the camera sits from what it looks at"),
        Property("yaw", "float", 0.0, "Yaw", step=1.0, suffix="\u00b0"),
        Property("pitch", "float", 18.0, "Pitch", min=-89.0, max=89.0, step=1.0,
                 suffix="\u00b0", tooltip="Positive tilts the camera down"),
        Property("first_person", "bool", False, "First Person",
                 tooltip="Sit at the camera's own position and look along Yaw / "
                         "Pitch instead of orbiting a focus point"),
        Property("target", "object", None, "Follow Target"),
        Property("target_offset", "vec2", Vec2(0, 0), "Follow Offset"),
        Property("follow_smoothing", "float", 8.0, "Follow Smoothing", min=0.0, max=60.0, step=0.5),
        Property("follow_x", "bool", True, "Follow X"),
        Property("follow_y", "bool", True, "Follow Y"),
        Property("follow_z", "bool", True, "Follow Z",
                 tooltip="Follow the target in depth too (3D scenes)"),
        Property("fog_start", "float", 0.0, "Fog Start", min=0.0, max=1000.0, step=1.0,
                 tooltip="Distance where distance haze begins (0 turns it off)"),
        Property("fog_end", "float", 0.0, "Fog End", min=0.0, max=4000.0, step=1.0,
                 tooltip="Distance where surfaces fade fully into the sky"),
    ]

    def __init__(self):
        super().__init__()
        self.primary = True
        self.background = Color.from_hex("#151a22")
        self.ortho_height = 10.0
        self.zoom = 1.0
        self.projection = "perspective"
        self.field_of_view = 60.0
        self.distance = 12.0
        self.yaw = 0.0
        self.pitch = 18.0
        self.first_person = False
        self.target = None
        self.target_offset = Vec2(0, 0)
        self.follow_smoothing = 8.0
        self.follow_x = True
        self.follow_y = True
        self.follow_z = True
        self.fog_start = 0.0
        self.fog_end = 0.0
        self._shake_time = 0.0
        self._shake_strength = 0.0
        self._shake_offset = Vec2(0, 0)

    def shake(self, strength: float = 0.3, duration: float = 0.3) -> None:
        self._shake_strength = max(self._shake_strength, strength)
        self._shake_time = max(self._shake_time, duration)

    def update(self, dt: float) -> None:
        if self._shake_time > 0:
            self._shake_time = max(0.0, self._shake_time - dt)
            fade = clamp(self._shake_time / 0.3, 0.0, 1.0)
            self._shake_offset = Vec2(
                random.uniform(-1, 1) * self._shake_strength * fade,
                random.uniform(-1, 1) * self._shake_strength * fade,
            )
            if self._shake_time <= 0:
                self._shake_offset = Vec2(0, 0)

    def camera_position(self) -> Vec2:
        # Follow targets are smoothed by the runtime, which moves the camera's
        # transform; this method only adds screen shake so preview and play
        # mode agree.
        return self.transform.world_position + self._shake_offset

    def effective_height(self) -> float:
        return max(0.01, float(self.ortho_height) / max(0.01, float(self.zoom)))

    def camera3d(self, viewport):
        """The perspective camera for a 3D scene, aimed at this camera's position."""
        from .math3d import Vec3
        from .render3d import Camera3D

        position = self.camera_position()
        focus = Vec3(position.x, position.y, self.transform.world_z)
        return Camera3D(
            focus, self.yaw, self.pitch, self.distance, self.field_of_view,
            self.projection, self.effective_height(), viewport, self.background,
            first_person=self.first_person, fog_start=self.fog_start,
            fog_end=self.fog_end,
        )

    def serialize_extra(self) -> dict:
        return {}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        pass


# ---------------------------------------------------------------------------
# Sprite
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class SpriteRenderer(Component):
    type_name = "SpriteRenderer"
    label = "Sprite Renderer"
    icon = "sprite"
    category = "Rendering"
    PROPS = [
        Property("sprite", "asset", "", "Sprite", asset_type="texture"),
        Property("color", "color", Color.white(), "Tint"),
        Property("size", "vec2", Vec2(0, 0), "Size (px)", step=1.0,
                 tooltip="0 = native texture size"),
        Property("pivot", "vec2", Vec2(0.5, 0.5), "Pivot"),
        Property("flip_x", "bool", False, "Flip X"),
        Property("flip_y", "bool", False, "Flip Y"),
        Property("sorting_layer", "int", 0, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
        Property("pixel_art", "bool", True, "Pixel Art"),
        Property("draw_mode", "enum", "simple", "Draw Mode",
                 options=["simple", "sliced", "tiled"]),
        Property("slice_border", "int", 8, "9-Slice Border", min=0, max=512),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.sprite = ""
        self.color = Color.white()
        self.size = Vec2(0, 0)
        self.pivot = Vec2(0.5, 0.5)
        self.flip_x = False
        self.flip_y = False
        self.sorting_layer = 0
        self.order = 0
        self.pixel_art = True
        self.draw_mode = "simple"
        self.slice_border = 8
        self.visible = True

    def texture_size(self, assets) -> Vec2:
        if not self.sprite or assets is None:
            return Vec2(1, 1)
        w, h = assets.texture_size(self.sprite)
        return Vec2(max(1, w), max(1, h))

    def world_size(self, assets) -> Vec2:
        native = self.texture_size(assets)
        width = self.size.x if self.size.x and self.size.x > 0 else native.x
        height = self.size.y if self.size.y and self.size.y > 0 else native.y
        return Vec2(width / PIXELS_PER_UNIT, height / PIXELS_PER_UNIT)

    def sort_key(self) -> tuple:
        return (self.sorting_layer, self.order)


# ---------------------------------------------------------------------------
# Animation
# ---------------------------------------------------------------------------

@register_component(category="Animation")
class SpriteAnimator(Component):
    type_name = "SpriteAnimator"
    label = "Sprite Animator"
    icon = "animation"
    category = "Animation"
    PROPS = [
        Property("autoplay", "bool", True, "Autoplay"),
        Property("clip", "str", "Idle", "Clip"),
        Property("speed", "float", 1.0, "Speed", min=0.05, max=8.0, step=0.05),
        Property("playing", "bool", True, "Playing"),
    ]

    def __init__(self):
        super().__init__()
        self.autoplay = True
        self.clip = "Idle"
        self.speed = 1.0
        self.playing = True
        self.clips: List[dict] = []
        self._time = 0.0
        self._frame_index = 0
        self._current_clip: Optional[dict] = None

    # -- clips ----------------------------------------------------------------
    def clip_names(self) -> List[str]:
        return [str(c.get("name", "Clip")) for c in self.clips]

    def get_clip(self, name: str) -> Optional[dict]:
        for clip in self.clips:
            if str(clip.get("name")) == name:
                return clip
        return None

    def ensure_clip(self, name: str = "Idle") -> dict:
        clip = self.get_clip(name)
        if clip is None:
            clip = {"name": name, "fps": 10.0, "loop": True, "frames": []}
            self.clips.append(clip)
        return clip

    def add_clip(self, name: str, frames: List[str], fps: float = 10.0, loop: bool = True) -> dict:
        clip = self.ensure_clip(name)
        clip.update({"frames": list(frames), "fps": float(fps), "loop": bool(loop)})
        return clip

    # -- playback -------------------------------------------------------------
    def play(self, name: str, restart: bool = False) -> None:
        if not restart and self._current_clip is not None and self._current_clip.get("name") == name:
            self.playing = True
            return
        self.clip = name
        clip = self.get_clip(name) or self.ensure_clip(name)
        self._current_clip = clip
        self._time = 0.0
        self._frame_index = 0
        self.playing = True
        self._apply_frame()

    def stop(self) -> None:
        self.playing = False

    def on_start(self) -> None:
        if self.autoplay and self.clips:
            self.play(self.clip if self.get_clip(self.clip) else self.clip_names()[0], restart=True)
        elif self.clips:
            self._current_clip = self.get_clip(self.clip) or self.clips[0]
            self._apply_frame()

    def update(self, dt: float) -> None:
        clip = self._current_clip
        if clip is None:
            if self.clips:
                clip = self.get_clip(self.clip) or self.clips[0]
                self._current_clip = clip
                self._apply_frame()
            else:
                return
        if not self.playing:
            return
        frames = clip.get("frames", [])
        if not frames:
            return
        fps = max(0.1, float(clip.get("fps", 10.0))) * max(0.01, float(self.speed))
        self._time += dt
        frame_duration = 1.0 / fps
        advanced = 0
        while self._time >= frame_duration and advanced < 8:
            self._time -= frame_duration
            self._frame_index += 1
            advanced += 1
            if self._frame_index >= len(frames):
                if clip.get("loop", True):
                    self._frame_index = 0
                else:
                    self._frame_index = len(frames) - 1
                    self.playing = False
                    break
        self._apply_frame()

    def _apply_frame(self) -> None:
        clip = self._current_clip
        if clip is None or self.game_object is None:
            return
        frames = clip.get("frames", [])
        if not frames:
            return
        renderer = self.game_object.get_component(SpriteRenderer)
        if renderer is not None:
            index = min(max(self._frame_index, 0), len(frames) - 1)
            renderer.sprite = str(frames[index])

    # -- serialization --------------------------------------------------------
    def serialize_extra(self) -> dict:
        return {"clips": encode_value(self.clips)}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        clips = decode_value(data.get("clips", []), scene)
        self.clips = clips if isinstance(clips, list) else []


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class TextRenderer(Component):
    type_name = "TextRenderer"
    label = "Text Renderer"
    icon = "text"
    category = "Rendering"
    PROPS = [
        Property("text", "text", "Hello, Pebble!", "Text"),
        Property("font", "str", "", "Font"),
        Property("size", "int", 32, "Font Size", min=4, max=400),
        Property("color", "color", Color.white(), "Color"),
        Property("bold", "bool", False, "Bold"),
        Property("italic", "bool", False, "Italic"),
        Property("align", "enum", "center", "Alignment",
                 options=["left", "center", "right"]),
        Property("width", "float", 0.0, "Wrap Width (px)", min=0, max=5000, step=10),
        Property("line_spacing", "float", 1.15, "Line Spacing", min=0.6, max=3.0, step=0.05),
        Property("sorting_layer", "int", 0, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.text = "Hello, Pebble!"
        self.font = ""
        self.size = 32
        self.color = Color.white()
        self.bold = False
        self.italic = False
        self.align = "center"
        self.width = 0.0
        self.line_spacing = 1.15
        self.sorting_layer = 0
        self.order = 0
        self.visible = True

    def sort_key(self) -> tuple:
        return (self.sorting_layer, self.order)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class ShapeRenderer(Component):
    type_name = "ShapeRenderer"
    label = "Shape Renderer"
    icon = "shape"
    category = "Rendering"
    PROPS = [
        Property("shape", "enum", "rectangle", "Shape",
                 options=["rectangle", "circle", "line", "polygon"]),
        Property("color", "color", Color.from_hex("#7fc6ff"), "Color"),
        Property("size", "vec2", Vec2(1, 1), "Size (world)", step=0.05),
        Property("radius", "float", 0.5, "Radius", min=0.001, step=0.05),
        Property("filled", "bool", True, "Filled"),
        Property("line_width", "float", 2.0, "Line Width (px)", min=0.5, max=64, step=0.5),
        Property("sorting_layer", "int", 0, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.shape = "rectangle"
        self.color = Color.from_hex("#7fc6ff")
        self.size = Vec2(1, 1)
        self.radius = 0.5
        self.filled = True
        self.line_width = 2.0
        self.sorting_layer = 0
        self.order = 0
        self.visible = True
        self.points: List[Vec2] = [Vec2(-0.5, -0.5), Vec2(0.5, -0.5), Vec2(0, 0.5)]

    def sort_key(self) -> tuple:
        return (self.sorting_layer, self.order)

    def serialize_extra(self) -> dict:
        return {"points": encode_value(self.points)}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        points = decode_value(data.get("points", []), scene)
        if isinstance(points, list) and points:
            self.points = [p for p in points if isinstance(p, Vec2)] or self.points


# ---------------------------------------------------------------------------
# 3D meshes and lighting
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class MeshRenderer(Component):
    """A solid 3D primitive with flat-shaded faces.

    Five shapes share one component: ``box`` (a block), ``floor`` (a flat
    horizontal plane), ``cylinder`` (a column or barrel), ``wedge`` (a ramp) and
    ``pyramid`` (a spike).

    The mesh is geometry only.  Physics stays on the XY plane, so a box of size
    ``(w, h)`` occupies exactly the same footprint as a ``BoxCollider`` of that
    size — put both on one object and the visible box is what you collide with.
    ``yaw`` turns the mesh around its own vertical axis, which is what lets a
    pitched camera see two sides of the same shape.
    """

    type_name = "MeshRenderer"
    label = "Mesh Renderer"
    icon = "cube"
    category = "Rendering"
    PROPS = [
        Property("mesh", "enum", "box", "Mesh",
                 options=["box", "floor", "cylinder", "wedge", "pyramid"],
                 tooltip="box = block, floor = flat plane, cylinder = column, "
                         "wedge = ramp, pyramid = spike"),
        Property("color", "color", Color.from_hex("#8aa6c4"), "Color"),
        Property("size", "vec2", Vec2(1.0, 1.0), "Size (world)", step=0.05),
        Property("depth", "float", 1.0, "Depth (Z)", min=0.02, max=400.0, step=0.05),
        Property("segments", "int", 16, "Segments", min=3, max=48,
                 tooltip="Sides of a cylinder; higher is rounder and costs more"),
        Property("yaw", "float", 0.0, "Yaw", step=1.0, suffix="\u00b0",
                 tooltip="Turns the mesh around its own vertical axis"),
        Property("pitch", "float", 0.0, "Pitch", step=1.0, suffix="\u00b0",
                 tooltip="Tilts the mesh forwards or backwards"),
        Property("roll", "float", 0.0, "Roll", step=1.0, suffix="\u00b0",
                 tooltip="Banks the mesh around the view axis"),
        Property("shaded", "bool", True, "Shaded",
                 tooltip="Light the faces with the scene's directional light"),
        Property("outline", "bool", True, "Outline"),
        Property("shadow", "bool", True, "Shadow",
                 tooltip="Cast a soft contact shadow onto the surface below"),
        Property("shadow_strength", "float", 0.45, "Shadow Strength",
                 min=0.0, max=1.0, step=0.05),
        Property("sorting_layer", "int", 0, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.mesh = "box"
        self.color = Color.from_hex("#8aa6c4")
        self.size = Vec2(1.0, 1.0)
        self.depth = 1.0
        self.segments = 16
        self.yaw = 0.0
        self.pitch = 0.0
        self.roll = 0.0
        self.shaded = True
        self.outline = True
        self.shadow = True
        self.shadow_strength = 0.45
        self.sorting_layer = 0
        self.order = 0
        self.visible = True

    def sort_key(self) -> tuple:
        return (self.sorting_layer, self.order)

    def world_size(self) -> Vec2:
        scale = self.transform.world_scale
        return Vec2(abs(self.size.x * scale.x), abs(self.size.y * scale.y))


@register_component(category="Rendering")
class DirectionalLight(Component):
    """The scene's sun: one light, flat shading, no shadow maps.

    Meshes ask the first enabled light in the scene for their brightness, so a
    scene with no light still renders with a sensible default from above-left.
    """

    type_name = "DirectionalLight"
    label = "Directional Light"
    icon = "record"
    category = "Rendering"
    PROPS = [
        Property("yaw", "float", -35.0, "Light Yaw", step=1.0, suffix="\u00b0",
                 tooltip="Direction the light comes from, around the vertical axis"),
        Property("elevation", "float", 52.0, "Elevation", min=-89.0, max=89.0,
                 step=1.0, suffix="\u00b0", tooltip="90 = straight overhead"),
        Property("color", "color", Color.from_hex("#fff2dd"), "Color"),
        Property("intensity", "float", 1.0, "Intensity", min=0.0, max=3.0, step=0.05),
        Property("ambient", "float", 0.42, "Ambient", min=0.0, max=1.0, step=0.02,
                 tooltip="Brightness of faces pointing away from the light"),
    ]

    def __init__(self):
        super().__init__()
        self.yaw = -35.0
        self.elevation = 52.0
        self.color = Color.from_hex("#fff2dd")
        self.intensity = 1.0
        self.ambient = 0.42

    def to_light(self):
        """The renderer-facing :class:`Light3D` for these settings."""
        from .render3d import Light3D

        return Light3D(self.yaw, self.elevation, self.color, self.intensity,
                       self.ambient)


# ---------------------------------------------------------------------------
# Particles
# ---------------------------------------------------------------------------

class Particle:
    __slots__ = ("position", "velocity", "life", "max_life", "size", "rotation", "angular_velocity")

    def __init__(self, position: Vec2, velocity: Vec2, life: float, size: float):
        self.position = position
        self.velocity = velocity
        self.life = life
        self.max_life = max(life, 0.0001)
        self.size = size
        self.rotation = random.uniform(0, 360)
        self.angular_velocity = random.uniform(-180, 180)


@register_component(category="Rendering")
class ParticleEmitter(Component):
    type_name = "ParticleEmitter"
    label = "Particle Emitter"
    icon = "particles"
    category = "Rendering"
    PROPS = [
        Property("texture", "asset", "", "Texture", asset_type="texture"),
        Property("emitting", "bool", True, "Emitting"),
        Property("rate", "float", 24.0, "Rate (/s)", min=0.0, max=2000.0, step=1.0),
        Property("burst", "int", 0, "Burst on Start", min=0, max=5000),
        Property("lifetime", "float", 1.0, "Lifetime", min=0.05, max=30.0, step=0.05),
        Property("lifetime_variance", "float", 0.3, "Lifetime Variance", min=0.0, max=1.0, step=0.05),
        Property("speed", "float", 3.0, "Speed", min=0.0, max=100.0, step=0.1),
        Property("speed_variance", "float", 1.0, "Speed Variance", min=0.0, max=20.0, step=0.1),
        Property("angle", "float", -90.0, "Angle", step=5.0, suffix="\u00b0"),
        Property("spread", "float", 30.0, "Spread", min=0.0, max=360.0, step=5.0, suffix="\u00b0"),
        Property("gravity", "vec2", Vec2(0, 6), "Gravity", step=0.5),
        Property("start_size", "float", 12.0, "Start Size (px)", min=0.5, max=400.0, step=1.0),
        Property("end_size", "float", 0.0, "End Size (px)", min=0.0, max=400.0, step=1.0),
        Property("start_color", "color", Color.from_hex("#ffd479"), "Start Color"),
        Property("end_color", "color", Color(1.0, 0.4, 0.2, 0.0), "End Color"),
        Property("max_particles", "int", 500, "Max Particles", min=1, max=10000),
        Property("local_space", "bool", False, "Local Space"),
        Property("sorting_layer", "int", 5, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
    ]

    def __init__(self):
        super().__init__()
        self.texture = ""
        self.emitting = True
        self.rate = 24.0
        self.burst = 0
        self.lifetime = 1.0
        self.lifetime_variance = 0.3
        self.speed = 3.0
        self.speed_variance = 1.0
        self.angle = -90.0
        self.spread = 30.0
        self.gravity = Vec2(0, 6)
        self.start_size = 12.0
        self.end_size = 0.0
        self.start_color = Color.from_hex("#ffd479")
        self.end_color = Color(1.0, 0.4, 0.2, 0.0)
        self.max_particles = 500
        self.local_space = False
        self.sorting_layer = 5
        self.order = 0
        self.particles: List[Particle] = []
        self._spawn_accumulator = 0.0
        self._started = False

    def on_start(self) -> None:
        self.particles.clear()
        self._spawn_accumulator = 0.0
        self._started = True
        if self.burst > 0:
            self.emit(self.burst)

    def emit(self, count: int) -> None:
        if not self.game_object:
            return
        origin = self.transform.world_position if not self.local_space else Vec2(0, 0)
        for _ in range(max(0, int(count))):
            if len(self.particles) >= self.max_particles:
                break
            angle = self.angle + random.uniform(-self.spread / 2, self.spread / 2)
            speed = max(0.0, self.speed + random.uniform(-self.speed_variance, self.speed_variance))
            life = max(0.02, self.lifetime * (1.0 + random.uniform(-self.lifetime_variance, self.lifetime_variance)))
            size = max(1.0, self.start_size)
            self.particles.append(Particle(
                origin.copy(),
                Vec2.from_angle(angle, speed),
                life, size,
            ))

    def update(self, dt: float) -> None:
        if not self._started:
            self.on_start()
        if self.emitting and self.rate > 0:
            self._spawn_accumulator += self.rate * dt
            count = int(self._spawn_accumulator)
            if count > 0:
                self._spawn_accumulator -= count
                self.emit(count)
        alive: List[Particle] = []
        gravity = self.gravity
        for particle in self.particles:
            particle.life -= dt
            if particle.life <= 0:
                continue
            particle.velocity = particle.velocity + gravity * dt
            particle.position = particle.position + particle.velocity * dt
            particle.rotation += particle.angular_velocity * dt
            alive.append(particle)
        self.particles = alive

    def particle_color(self, particle: Particle) -> Color:
        t = 1.0 - clamp(particle.life / particle.max_life, 0.0, 1.0)
        return self.start_color.lerp(self.end_color, t)

    def particle_size(self, particle: Particle) -> float:
        t = 1.0 - clamp(particle.life / particle.max_life, 0.0, 1.0)
        return self.start_size + (self.end_size - self.start_size) * t


# ---------------------------------------------------------------------------
# Tilemap
# ---------------------------------------------------------------------------

@register_component(category="Rendering")
class Tilemap(Component):
    type_name = "Tilemap"
    label = "Tilemap"
    icon = "tilemap"
    category = "Rendering"
    PROPS = [
        Property("tileset", "asset", "", "Tileset", asset_type="texture"),
        Property("tile_width", "int", 32, "Tile Width", min=1, max=512),
        Property("tile_height", "int", 32, "Tile Height", min=1, max=512),
        Property("color", "color", Color.white(), "Tint"),
        Property("sorting_layer", "int", -5, "Sorting Layer"),
        Property("order", "int", 0, "Order in Layer"),
        Property("pixel_art", "bool", True, "Pixel Art"),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.tileset = ""
        self.tile_width = 32
        self.tile_height = 32
        self.color = Color.white()
        self.sorting_layer = -5
        self.order = 0
        self.pixel_art = True
        self.visible = True
        self.data: List[List[int]] = []

    # -- grid helpers ---------------------------------------------------------
    @property
    def rows(self) -> int:
        return len(self.data)

    @property
    def columns(self) -> int:
        return max((len(row) for row in self.data), default=0)

    def tile_at(self, col: int, row: int) -> int:
        if 0 <= row < len(self.data) and 0 <= col < len(self.data[row]):
            return int(self.data[row][col])
        return 0

    def set_tile(self, col: int, row: int, value: int) -> None:
        while len(self.data) <= row:
            self.data.append([])
        line = self.data[row]
        while len(line) <= col:
            line.append(0)
        line[col] = int(value)

    def resize(self, columns: int, rows: int) -> None:
        columns = max(1, int(columns))
        rows = max(1, int(rows))
        while len(self.data) < rows:
            self.data.append([])
        del self.data[rows:]
        for row in self.data:
            if len(row) < columns:
                row.extend([0] * (columns - len(row)))
            del row[columns:]

    def clear(self) -> None:
        self.data = []

    def tileset_columns(self, assets) -> int:
        if assets is None or not self.tileset:
            return 1
        width, _height = assets.texture_size(self.tileset)
        return max(1, width // max(1, self.tile_width))

    def world_size(self) -> Vec2:
        return Vec2(
            self.columns * self.tile_width / PIXELS_PER_UNIT,
            self.rows * self.tile_height / PIXELS_PER_UNIT,
        )

    def bounds_local(self) -> Rect:
        size = self.world_size()
        return Rect(0, 0, size.x, size.y)

    def sort_key(self) -> tuple:
        return (self.sorting_layer, self.order)

    def serialize_extra(self) -> dict:
        return {"data": encode_value(self.data)}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        rows = decode_value(data.get("data", []), scene)
        if isinstance(rows, list):
            self.data = [[int(v) for v in row] for row in rows if isinstance(row, list)]


# ---------------------------------------------------------------------------
# Gameplay helpers
# ---------------------------------------------------------------------------

@register_component(category="Gameplay")
class Bobbing(Component):
    """Gently oscillates an object - useful for coins, pickups and platforms."""

    type_name = "Bobbing"
    label = "Bobbing"
    icon = "animation"
    category = "Gameplay"
    PROPS = [
        Property("amplitude", "float", 0.1, "Amplitude", min=0.0, max=10.0, step=0.01),
        Property("speed", "float", 2.5, "Speed", min=0.0, max=30.0, step=0.1),
        Property("phase", "float", 0.0, "Phase", step=0.1),
        Property("horizontal", "bool", False, "Horizontal"),
    ]

    def __init__(self):
        super().__init__()
        self.amplitude = 0.1
        self.speed = 2.5
        self.phase = 0.0
        self.horizontal = False
        self._base = None
        self._time = 0.0

    def on_start(self) -> None:
        self._base = self.transform.position.copy()
        self._time = 0.0

    def update(self, dt: float) -> None:
        if self._base is None:
            self._base = self.transform.position.copy()
        self._time += dt
        offset = math.sin(self._time * self.speed + self.phase) * self.amplitude
        if self.horizontal:
            self.transform.position = Vec2(self._base.x + offset, self._base.y)
        else:
            self.transform.position = Vec2(self._base.x, self._base.y + offset)


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------

@register_component(category="Audio")
class AudioSource(Component):
    type_name = "AudioSource"
    label = "Audio Source"
    icon = "audio"
    category = "Audio"
    PROPS = [
        Property("clip", "asset", "", "Clip", asset_type="audio"),
        Property("volume", "float", 1.0, "Volume", min=0.0, max=1.0, step=0.05),
        Property("loop", "bool", False, "Loop"),
        Property("play_on_start", "bool", True, "Play On Start"),
        Property("mute", "bool", False, "Mute"),
    ]

    def __init__(self):
        super().__init__()
        self.clip = ""
        self.volume = 1.0
        self.loop = False
        self.play_on_start = True
        self.mute = False
        self._handle = None

    def on_start(self) -> None:
        if self.play_on_start:
            self.play()

    def play(self) -> None:
        runtime = getattr(self, "runtime", None)
        if runtime is None or not self.clip or self.mute:
            return
        self._handle = runtime.audio.play(self.clip, self.volume, self.loop)

    def stop(self) -> None:
        if self._handle is not None:
            try:
                self._handle.stop()
            except Exception:
                pass
            self._handle = None


# ---------------------------------------------------------------------------
# Visual scripting
# ---------------------------------------------------------------------------

@register_component(category="Scripting")
class VisualScript(Component):
    type_name = "VisualScript"
    label = "Visual Script"
    icon = "graph"
    category = "Scripting"
    PROPS: List[Property] = []
    editor = "graph"

    def __init__(self):
        super().__init__()
        self.graph = {"format": "pebble.graph/1", "nodes": [], "edges": [], "variables": {}}
        self.runner = None

    def serialize_extra(self) -> dict:
        return {"graph": encode_value(self.graph)}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        graph = decode_value(data.get("graph", {}), scene)
        if isinstance(graph, dict):
            self.graph = graph

    def on_start(self) -> None:
        from .vscript import GraphRunner

        runtime = getattr(self, "runtime", None)
        if runtime is None:
            return
        self.runner = GraphRunner(self, runtime)
        self.runner.start()

    def update(self, dt: float) -> None:
        if self.runner is not None:
            self.runner.update_event()

    def on_collision_enter(self, other, normal, point) -> None:
        if self.runner is not None:
            self.runner.dispatch_collision("collision_enter", other, normal, point)

    def on_collision_exit(self, other) -> None:
        if self.runner is not None:
            self.runner.dispatch_collision("collision_exit", other, Vec2(), Vec2())

    def on_trigger_enter(self, other) -> None:
        if self.runner is not None:
            self.runner.dispatch_collision("trigger_enter", other, Vec2(), Vec2())

    def on_trigger_exit(self, other) -> None:
        if self.runner is not None:
            self.runner.dispatch_collision("trigger_exit", other, Vec2(), Vec2())

    def on_ui_click(self) -> None:
        if self.runner is not None:
            self.runner.dispatch("ui_click", {})


# ---------------------------------------------------------------------------
# Python scripts
# ---------------------------------------------------------------------------

@register_component(category="Scripting")
class ScriptComponent(Component):
    type_name = "Script"
    label = "Python Script"
    icon = "script"
    category = "Scripting"
    PROPS = [
        Property("script", "asset", "", "Script", asset_type="script"),
    ]
    editor = "script"

    def __init__(self):
        super().__init__()
        self.script = ""
        self.values: Dict[str, Any] = {}
        self.behaviour = None
        self._mtime = 0.0

    def on_start(self) -> None:
        import importlib

        from . import scripting

        if not self.script:
            return
        runtime = getattr(self, "runtime", None)
        project_dir = ""
        if runtime is not None and runtime.assets is not None:
            project_dir = runtime.assets.root
        try:
            cls = scripting.load_script_class(self.script, project_dir)
            if cls is None:
                if runtime is not None:
                    runtime.report_error(f"Could not load script: {self.script}")
                return
            behavior = cls()
            behavior.game_object = self.game_object
            behavior.component = self
            behavior.runtime = runtime
            behavior.scene = self.scene
            behavior.values = self.values
            behavior.start()
            self.behaviour = behavior
        except Exception as exc:  # pragma: no cover - user code errors
            if runtime is not None:
                runtime.report_error(f"Script error in {self.script}: {exc}")
            else:
                import traceback

                traceback.print_exc()

    def update(self, dt: float) -> None:
        if self.behaviour is not None:
            try:
                self.behaviour.update(dt)
            except Exception as exc:
                runtime = getattr(self, "runtime", None)
                if runtime is not None:
                    runtime.report_error(f"Update error in {self.script}: {exc}")
                    self.behaviour = None

    def late_update(self, dt: float) -> None:
        if self.behaviour is not None:
            try:
                self.behaviour.late_update(dt)
            except Exception:
                pass

    def on_collision_enter(self, other, normal, point) -> None:
        if self.behaviour is not None:
            self.behaviour.on_collision_enter(other, normal, point)

    def on_collision_exit(self, other) -> None:
        if self.behaviour is not None:
            self.behaviour.on_collision_exit(other)

    def on_trigger_enter(self, other) -> None:
        if self.behaviour is not None:
            self.behaviour.on_trigger_enter(other)

    def on_trigger_exit(self, other) -> None:
        if self.behaviour is not None:
            self.behaviour.on_trigger_exit(other)

    def on_destroy(self) -> None:
        if self.behaviour is not None:
            try:
                self.behaviour.on_destroy()
            except Exception:
                pass

    def on_ui_click(self) -> None:
        if self.behaviour is not None:
            self.behaviour.on_ui_click()

    def serialize_extra(self) -> dict:
        return {"values": encode_value(self.values)}

    def deserialize_extra(self, data: dict, scene=None) -> None:
        values = decode_value(data.get("values", {}), scene)
        self.values = values if isinstance(values, dict) else {}

    def dynamic_properties(self) -> List[Property]:
        """Properties declared by the user's script class."""
        from . import scripting

        if not self.script:
            return []
        try:
            cls = scripting.peek_script_class(self.script, self.scene.path or "")
        except Exception:
            return []
        if cls is None:
            return []
        declared = getattr(cls, "properties", None)
        if not isinstance(declared, dict):
            return []
        props: List[Property] = []
        for name, default in declared.items():
            if isinstance(default, bool):
                prop = Property(name, "bool", default)
            elif isinstance(default, int):
                prop = Property(name, "int", default)
            elif isinstance(default, float):
                prop = Property(name, "float", default, step=0.1)
            elif isinstance(default, Color):
                prop = Property(name, "color", default)
            elif isinstance(default, Vec2):
                prop = Property(name, "vec2", default)
            elif isinstance(default, str):
                prop = Property(name, "str", default)
            else:
                prop = Property(name, "str", str(default))
            props.append(prop)
        return props
