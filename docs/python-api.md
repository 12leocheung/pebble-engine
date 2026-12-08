# Pebble Python API reference

Pebble has its own scripting API. Scripts are ordinary Python classes that subclass
`pebble.Behaviour` and are attached to objects with a **Python Script** component.
Nothing here is pygame or Unity: every class below ships with Pebble, runs inside the
engine's fixed-step loop, and saves with the scene.

If you only read one section, read [Lifecycle](#lifecycle) and
[Behaviour](#behaviour) — everything else is library detail.

- [How a script runs](#how-a-script-runs)
- [Behaviour](#behaviour)
- [Properties and the Inspector](#properties-and-the-inspector)
- [Lifecycle](#lifecycle)
- [Input](#input)
- [Time](#time)
- [Physics](#physics)
- [Rendering components](#rendering-components)
- [Audio](#audio)
- [Game objects and scenes](#game-objects-and-scenes)
- [UI](#ui)
- [Math](#math)
- [3D helpers](#3d-helpers)
- [Names available without imports](#names-available-without-imports)
- [A complete example](#a-complete-example)
- [Debugging and gotchas](#debugging-and-gotchas)

---

## How a script runs

1. Put a `.py` file in the project's `scripts/` folder.
2. Add a **Python Script** component to an object and pick the file in the Inspector.
3. Press Play.

Pebble loads the file, looks for a `Behaviour` subclass, and creates **one instance per
component**. If the file name matches the class name (ignoring case) that class is used;
otherwise the first `Behaviour` subclass in the file is used.

- Scripts are reloaded on the next Play after the file is saved.
- Exceptions inside a script are caught per component and printed to the Console with the
  object and component name. One broken script does not stop the game.
- `print()` output goes to the Console panel.
- Each script instance has its own attributes. Shared state belongs in
  `self.runtime.variables` (see [variables](#runtime)) or on a component.

---

## Behaviour

`Behaviour` is the base class. Subclass it and override the hooks you care about.

| Member | Type | Meaning |
| --- | --- | --- |
| `self.game_object` | `GameObject` | The object this component is attached to |
| `self.component` | `ScriptComponent` | The component that owns this instance |
| `self.runtime` | `Runtime` | The live game session |
| `self.scene` | `Scene` | The running scene |
| `self.transform` | `Transform` | Shortcut for `self.game_object.transform` |
| `self.position` | `Vec2` | World position; readable and writable |
| `self.values` | `dict` | Inspector values for this component (see below) |
| `self.component.enabled` | `bool` | Set to `False` to stop this script's updates |
| `self.input` | `_InputProxy` | Input helper bound to this runtime |
| `self.time` | `TimeState` | Clock for this session |
| `self.audio` | `AudioSystem` | Music and sound effects |
| `self.assets` | `AssetDatabase` | Texture sizes and file lookups |

| Method | Returns | Meaning |
| --- | --- | --- |
| `get_component(cls)` | component or `None` | First component of that type |
| `get_components(cls)` | `list` | All components of that type |
| `find(name)` | `GameObject` or `None` | Search the running scene by name |
| `find_with_tag(tag)` | `GameObject` or `None` | First object with that tag |
| `find_objects_with_tag(tag)` | `list` | Every object with that tag |
| `log(*args)` | — | Console message (joined with spaces) |
| `spawn(prefab_path, position, parent=None)` | `GameObject` | Instantiate a `.pebbleprefab` |
| `instantiate(game_object)` | `GameObject` | Clone a scene object at runtime |
| `destroy(obj=None)` | — | Queue an object (default: this one) for removal |
| `play_sound(clip, volume=1.0)` | — | Fire-and-forget sound effect |
| `camera()` | `Camera` or `None` | The active camera |
| `screen_to_world(point)` | `Vec2` | Pixels to world units |
| `world_to_screen(point)` | `Vec2` | World units to pixels |
| `raycast(origin, direction, distance=100.0)` | `RaycastHit` or `None` | Physics ray test |

`self.transform` is the usual way to move things:

```python
self.transform.position += Vec2(1, 0) * dt        # local position
self.transform.world_position = Vec2(0, 0)        # account for parents
self.transform.rotation += 90 * dt                # degrees, clockwise
self.transform.scale = Vec2(2, 1)
self.transform.look_at(target_position)
```

Transform also exposes `world_rotation`, `world_scale`, `forward`, `right`,
`local_to_world(point)`, `world_to_local(point)`, `translate(delta)` and `rotate(deg)`.

---

## Properties and the Inspector

Declare a `properties` dict on the class. Pebble shows the *declared defaults* in the
Inspector and stores the *edited values* per component, so two enemies can have different
speeds while sharing one script.

```python
from pebble import Behaviour

class Turret(Behaviour):
    properties = {
        "fire_rate": 1.5,          # float -> number field
        "damage": 10,              # int   -> integer field
        "homing": True,            # bool  -> checkbox
        "label": "Sentry",         # str   -> text field
        "muzzle_offset": Vec2(0, -12),   # Vec2  -> X/Y fields
        "laser_color": Color.from_hex("#ff5a5a"),  # Color -> picker with alpha
    }
```

| Python default | Inspector editor |
| --- | --- |
| `float` | Drag/spin number field (0.1 steps) |
| `int` | Integer field |
| `bool` | Checkbox |
| `str` | Text field |
| `Vec2` | X / Y fields |
| `Color` | Color picker with alpha |

Read with `self.values["damage"]`. Writing is supported too:

```python
self.values["damage"] += 1   # reflected in the Inspector while playing
```

Values are saved in the scene file. Changing the dict in code adds the new key with its
default the next time the component is inspected; existing saved values are kept.

---

## Lifecycle

```python
class Enemy(Behaviour):
    def start(self):
        """Once, before the first update."""
        self.health = 3

    def update(self, dt):
        """Every frame. dt is in seconds and already scaled by time_scale."""

    def late_update(self, dt):
        """After update and after the physics step - good for cameras."""

    def on_collision_enter(self, other, normal, point):
        """A solid contact started. other is a GameObject."""

    def on_collision_exit(self, other):
        """A solid contact ended."""

    def on_trigger_enter(self, other):
        """Entered a collider marked Is Trigger."""

    def on_trigger_exit(self, other):
        """Left a trigger."""

    def on_ui_click(self):
        """A Canvas button on this object was clicked."""

    def on_destroy(self):
        """The object is being removed - release anything you hold."""
```

Order inside one frame:

1. `input` state is updated from the OS.
2. Fixed physics steps (default 60 Hz, up to `runtime.max_fixed_steps` per frame):
   bodies integrate, contacts resolve, collision and trigger events are dispatched.
3. `update(dt)` for every enabled script.
4. `late_update(dt)` for every enabled script.
5. Rendering.

Consequences worth knowing:

- `update` runs once per rendered frame, not once per physics step. Use `RigidBody`
  velocity for movement that must stay stable at low frame rates.
- `dt` can be large after a hitch. Clamp your own speeds rather than assuming 1/60.
- `RigidBody.grounded` is only meaningful after at least one physics step.

---

## Input

`self.input` polls state. Key names are lowercase: `"a"`–`"z"`, `"0"`–`"9"`, `"space"`,
`"left"`, `"right"`, `"up"`, `"down"`, `"enter"`, `"esc"`, `"shift"`, `"ctrl"`, `"alt"`,
`"tab"`, `"backspace"`, `"delete"`, `"f1"`–`"f12"`.

| Call | Returns |
| --- | --- |
| `self.input.key("d")` | `True` while held |
| `self.input.key_down("space")` | `True` on the frame it went down |
| `self.input.key_up("space")` | `True` on the frame it was released |
| `self.input.axis("a", "d")` | `-1.0`, `0.0` or `1.0` |
| `self.input.axis2d("a", "d", "w", "s")` | `Vec2` |
| `self.input.mouse_position` | `Vec2` in screen pixels |
| `self.input.mouse_world_position` | `Vec2` in world units |
| `self.input.mouse_delta` | `Vec2` pixels since last frame |
| `self.input.mouse_button(0)` | `True` while held (0 left, 1 right, 2 middle) |
| `self.input.mouse_button_down(0)` | `True` on the press frame |
| `self.input.lock_mouse(True)` | Capture the pointer for mouse look (`False` gives it back) |
| `self.input.mouse_locked` | `True` while the view holds the pointer |

For the rest of the input surface use the underlying object, e.g.
`self.runtime.input.mouse_button_up(0)`, `self.runtime.input.scroll_delta` (wheel) or
`self.runtime.input.text_input` (characters typed this frame, useful for name entry).

Mouse clicks on UI are consumed before gameplay: a script does not receive
`mouse_button_down` for a click that a Canvas button handled.

---

## Time

`self.time` is a `TimeState`:

| Field | Meaning |
| --- | --- |
| `delta_time` | Seconds since last frame, multiplied by `time_scale` |
| `unscaled_delta_time` | Real seconds since last frame |
| `time` | Seconds since Play started, scaled |
| `frame_count` | Frames rendered this session |
| `fixed_delta_time` | Physics step length (`1/60` by default) |
| `fps` | Smoothed frames per second |
| `time_scale` | Global multiplier |

```python
self.runtime.time_scale = 0.35      # slow motion
self.runtime.time_scale = 0.0       # freeze simulation time
self.runtime.paused = True          # stop ticking entirely
```

`paused` stops the loop; `time_scale` keeps it running with smaller steps, which is what
you usually want for hit-stop and slow-motion effects.

---

## Physics

### RigidBody

| Field | Default | Meaning |
| --- | --- | --- |
| `body_type` | `"dynamic"` | `"dynamic"`, `"kinematic"` or `"static"` |
| `mass` | `1.0` | Heavier bodies push lighter ones |
| `gravity_scale` | `1.0` | Multiplier on scene gravity |
| `velocity` | `Vec2(0, 0)` | World units per second |
| `angular_velocity` | `0.0` | Degrees per second |
| `friction` | `0.4` | `0`–`1` |
| `restitution` | `0.0` | Bounciness, `0`–`1` |
| `linear_damping` | `0.0` | Velocity bleed per second |
| `angular_damping` | `2.0` | Spin bleed per second |
| `freeze_rotation` | `False` | Lock rotation |
| `grounded` | read-only | Set by the solver after a contact below the body |
| `sleeping` | read/write | Sleeping bodies skip integration; wake before teleporting |
| `max_speed` | `0.0` | Optional clamp, `0` disables it |

```python
body = self.get_component(RigidBody)
body.velocity = Vec2(self.input.axis("a", "d") * 6.0, body.velocity.y)
if self.input.key_down("space") and body.grounded:
    body.velocity = Vec2(body.velocity.x, -9.0)
body.apply_impulse(Vec2(0, -4))     # instant kick, mass aware
body.add_force(Vec2(2, 0))          # short impulse, handy for wind and jets
```

`grounded` is cleared when nothing is below the collider, so a jump check that also tests
`body.grounded` will not double-jump by accident.

### Colliders

| Type | Fields |
| --- | --- |
| `BoxCollider` | `size` (`Vec2`, local units), `offset`, `is_trigger`, `depth` |
| `CircleCollider` | `radius`, `offset`, `is_trigger`, `depth` |

Both expose `world_center()`, `bounds()`, `contains_point(p)`, `size_vec()`, and boxes add
`world_points()`, circles `world_radius()`. Shape size is independent of the sprite: you
can have a 2x2 collider under a 64x64 image and the image is not scaled.

`offset` is in the object's local space, so it follows rotation and scale.

`depth` gives a collider a 3D footprint: physics solves on XY, but a pair only exists
while the two objects are within half of each other's depth in Z. That applies to **solids
and triggers** alike, so a wall 1 unit deep stops blocking as soon as you step behind it,
and a pickup only fires when you line up with it. Leave it at `0` on either side for the
plain 2D behaviour, where overlapping in XY is enough. The 3D Blocks template sets real
depths on the ground (56), the decks (9), the player (0.6), the coins, spikes and goal, so
you can step around anything shallow in third person.

### Raycasts

```python
hit = self.raycast(self.position, Vec2(0, 1), 12.0)
if hit is not None:
    self.log(hit.game_object.name, "at", hit.point, "distance", hit.distance)
    if hit.game_object.tag == "Enemy":
        hit.game_object.get_component(EnemyScript)  # or whatever you attached
```

`RaycastHit` fields: `game_object`, `collider`, `point`, `normal`, `distance`.
`direction` is normalised for you; `distance` is in world units; the object that cast the
ray is ignored.

### Collision callbacks

`on_collision_enter(self, other, normal, point)` fires when a solid contact begins.
`normal` points from the other object towards you; `point` is the contact position in world
units. Trigger colliders call `on_trigger_enter` / `on_trigger_exit` instead and never
block movement.

---

## Rendering components

Scripts can read and change components at runtime. Properties marked "Inspector" are also
editable in the editor.

### SpriteRenderer

| Field | Meaning |
| --- | --- |
| `sprite` | Project-relative texture path, e.g. `"assets/hero.png"` |
| `color` | Tint (`Color`, including alpha) |
| `size` | Pixel size override; `Vec2(0, 0)` keeps the texture size |
| `pivot` | `Vec2(0.5, 0.5)` is centred; `(0, 0)` is bottom-left style anchoring |
| `flip_x`, `flip_y` | Mirror the image without scaling |
| `sorting_layer`, `order` | Draw order, lower layers draw first |
| `pixel_art` | Nearest-neighbour filtering |
| `draw_mode` | `"simple"`, `"sliced"` (9-slice UI panels) or `"tiled"` |
| `slice_border` | 9-slice border in pixels |
| `visible` | Hide without disabling the component |

`renderer.world_size(assets)` returns the drawn size in world units — useful for aligning a
collider or spawning things at the sprite's edge.

### SpriteAnimator

| Method | Meaning |
| --- | --- |
| `play(name, restart=False)` | Switch clip; `restart=True` rewinds |
| `stop()` | Freeze on the current frame |
| `clip_names()` | Clip names in order |
| `get_clip(name)` | Clip dict or `None` |
| `add_clip(name, frames, fps=10.0, loop=True)` | Create or replace a clip |
| `ensure_clip(name)` | Get or create a clip |

Clips live on the component and are saved with the scene. Author them in the Inspector
(**Manage Animation Clips...**) or from code:

```python
anim = self.get_component(SpriteAnimator)
anim.add_clip("Run", ["assets/run_1.png", "assets/run_2.png"], fps=12)
anim.play("Run")
```

`clip` is the current clip name, `speed` scales playback, `playing` pauses it.

### TextRenderer

`text`, `font`, `size` (px), `color`, `bold`, `italic`, `align` (`"left"`, `"center"`,
`"right"`), `width` (wrap width in pixels, `0` = no wrap), `line_spacing`, `sorting_layer`,
`order`, `visible`.

### ShapeRenderer

`shape` (`"rectangle"`, `"circle"`, `"line"`, `"polygon"`), `color`, `size`, `radius`,
`filled`, `line_width`, sorting fields. Rectangles are centred on the object; circles use
`radius` in world units; polygons use the `points` list of local `Vec2`.

### MeshRenderer

`mesh` (`"box"`, `"floor"`, `"cylinder"`, `"wedge"` or `"pyramid"`), `color`, `size`
(`Vec2`, world units), `depth` (Z extent), `segments` (cylinder sides), `yaw` (degrees
around the vertical axis), `shaded`, `outline`, `shadow`, `shadow_strength`, sorting
fields. `world_size()` returns the drawn width and height in world units.

A cylinder stands on its Y axis, so equal `size.x` and `depth` give a round column; a wedge
is a five-sided ramp that climbs towards local `-X`; a pyramid climbs to a point over its
centre, which makes it a spike (set `yaw = 45` to square it up with the axes). Shadows are
cast along the scene's `DirectionalLight` onto the plane the mesh's base sits on, so they
follow the light when it turns.

```python
box = self.get_component(MeshRenderer)
box.yaw += 60 * dt                                   # spin around its own axis
box.color = Color.from_hex("#e8a15c")
```

A mesh is geometry only. Add a `BoxCollider` of the same `size` to the object to make it
solid — the visible box and the collider then match exactly.

### DirectionalLight

`yaw`, `elevation` (90 = straight overhead), `color`, `intensity`, `ambient`. The first
enabled light in the scene lights every mesh; `to_light()` returns the renderer-facing
`Light3D` if you need to shade something yourself.

### ParticleEmitter

`emitting`, `rate` (per second), `burst`, `lifetime`, `lifetime_variance`, `speed`,
`speed_variance`, `angle`, `spread`, `gravity`, `start_size`, `end_size`, `start_color`,
`end_color`, `max_particles`, `local_space`, sorting fields, plus `emit(count)`.

```python
self.get_component(ParticleEmitter).emit(12)   # one-shot puff
```

### Tilemap

`tileset`, `tile_width`, `tile_height`, `color`, sorting fields, `data` (list of rows of
tile indices), `tile_at(col, row)`, `set_tile(col, row, value)`, `resize(cols, rows)`,
`world_size()`.

### Camera

`primary`, `background`, `ortho_height`, `zoom`, `target`, `target_offset`,
`follow_smoothing`, `follow_x`, `follow_y`, `follow_z`, and
`shake(strength=0.3, duration=0.3)`.

3D mode fields: `projection` (`"perspective"` / `"orthographic"`), `field_of_view`
(degrees), `distance`, `yaw`, `pitch` (degrees, positive looks down). They are ignored by
2D scenes and save with the component.

```python
camera = self.camera()
camera.shake(0.25, 0.2)
camera.pitch = 22.0          # only matters in 3D scenes
```

### 3D helpers

A scene in 3D mode has `scene.render_mode == "3d"`, and `transform.position_z` is its
depth (0 is the ordinary 2D plane; negative is closer to the camera). Children inherit
it as `transform.world_z`.

| Member | Meaning |
| --- | --- |
| `transform.position_z` | Local depth, saved with the object |
| `transform.world_z` | Total depth including parents (read-only) |
| `runtime.camera3d` | Live `Camera3D`: `eye`, `focus`, `yaw`, `pitch`, `distance`, `projection` |
| `runtime.camera3d.project(Vec3(x, y, z))` | `(screen_x, screen_y, depth)`, or `None` behind the camera |
| `runtime.camera3d.screen_to_plane(Vec2(x, y))` | World point under the mouse on the z = 0 plane |
| `Vec3(x, y, z)` | 3D vector used for camera maths (injected into every script, also `from pebble import Vec3`) |

```python
from pebble import Vec3

class Float3D(Behaviour):
    def update(self, dt):
        self.transform.position_z = math.sin(self.runtime.time.time) * 2.0
        marker = self.runtime.camera3d.project(
            Vec3(self.transform.world_position.x, self.transform.world_position.y,
                 self.transform.world_z))
        if marker is not None:
            print("on screen at", round(marker[0]), round(marker[1]))
```

Note: collision and physics keep using X/Y only; Z is a rendering axis. See
[3D mode](3d.md) for the full guide.

---

## Audio

```python
self.play_sound("assets/coin.wav", 0.6)          # quick effect
self.audio.play("assets/hit.ogg", volume=0.8, loop=False)
self.audio.play_music("assets/theme.ogg", volume=0.4, loop=True)
self.audio.stop_music()
self.audio.stop_all()
self.audio.set_master_volume(0.7)
```

`play_sound` and `audio.play` take project-relative paths. Missing or unsupported files are
skipped silently at runtime (a Console warning appears while editing).

`AudioSource` components add Inspector-exposed `clip`, `volume`, `loop`, `play_on_start`,
`mute`, plus `play()` and `stop()`.

---

## Game objects and scenes

### GameObject

| Field / method | Meaning |
| --- | --- |
| `name`, `tag`, `layer` | Identity and filtering |
| `active` | `False` disables the object and its children |
| `active_in_hierarchy` | Read-only; accounts for parents |
| `alive` | `False` once destruction is queued |
| `transform` | `Transform` component |
| `components`, `children`, `parent`, `scene` | Structure |
| `get_component(cls)`, `get_components(cls)`, `has_component(cls)` | Lookup |
| `add_component(cls_or_instance)` | Attach at runtime |
| `remove_component(component)` | Detach at runtime |
| `set_parent(parent, keep_world=True)` | Reparent, preserving world transform |
| `find(name)`, `find_with_tag(tag)` | Search this subtree |
| `iter_self_and_children()` | Generator over the subtree |
| `destroy()` | Queue removal at the end of the frame |

### Scene

| Method | Meaning |
| --- | --- |
| `find(name)`, `find_with_tag(tag)` | Search the whole scene |
| `find_all_with_tag(tag)` | List of matches |
| `find_by_id(id)` | Lookup by saved id |
| `iter_objects()`, `all_objects()` | Iterate every object |
| `create_object(name, parent=None)` | Add an empty object |
| `remove_object(obj)` | Remove immediately |
| `camera()` | The primary camera component |
| `background`, `gravity` | Scene-wide settings |

### Spawning

```python
bullet = self.spawn("assets/bullet.pebbleprefab", self.position + self.transform.forward)
bullet.tag = "Bullet"

clone = self.instantiate(self.game_object)   # duplicate the current object
clone.position = self.position + Vec2(2, 0)
```

Save a prefab from the Hierarchy (**Save as Prefab**) or the Scene context menu. The path is
project-relative; the runtime loads and caches prefab files.

### Destroying

```python
self.destroy(other_object)   # queue for removal
self.destroy()               # remove this object at the end of the frame
```

Removal happens after the current update pass, so it is safe to destroy inside a collision
callback. `on_destroy` runs for each component before the object leaves the scene.

### Runtime

| Member | Meaning |
| --- | --- |
| `runtime.scene` | Running scene |
| `runtime.variables` | Dict shared by scripts and visual scripts for the whole session |
| `runtime.time_scale`, `runtime.paused` | Simulation speed and pause |
| `runtime.schedule(delay, callback)` | Run a callable after `delay` seconds of game time |
| `runtime.request_scene(path)` | Switch scene at the end of the frame |
| `runtime.quit()` | Close the game (player) or stop play mode (editor) |
| `runtime.find(name)`, `runtime.find_with_tag(tag)` | Scene lookups |
| `runtime.spawn_prefab(path, position, parent=None)` | Prefab spawn without a behaviour |
| `runtime.viewport` | `(width, height)` in pixels |
| `runtime.capture_frame()` | `QImage` of the current frame (tools and tests) |
| `runtime.camera3d` | Perspective camera of a 3D scene (see [3D helpers](#3d-helpers)) |

```python
self.runtime.variables["score"] = self.runtime.variables.get("score", 0) + 10
self.runtime.schedule(1.5, lambda: self.runtime.request_scene("scenes/Level2.pebblescene"))
```

---

## UI

UI lives on a **Canvas** object and is laid out in canvas pixels, independent of the game
camera. Children of a Canvas can use `UIPanel`, `UIImage`, `UIText` and `UIButton`.

| Component | Key fields |
| --- | --- |
| `Canvas` | `reference` (`Vec2`, default 1920x1080), `scale_mode` (`"fit_height"`, `"fit_width"`, `"expand"`, `"stretch"`), `sorting_order`, `visible` |
| `UIPanel` | `size`, `color`, `border_color`, `border_width`, `corner_radius`, `blocks_input` |
| `UIImage` | `sprite`, `size`, `color`, `preserve_aspect`, `pixel_art`, `round_corners` |
| `UIText` | `text`, `font`, `font_size`, `color`, `bold`, `italic`, `align`, `vertical_align`, `wrap`, `shadow` |
| `UIButton` | `label`, `font_size`, normal/hover/pressed colors, `text_color`, `corner_radius`, `border_width`, `border_color`, `interactable` |

Every element also has `anchor` (`"top_left"`, `"top_center"`, `"center"`, `"bottom_right"`
and the rest of the nine-position set), `offset` in canvas pixels, `size`, `visible` and
`opacity`. Position is resolved from the anchor plus offset, so a button anchored to
`bottom_right` with offset `Vec2(-40, -40)` stays 40 px from that corner at any resolution.

A click calls `on_ui_click()` on **every enabled component** of the button's object, so a
`Behaviour` on the same object can handle it:

```python
class PlayButton(Behaviour):
    def on_ui_click(self):
        self.runtime.request_scene("scenes/Level1.pebblescene")
```

---

## Math

### Vec2

Mutable, value-returning. All operators (`+ - * /`, unary `-`, `abs`) work with numbers and
other vectors.

| Method | Meaning |
| --- | --- |
| `length()`, `length_squared()` | Magnitude |
| `normalized()` | Unit vector (`Vec2()` for zero length) |
| `distance_to(other)` | Distance |
| `dot(other)`, `cross(other)` | Dot and 2D cross product |
| `lerp(other, t)` | Interpolate |
| `rotated(degrees)` | Rotate clockwise |
| `angle_deg()` | Direction in degrees |
| `perpendicular()` | 90° turn |
| `clamped_length(max)`, `scaled(factor)` | Scaling helpers |
| `moved_towards(target, max_delta)` | Step without overshoot |
| `project(onto)`, `reflect(normal)` | Projection and bounce |
| `copy()`, `to_tuple()`, `to_list()` | Copies and conversions |

Statics: `Vec2.zero()`, `one()`, `up()`, `down()`, `left()`, `right()`,
`from_angle(deg, length)`, `from_any(value)`.

### Color

`Color(r, g, b, a=1.0)` with float channels, `Color.from_hex("#ff8800")`,
`with_alpha(a)`, `lerp(other, t)`, `to_hex()`.

### Rect

`Rect(x, y, w, h)` with `left`, `top`, `right`, `bottom`, `center`, `size`,
`contains(point)`, `overlaps(other)`, `expanded(amount)`, `union(other)`, `corners()`, and
statics `from_center(center, size)`, `from_points(points)`.

### Helpers

`clamp(v, low, high)`, `lerp(a, b, t)`, `inv_lerp(a, b, v)`, `smoothstep(e0, e1, v)`,
`move_towards(current, target, max_delta)`, `wrap_angle(deg)`, `angle_delta(a, b)`,
`sign(v)`.

---

## Names available without imports

Pebble injects the common names into every script, so `from pebble import ...` is optional:

`Behaviour`, `Vec2`, `Vec3`, `Color`, `RigidBody`, `BoxCollider`, `CircleCollider`, `Collider`,
`SpriteRenderer`, `SpriteAnimator`, `TextRenderer`, `ShapeRenderer`, `ParticleEmitter`,
`Tilemap`, `Camera`, `AudioSource`, `VisualScript`, `ScriptComponent`, `Canvas`, `UIPanel`,
`UIImage`, `UIText`, `UIButton`, `math`, `random`.

Anything else comes from the package:

```python
from pebble import Rect, clamp, lerp, smoothstep
```

---

## A complete example

Three scripts for a small collect-the-coins game.

**`scripts/PlayerController.py`**

```python
class PlayerController(Behaviour):
    properties = {
        "move_speed": 6.0,
        "jump_speed": 11.0,
        "coyote_time": 0.1,
    }

    def start(self):
        self.body = self.get_component(RigidBody)
        self.anim = self.get_component(SpriteAnimator)
        self.air_time = 0.0
        self.spawn = self.position

    def update(self, dt):
        direction = self.input.axis("a", "d")
        self.body.velocity.x = direction * self.values["move_speed"]
        if direction:
            self.transform.scale.x = 1 if direction > 0 else -1

        self.air_time = 0.0 if self.body.grounded else self.air_time + dt
        if self.input.key_down("space") and self.air_time <= self.values["coyote_time"]:
            self.body.velocity.y = -self.values["jump_speed"]
            self.play_sound("assets/jump.wav", 0.4)

        if self.anim is not None:
            self.anim.play("Run" if abs(direction) > 0.1 else "Idle")

    def on_trigger_enter(self, other):
        if other.tag == "Coin":
            self.runtime.variables["score"] = self.runtime.variables.get("score", 0) + 1
            self.play_sound("assets/coin.wav", 0.5)
            self.destroy(other)

    def on_collision_enter(self, other, normal, point):
        if other.tag == "Hazard":
            self.position = self.spawn
            self.body.velocity = Vec2(0, 0)
```

**`scripts/Hud.py`** — a text object that follows the score.

```python
class Hud(Behaviour):
    properties = {"prefix": "Coins: "}

    def start(self):
        self.text = self.get_component(TextRenderer)

    def late_update(self, dt):
        self.text.text = self.values["prefix"] + str(self.runtime.variables.get("score", 0))
```

**`scripts/ReloadButton.py`**

```python
class ReloadButton(Behaviour):
    def on_ui_click(self):
        self.runtime.variables["score"] = 0
        self.runtime.request_scene(self.scene.path)
```

Notes on the example:

- Movement uses `RigidBody.velocity` so physics stays consistent at any frame rate.
- `scale.x = -1` flips the art; the collider follows because it is a child shape in local
  space.
- The HUD reads global state in `late_update` so it shows the value after gameplay ran.
- `scene.path` is the project-relative scene file, which makes the reload button reusable.

---

## Debugging and gotchas

**World units.** The world is measured in units; `PIXELS_PER_UNIT` is 100. A 64x64 sprite
is 0.64 units wide. Y grows downwards, rotation is clockwise, and `Vec2(0, -1)` is up.

**dt is seconds.** Multiply speeds by `dt` only when you integrate manually. Setting a
velocity does not need `dt`.

**`values` versus attributes.** `self.values` holds Inspector values. Plain attributes
(`self.health`) are runtime-only and reset on Play — that is usually what you want.

**Grounded timing.** `RigidBody.grounded` updates during the physics step. Checking it in
`start` always returns `False`.

**Destroyed objects.** After `destroy(obj)`, `obj.alive` is `False` and the object is
removed at the end of the frame. Cache re-fetched references (`self.find("Player")`) rather
than holding stale ones across scene switches.

**UI clicks.** `on_ui_click` fires on every enabled component of the button's object, and
the same click is still visible to `self.input.mouse_button_down(0)`. Pick one handler per
button rather than reacting in both places, or the action runs twice.

**Errors.** A failing script writes to the Console, e.g.
`Update error in scripts/Player.py: ...`. The rest of the scene keeps running, but that
one script is switched off for the rest of the session — fix the code and press Play again.

**Performance.** `find` walks the scene; cache the result in `start` and refresh it when the
scene changes. Avoid creating components every frame — add them in `start`, toggle
`enabled` instead.

**Reloading.** Saving a script reloads it on the next Play. While playing, the loaded
version is kept so a hot reload cannot teleport live objects mid-run.
