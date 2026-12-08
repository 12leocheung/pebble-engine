# Python scripting guide

This page is the short, practical guide. For every class, field and method — components,
input, physics queries, UI, spawning and math — see the
[Python API reference](python-api.md).

Scripts live in `scripts/*.py` and are attached with **Python Script** components.
Declare `properties` to expose values in the Inspector; they are stored per component
and survive saving.

```python
from pebble import Behaviour, Vec2, RigidBody

class Spinner(Behaviour):
    properties = {"speed": 90.0, "clockwise": True}

    def update(self, dt):
        direction = 1 if self.values["clockwise"] else -1
        self.transform.rotation += self.values["speed"] * direction * dt
```

## Supported property types

| Python value | Inspector editor |
| --- | --- |
| `float` | Number field with drag/arrow steps |
| `int` | Integer field |
| `bool` | Checkbox |
| `str` | Text field |
| `Vec2` | X/Y fields |
| `Color` | Color picker with alpha |

## Lifecycle

```python
class Enemy(Behaviour):
    properties = {"health": 3, "speed": 2.0}

    def start(self):
        self.body = self.get_component(RigidBody)
        self.start_position = self.position.copy()

    def update(self, dt):
        direction = (self.find("Player").transform.world_position - self.position)
        self.body.velocity = direction.normalized() * self.values["speed"]

    def late_update(self, dt):
        pass

    def on_collision_enter(self, other, normal, point):
        if other.tag == "Bullet":
            self.values["health"] -= 1
            self.destroy(other)
            if self.values["health"] <= 0:
                self.destroy()

    def on_trigger_enter(self, other):
        self.log("entered trigger", other.name)

    def on_ui_click(self):
        self.log("button clicked")

    def on_destroy(self):
        pass
```

`dt` is in seconds and respects `Runtime.time_scale`; the simulation uses a fixed 60 Hz
physics step with interpolation of component updates.

## Input

Key names are lowercase: `"a"`–`"z"`, `"0"`–`"9"`, `"space"`, `"left"`, `"right"`,
`"up"`, `"down"`, `"enter"`, `"esc"`, `"shift"`, `"ctrl"`, `"alt"`, `"tab"`,
`"backspace"`, `"delete"`, `"f1"`–`"f12"`.

```python
self.input.key("d")              # held
self.input.key_down("space")     # pressed this frame
self.input.key_up("space")       # released this frame
self.input.axis("a", "d")        # -1, 0 or 1
self.input.axis2d("a", "d", "w", "s")
self.input.mouse_position        # screen pixels
self.input.mouse_world_position  # world units
self.input.mouse_button(0)       # 0 left, 1 right, 2 middle
self.input.mouse_button_down(0)
self.input.mouse_delta           # pixels since last frame
self.input.lock_mouse(True)      # capture the pointer (Esc gives it back)
self.input.mouse_locked          # True while the view holds it
```

## Physics

```python
body = self.get_component(RigidBody)
body.velocity = Vec2(3, 0)
body.grounded            # read-only, set by the solver
body.apply_impulse(Vec2(0, -300))
body.sleeping = False    # wake it after teleporting
body.max_speed = 40      # optional clamp
```

`RigidBody` fields: `body_type` (`"dynamic"`, `"kinematic"`, `"static"`), `mass`,
`gravity_scale`, `velocity`, `angular_velocity`, `friction`, `restitution`,
`linear_damping`, `angular_damping`, `freeze_rotation`.

Collider fields: `offset`, `is_trigger`; box colliders add `size`, circle colliders add
`radius`. Collider size is in world units and respects object scale.

Raycasts:

```python
hit = self.raycast(self.position, Vec2(0, 1), 8.0)
if hit is not None:
    self.log(hit.game_object.name, "at", hit.point, "distance", hit.distance)
```

## Spawning, prefabs and scene changes

```python
self.spawn("assets/coin.pebbleprefab", self.position + Vec2(0, -1))
self.destroy(other_object)

camera = self.camera()
camera.shake(0.3, 0.35)

self.runtime.request_scene("scenes/Level2.pebblescene")
self.runtime.quit()
```

Save an object as a prefab in the editor, then reference its project-relative path.

## Audio

```python
self.play_sound("assets/jump.wav", 0.5)
self.audio.play("assets/music.ogg", volume=0.4, loop=True)
```

## Time and utilities

```python
self.time.delta_time
self.time.time
self.runtime.time_scale = 0.5   # slow motion (0.0 pauses simulation time)
self.time.frame_count

from pebble import clamp, lerp, move_towards, wrap_angle
```

## Editor integration

- `self.values` is the dictionary shown in the Inspector; read and write it at runtime.
- Scripts reload on the next Play after the file is saved.
- Errors are caught per component and reported to the Console; one broken script does
  not take down the game loop.
- `print()` output goes to the Console.

## Patterns

### Health with invulnerability window

```python
class Health(Behaviour):
    properties = {"max_health": 100, "invulnerable_time": 1.0}

    def start(self):
        self.health = self.values["max_health"]
        self.cooldown = 0.0

    def update(self, dt):
        self.cooldown = max(0.0, self.cooldown - dt)

    def on_collision_enter(self, other, normal, point):
        if self.cooldown > 0:
            return
        self.health -= 10
        self.cooldown = self.values["invulnerable_time"]
        if self.health <= 0:
            self.destroy()
```

### Follow camera target

The Camera component already supports a follow target with smoothing (Inspector:
**Follow Target**). For custom behaviour, move the camera's transform in
`late_update`; the runtime copies it into the active camera each frame.

### Persistent score across scenes

Visual scripts use a **global** variable scope. From Python, use
`self.runtime.variables["score"]`; it lives for the whole game session.

### Pausing the game

`self.runtime.paused = True` stops the fixed loop. The editor also exposes Pause (F6)
and single-frame Step (F7) while play-testing.
