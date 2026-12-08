# Pebble Engine

**A focused 2D game engine for Windows — Unity's workflow without Unity's weight.**

Pebble is built for people who want to make real 2D games, simulations and interactive
apps with either **Python** or **visual scripting**. Projects are plain files, the editor
is fast, and what you see in Play mode is exactly what your exported game runs. Scenes
can switch to a **3D perspective mode** for depth, parallax and pseudo-3D looks.

![Pebble editor](docs/editor.png)

## Play in your browser

The same scenes, physics, visual scripting, UI and 3D rendering also run as a static
website — no install, no server. The `web/` folder contains a JavaScript port of the
runtime and a small editor (scene tree, inspector, play controls), and
`tools/export_web_projects.py` rebuilds the starter projects from the real templates.
It is live at <https://12leocheung.github.io/pebble-engine/>; every push to `main`
redeploys it from `web/`. See [web/README.md](web/README.md) for local development,
tests and the deployment workflow.

The browser build has one honest limit up front: Python behaviour scripts cannot run
there. The templates ship JavaScript equivalents; any other script is reported in the
console and skipped. Saving and the graph/tile/animation authoring tools stay in the
desktop editor.

---

## Scope — read this first

Pebble is a **2D-first engine** with an optional **3D perspective mode** (see
[3D mode](docs/3d.md)). 3D mode gives every object a Z depth, renders through a real
perspective camera, lets you orbit the scene while editing, and draws solid 3D blocks with
directional lighting. It is not a general 3D engine: there are no imported models,
shaders, shadows or 3D colliders, and physics stays 2D on the XY plane. That boundary is
deliberate and documented rather than pretended away.

For 2D platformers, top-down games, puzzle games, arcade games, 2.5D scenes with depth,
tycoon/simulation games, visual novels, interactive dashboards and prototypes, it is a
complete, self-contained tool.

Rendering uses Qt's `QPainter`, which means:

- It runs on any Windows machine with no GPU requirements.
- Screenshots and headless testing are deterministic.
- Extremely large numbers of simultaneously animating sprites will eventually be
  CPU-bound. Typical 2D scenes run comfortably at 60 FPS.

---

## What is included

| Area | Features |
| --- | --- |
| **Editor** | Scene view with grid, snapping, move/rotate/scale gizmos, hierarchy, inspector, asset browser with thumbnails, console, undo/redo, prefabs |
| **Scenes** | Scene graph with parenting, world/local transforms, tags, layers, multiple scenes, start scene |
| **Rendering** | Sprites (simple/tiled/sliced), pixel-art sampling, tint, flip, sorting layers, shapes, text, particles, tilemaps, parallax by parenting, optional 3D perspective camera with Z depth and depth sorting, solid lit 3D meshes (boxes, floors, cylinders and ramps) with a directional light and soft contact shadows |
| **Animation** | Sprite animation clips with frames, FPS, looping and playback speed |
| **Physics** | Impulse solver for circles and rotated boxes, static/kinematic/dynamic bodies, friction, restitution, damping, sleeping, triggers, raycasts, overlap/point queries |
| **Scripting** | Python `Behaviour` classes with Inspector-exposed properties, hot reload, collision callbacks; 78 visual scripting nodes with typed ports |
| **UI** | Resolution-independent Canvas, panels, images, text and buttons with anchors and click dispatch |
| **Audio** | WAV/OGG/MP3 playback through Qt Multimedia, with a silent fallback if no audio device exists |
| **Project** | JSON scenes/prefabs/graphs, project-relative asset paths, one-click export folder, PyInstaller build script |
| **Testing** | Headless player with screenshot capture; 75 desktop tests plus a Node suite for the web engine, covering math, scenes, physics, graphs, templates, scripting, 3D projection and the editor |
| **Web** | Static browser build of the runtime and editor (`web/`), exported starter projects, Node tests and a GitHub Pages workflow |

![Platformer template](docs/gameplay.png)

---

## Install

Requirements: **Windows 10/11**, **Python 3.10+** (developed on 3.15) and **PySide6**.

```bat
cd "pebble game engine"
pip install -r requirements.txt
python main.py
```

`Pebble.bat` does the same thing. To build a standalone editor executable, see
[Building a Windows app](#building-a-windows-app).

---

## Your first project

1. Launch `python main.py`.
2. Choose **New Project**, name it, pick a folder and select a template.
3. Start from nothing with **Blank 2D** (a camera and a background) or **Blank 3D** (a
   sun, a floor and a perspective camera). Both are empty scenes with no player, HUD or
   scripts, so there is nothing to delete before you build.
4. Or take a ready-made preset. **Platformer** is a complete, editable game: player
   controller, coins, hazards, score HUD, camera follow and a win flag.
5. Pick **2.5D Depth Runner** to start from a scene that is already in 3D mode:
   a pitched chase camera, parallax sky, layered skyline and floating islands, with
   **Q** / **E** to orbit while you play.
6. Pick **3D Blocks** — the same level in **Third Person** (chase camera) or **First
   Person** (mouse look and crosshair). Every platform is a real 3D box with a directional
   sun, plus cylinder barrels and pillars, a ramp and soft shadows, and you can orbit it
   all in the **3D** tab (**F3**).
7. Press **Play** (F5). **W/S** walk towards and away from the camera, **A/D** strafe,
   the mouse looks around, **Space** jumps and **Esc** frees the cursor. In the 2D
   templates **A/D** move and **Space** jumps.
8. Stop with **Shift+F5**, change values in the Inspector, and press Play again.

Everything in the template is normal project content — there is no hidden magic.
Open the Player object to see its Python script, or a Coin to see its visual script.

---

## Editor tour

### Panels

- **Hierarchy** — every object in the scene. Drag to reparent, double-click to rename,
  checkbox to enable/disable, buttons to create/duplicate/delete.
- **Scene** — the editing viewport. Grid, snapping, selection outlines, camera preview,
  move/rotate/scale gizmos and drag-and-drop from the asset browser.
- **3D** tab — an orbitable perspective preview of the same scene, using the renderer
  the game runs. Left-drag orbits, middle/Shift-drag pans, wheel zooms, click selects.
- **Inspector** — the selected object and all its components. Add components from the
  categorized **+ Add Component** menu.
- **Assets** — folders, image thumbnails, scenes, scripts and prefabs. Drag images or
  prefabs straight into the scene. Double-click a scene to open it or a script to edit it.
- **Console** — engine messages, script `print()` output, warnings and errors.
- **Game** tab — a letterboxed view of the running game at its design resolution.

### Scene view controls

| Action | Control |
| --- | --- |
| Select | Left click, **Q** |
| Move | Drag the X/Y arrows (Select or Move tool), or **W** and drag the object |
| Rotate | **E**, drag the circular handle |
| Scale | **R**, drag a corner handle |
| Edit a collider shape | Inspector → **Edit Shape in Scene**, or right-click object → **Edit Collider** |
| Toggle 3D mode for the scene | **Ctrl+3**, or View → **3D Scene** |
| Pan | Middle-drag, or **Space** + left-drag |
| Zoom | Mouse wheel (zooms toward the cursor) |
| Frame the scene | **F** |
| Focus selected | **Shift+F** |
| Reset view | **Home** |
| Toggle grid / snapping | **Ctrl+G** / **Ctrl+Shift+G** |
| Delete selection | **Delete** |
| Duplicate | **Ctrl+D** |

### Editor shortcuts

| Action | Shortcut |
| --- | --- |
| Play / pause | **F5** |
| Pause / resume | **F6** |
| Step one frame | **F7** |
| Stop | **Shift+F5** |
| Save scene | **Ctrl+S** |
| Undo / redo | **Ctrl+Z** / **Ctrl+Shift+Z** |
| New / open project | **Ctrl+N** / **Ctrl+O** |
| Build game | **Ctrl+B** |
| Scene / 3D / Game tab | **F1** / **F3** / **F2** |
| 3D mode on/off | **Ctrl+3** |
| Documentation | **F12** |

Undo history keeps the last 100 scene edits. Property edits made within a short burst
are grouped into one undo step.

---

## 3D mode

Any scene can render through a perspective camera. Turn it on with **View → 3D Scene**
(**Ctrl+3**) or by pressing **Ctrl+3** in the editor; the **3D** tab (**F3**) previews it
with an orbit camera. Full guide: [docs/3d.md](docs/3d.md).

- Every object's Transform gains **Z (depth)**. Z 0 is the ordinary 2D plane, negative
  is closer to the camera, positive is further away, and children inherit it.
- The **Camera** component gains **Projection** (perspective/orthographic),
  **Field of View**, **3D Distance**, **Yaw** and **Pitch**. Pitching the camera down
  is what makes a scene read as 3D.
- Sprites and shapes become camera-facing billboards, so characters and pickups stay
  readable from any angle instead of collapsing edge-on; tilemaps stay projected world
  quads, and text and particles billboard too.
- A **Mesh Renderer** adds solid geometry: a box, floor, cylinder (upright column), wedge
  (ramp) or pyramid (spike), drawn in perspective, back-face culled and lit by a
  **Directional Light**, with **Yaw**, **Pitch** and **Roll** to turn it and a soft contact
  **Shadow** that follows the light. Pair it with a Box Collider of the same size and the
  block you see is the block you collide with.
- Camera **Fog Start** / **Fog End** blends distance into the sky colour, so a level reads
  as layers instead of one flat wall of blocks.
- Everything projects into one queue that is drawn far-to-near inside each sorting layer,
  so meshes and sprites occlude each other correctly, over a soft sky gradient. Existing
  2D scenes look unchanged because everything sits at Z 0.
- Physics, collisions and UI stay 2D on the XY plane — Z is a depth axis, not a
  simulation axis. This is a design choice, stated up front.
- The **2.5D Depth Runner** template puts the depth side of all this together in a
  runnable level, and **3D Blocks** builds a whole lit plaza from solid meshes with both
  camera modes. **3D Blocks** also ships the 3D control scheme: the game view **captures
  the pointer** so mouse look never stops at a screen edge (**Esc** gives the cursor
  back), and **W/S/A/D** move relative to where the camera looks instead of along world
  axes.
- Physics is still 2D, so side-stepping in depth is clamped to the level instead of
  being simulated. That is the honest limit of a 2.5D engine with a 3D view.

---

## Python scripting

Create a script from the Assets panel (the **script** icon) or write one in `scripts/`.
Attach it with **Inspector → Add Component → Scripting → Python Script**, then pick the
file. Values declared in `properties` appear automatically in the Inspector.

```python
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

    def update(self, dt):
        move = self.input.axis("a", "d")
        self.body.velocity.x = move * self.values["speed"]

        if self.sprite is not None and move != 0:
            self.sprite.flip_x = move < 0

        if self.input.key_down("space") and self.body.grounded:
            self.body.velocity.y = -self.values["jump_force"]
            self.body.sleeping = False

        if self.body.velocity.y > self.values["max_fall_speed"]:
            self.body.velocity.y = self.values["max_fall_speed"]
```

### Lifecycle

| Method | When it runs |
| --- | --- |
| `start()` | Once when play mode begins |
| `update(dt)` | Every rendered frame (`dt` in seconds) |
| `late_update(dt)` | After all `update` calls |
| `on_collision_enter(other, normal, point)` | A solid collision begins |
| `on_collision_exit(other)` | A solid collision ends |
| `on_trigger_enter(other)` / `on_trigger_exit(other)` | A trigger is entered/left |
| `on_ui_click()` | A `UIButton` on this object is clicked |
| `on_destroy()` | The object is destroyed |

Scripts are hot-reloaded: save the file, press Play again, and the newest version runs.
Errors are reported in the Console with the script path, and only that script stops.

### Handy Behaviour API

| Member | Purpose |
| --- | --- |
| `self.transform`, `self.position` | World position and transform |
| `self.values["name"]` | Inspector-controlled script value |
| `self.input.key("d")`, `.key_down("space")`, `.axis("a", "d")` | Keyboard |
| `self.input.mouse_position`, `.mouse_world_position`, `.mouse_button(0)` | Mouse |
| `self.input.mouse_delta`, `.lock_mouse(True)`, `.mouse_locked` | Mouse look with a captured pointer |
| `self.get_component(Class)` | Component lookup |
| `self.find("Name")`, `self.find_with_tag("Tag")`, `self.find_objects_with_tag("Tag")` | Scene queries |
| `self.spawn("assets/coin.pebbleprefab", position)` | Spawn a prefab |
| `self.destroy(other)` | Destroy an object safely |
| `self.raycast(origin, direction, distance)` | Physics raycast |
| `self.play_sound("assets/hit.wav", 0.6)` | Audio |
| `self.log("message")` | Console output |
| `self.time.delta_time`, `self.time.time` | Timing |
| `self.camera()` | Primary camera component |
| `self.screen_to_world(point)`, `self.world_to_screen(point)` | Coordinate conversion |

Guide: [docs/scripting.md](docs/scripting.md) · Complete API reference:
[docs/python-api.md](docs/python-api.md).

---

## Visual scripting

Add **Visual Script** to an object from the Inspector and press **Open Visual Script
Editor**. Graphs run the same gameplay systems as Python scripts and can be mixed freely
with them.

- **White ports** are flow: execution travels from an event through action nodes.
- **Colored ports** carry values: numbers, text, booleans, vectors, colors and objects.
- **Events** start a graph: On Start, On Update, On Key Pressed, While Key Held,
  Every N Seconds, collision/trigger events, On UI Click.
- **Flow** nodes branch, sequence, delay, repeat, flip-flop and stop.
- **Actions** move objects, set velocity, spawn/destroy, play sound/animation, set text
  or color, look at, load scenes, shake the camera and quit.
- **Values & Math** provide constants, arithmetic, random, clamp, lerp, trigonometry
  and distance.
- **Objects** find objects by name/tag and read position, rotation and velocity.
- **Variables** get/set/change/toggle, scoped to this graph (`self`) or globally
  (`global`, shared by runtime and the whole game).

The graph editor supports drag-to-connect typed ports, inline property fields,
searchable node creation, duplicate/delete, rubber-band selection, pan and zoom.

Full reference: [docs/visual-scripting.md](docs/visual-scripting.md).

---

## Physics

Add a **Rigid Body** and a **Box Collider** or **Circle Collider**.

- **Dynamic** bodies fall, collide and can be pushed.
- **Kinematic** bodies move by velocity and push dynamic bodies.
- **Static** bodies never move and are the cheapest option for level geometry.
- **Is Trigger** reports overlaps without blocking movement — perfect for coins,
  checkpoints, damage zones and interaction areas.
- Bodies automatically **sleep** when they settle, then wake when something touches
  them or gameplay changes their velocity.
- `PhysicsWorld.raycast(origin, direction, distance)` powers hitscan weapons, line of
  sight and ground checks.

Collider shapes are independent of the art. Select the object, use **Edit Shape in Scene**
in the Inspector, and drag the green handles: the centre handle moves the shape, the corner
handles resize the box, and circle colliders get a radius handle. **Fit to Sprite** sizes the
shape to the sprite in one click. None of these touch the sprite's transform, its pixels or
its `size` property, so a 128 px character can have a narrow capsule-sized box for tighter
platforming.

The solver uses adaptive substepping to catch fast-moving bodies. For projectiles that
move thousands of units per second, prefer raycasts — no discrete solver can guarantee
collision at arbitrary speeds.

---

## Animation, tilemaps, particles and audio

- **Sprite Animator** — create clips (name, FPS, loop, ordered frames) in the
  **Manage Animation Clips** dialog. Switch clips from Python with `play("Run")` or from
  the **Play Animation** visual node.
- **Tilemap** — paint tiles in the tilemap editor with a tileset image, adjustable tile
  size and grid, left-click to paint and right-click to erase.
- **Particle Emitter** — rate/burst, lifetime, speed and spread, gravity, start/end size
  and color, local/world space, optional texture. The platformer's coin sparkle and
  fireflies use it.
- **Audio Source** — clip, volume, loop, play on start. `self.play_sound(path, volume)`
  from scripts. If no audio device is available, playback silently no-ops instead of
  crashing.
- **Text** — world-space text with font, size, alignment, wrapping, bold/italic, shadow,
  color and line spacing. **UI Text** uses the same styling in screen space.

---

## UI

Create a **UI Canvas** object, then add **UI Panel**, **UI Image**, **UI Text** or
**UI Button** children. A canvas has a reference resolution (default 1920×1080) and a
scale mode (`fit_height`, `fit_width`, `expand`, `stretch`). Elements anchor to nine
points and use pixel offsets, so HUDs and menus stay correct at any window size.
Buttons dispatch clicks to `on_ui_click` in Python and the **On UI Click** graph event.

---

## Prefabs

Right-click an object → **Save as Prefab**, or use the Hierarchy context menu. Prefabs
are JSON files in `assets/` (`*.pebbleprefab`). Drag them into the scene, instantiate
them from the Assets panel, spawn them from scripts with
`self.spawn("assets/enemy.pebbleprefab", position)`, or from the **Spawn Prefab** node.

---

## Project layout

```
MyGame/
  project.pebble          project settings (JSON)
  scenes/
    Main.pebblescene      scene graph (JSON)
  assets/                 images, audio, prefabs
  scripts/                Python Behaviour scripts
```

- Scene format: `pebble.scene/1`
- Prefab format: `pebble.prefab/1`
- Graph format: `pebble.graph/1`
- Project format: `pebble.project/1`
- 100 pixels = 1 world unit; +X right, +Y down, rotations in degrees clockwise.

Because everything is JSON plus ordinary asset files, projects diff and merge cleanly
in Git and can be inspected or post-processed with any text tool.

---

## Building a Windows game

**From the editor:** File → **Build Game…** → choose a folder → **Build**.

The export contains your project, a `run.py` launcher, a `Build.bat` script, a README and
a copy of the engine (`_engine/pebble`, editor excluded). Running `run.py` starts the
game immediately:

```bat
cd export\MyGame
python run.py
```

To produce a single executable, install PyInstaller and run `Build.bat`:

```bat
pip install pyinstaller
Build.bat
```

The executable appears in `dist\`. The PyInstaller step is intentionally a script rather
than a hidden dependency, so you can inspect and customise it.

---

## Running games from the command line

```bat
python -m pebble.player path\to\project.pebble
python -m pebble.player path\to\project.pebble --screenshot shot.png --frames 120
python -m pebble.player path\to\project.pebble --headless --frames 60
```

Headless mode runs the real game loop with no window, which is useful for CI, balance
tests and automated screenshots.

---

## Building a Windows app

A PyInstaller spec for the editor is included:

```bat
python tools\make_icon.py
python -m PyInstaller --noconfirm --clean Pebble.spec
```

Result: `dist\Pebble\Pebble.exe` (windowed, icon included). `build_windows.bat` runs both
steps for you.

---

## Tests

```bat
pip install pytest
set QT_QPA_PLATFORM=offscreen
python -m pytest -q
```

The suite covers vector/matrix math, scene serialization, physics resting/tunnelling/
stacks/raycasts/triggers/sleep, visual graph execution and scoping, Python scripting,
all six templates, gameplay events, export, and the editor (panels, picking, gizmos, undo,
prefabs, graph editor, play/pause/step, save/reload). Tests run offscreen and do not
require a desktop session.

---

## Architecture

| Module | Responsibility |
| --- | --- |
| `pebble/math2d.py` | Vectors, colors, rectangles, affine matrices |
| `pebble/scene.py` | GameObjects, components, transforms, JSON serialization |
| `pebble/component_registry.py` | Type-name registry for save compatibility |
| `pebble/components.py` | Rendering, animation, text, particles, tilemaps, audio, scripts |
| `pebble/physics.py` | Colliders, rigid bodies, solver, queries |
| `pebble/render2d.py` | Camera and QPainter drawing |
| `pebble/runtime.py` | Fixed-step loop, systems, scene switching, screenshots |
| `pebble/vscript.py` | Node definitions, typed graph execution, scheduling |
| `pebble/scripting.py` | Behaviour base class, script loading and caching |
| `pebble/ui.py` | Canvas layout, widgets and click dispatch |
| `pebble/assets.py` | Asset scanning, texture cache, importing |
| `pebble/project.py` | Project file, scenes, templates, export |
| `pebble/player.py` | Standalone player and headless capture |
| `pebble/editor/` | Editor application (document, views, panels, dialogs) |
| `pebble/templates.py` | Blank 2D/3D, platformer, 2.5D depth and 3D block starter projects |

The editor never owns game state during Play: it clones the scene, runs a real
`Runtime`, and discards it on Stop. That is why play mode behaves exactly like the
exported game and why editing is protected from runtime changes.

---

## Performance notes

- Rendering is CPU-based. Hundreds of sprites at 60 FPS are fine on a normal PC;
  thousands of simultaneously animating sprites are not what this renderer is for.
- Physics sleeps settled bodies. Piles of many awake boxes are the most expensive case.
- Visual graphs have execution budgets and cycle guards, so a mistake cannot freeze
  the editor indefinitely.
- Use sorting layers and avoid overlapping full-screen sprites where possible.

---

## Limitations

- **3D mode is rendering-only.** It provides a perspective camera, Z depth, a
  depth-sorted pipeline and solid mesh primitives, but there are no shaders, no 3D
  colliders or 3D physics, and no VR/AR support. Collision stays 2D on the XY plane.
- **No mesh import.** `.obj`/`.gltf` files are not supported; 3D mode draws the same
  sprites, shapes, tilemaps and built-in primitives the 2D renderer uses.
- No built-in networking or multiplayer.
- Prefabs are instantiated as independent copies; there are no prefab variant/override
  hierarchies like Unity's.
- Animation is frame-based; there is no curve/timeline editor.
- Extreme physics velocities (thousands of units/second) can tunnel through thin
  colliders. Use raycasts for hitscan gameplay.
- The UI layout system is anchor/offset based, not a full flexbox or constraint solver.

These are documented honestly because pretending a tool does everything is how people
lose weeks.

---

## Troubleshooting

**`ModuleNotFoundError: PySide6`** — run `pip install -r requirements.txt` with the same
Python that launches `main.py`.

**No audio** — the engine falls back silently when no output device exists. Check the
Console for warnings. Qt Multimedia needs a working Windows audio device for sound.

**A script error** — errors appear in the Console with the object and script name. Fix
the script and press Play again; scripts hot-reload.

**The scene looks empty** — press **F** to frame the scene, or select the Main Camera
and check its position/orthographic size in the Inspector.

**Text shows boxes** — install the Segoe UI font (standard on Windows); the engine also
tries to load it directly from `C:\Windows\Fonts`.

---

Pebble Engine · 2D games, simulations and interactive apps for Windows.
