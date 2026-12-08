# Pebble for the browser

The Pebble editor and runtime, ported to plain JavaScript so the engine can run as a
static site on GitHub Pages — no server, no accounts, no build step.

The desktop engine is still the source of truth. This folder is a hand-written port of
its JSON formats, physics solver, renderer, UI system and visual-scripting graph, so the
browser plays the same project files the Windows editor saves.

```
web/
├── index.html          hub + editor shell
├── styles.css          the whole look (dark navy, responsive)
├── js/
│   ├── math.js         vectors, colors, matrix helpers
│   ├── scene.js        components, transforms, scene (de)serialisation
│   ├── physics.js      impulse solver, triggers, raycasts, sleeping
│   ├── components.js   camera, sprites, text, meshes, lights, particles, UI hooks
│   ├── render2d.js     orthographic sprite/UI renderer
│   ├── render3d.js     perspective camera, projection, canvas 3D fallback
│   ├── three3d.js      WebGL viewport: three.js meshes, lights, shadow maps
│   ├── ui.js           canvas, panels, text, buttons
│   ├── vscript.js      all 78 visual-scripting nodes
│   ├── behaviours.js   JavaScript equivalents of the template Python scripts
│   ├── input.js        keyboard/mouse/pointer lock
│   ├── audio.js        Web Audio playback
│   ├── assets.js       textures, tilemaps, prefab loading
│   ├── runtime.js      fixed-step game loop and scene switching
│   ├── editor.js       scene tree, inspector, play controls, console
│   └── app.js          hub, hash routing, startup checks
├── vendor/             three.js (MIT), vendored for the WebGL viewport
├── projects/           exported starter projects (generated)
└── tests/              Node tests for the engine itself
```

## Run it locally

Any static file server works; ES modules do not load from `file://`.

```bash
cd web
python -m http.server 8137
# open http://127.0.0.1:8137/
```

A quick check that the engine, physics and templates all work:

```bash
cd web
node --test
```

Browser startup check (runs every template, renders frames and verifies movement,
scoring and 3D walking):

```
http://127.0.0.1:8137/?selftest=1
```

The page prints a JSON report in a `<pre id="selftest">` block and on the console.

## Exporting the starter projects

`web/projects/` is generated from the real Python templates, so the scenes are exactly
what the desktop editor writes. After changing a template, script, scene or asset:

```bash
python tools/export_web_projects.py
```

This rebuilds every `web/projects/<slug>/` folder, renders a 640×360 thumbnail with the
real engine, strips the Python `scripts/` (the browser cannot run them) and writes
`web/projects/index.json` for the hub.

## Deploying to GitHub Pages

The workflow in `.github/workflows/pages.yml` runs the Node tests, then publishes `web/`
as the site. In the repository settings, set **Pages → Build and deployment → Source** to
**GitHub Actions** and push to `main`.

All asset paths are relative, so the site works both at `https://<user>.github.io/<repo>/`
and at a custom domain root.

## What works in the browser

- The complete runtime: scene graph, parenting, prefabs, multiple scenes, fixed-step
  physics, triggers, collision/trigger callbacks, raycasts, UI, particles, audio,
  tilemaps, sprite animation, visual scripting (all 78 nodes) and 3D mode: a three.js
  WebGL viewport with a real depth buffer, lit boxes, floors, cylinders, wedges and
  pyramids, shadow maps, fog and billboards, with a canvas painter as the fallback when
  WebGL is unavailable.
- The editor: scene tree, generic inspector generated from each component's property
  metadata, live 2D/3D toggle, Play/Pause/Stop/Reload, F5/Shift+F5 shortcuts, and a log
  console.
- Keyboard and mouse input, including pointer-lock mouse look in first-person projects.

## What stays in the desktop editor

- **Python behaviours.** The browser cannot execute Python. The template scripts are
  reimplemented in `js/behaviours.js`; any other `scripts/*.py` is reported in the console
  and does nothing. This is the main limitation of the port.
- **Authoring tools.** The visual graph editor, tilemap painting and animation timeline
  are not in the web editor. Graphs and animations still run; they are just not editable
  here.
- **Saving.** There is no filesystem access, so edits live in memory until the page is
  reloaded, and there is no "save project" or asset import.
- **Desktop-only pieces** such as native windows, PyInstaller export and the headless
  screenshot tool.

Scenes are read with the desktop formats (`project.pebble`, `*.pebblescene`, prefabs,
graphs); unknown components and scripts are skipped with a console warning rather than
crashing the page.
