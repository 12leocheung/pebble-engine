"""Export the bundled templates as static projects for the web build.

Run from the project root::

    python tools/export_web_projects.py

Each template is created with the real engine, so the scenes you see in the
browser are the same JSON the desktop editor saves.  Python scripts are not
shipped: the web runtime maps the template scripts to JavaScript equivalents
(see ``web/js/behaviours.js``) and plays everything else -- scene graph,
physics, visual scripting, UI, particles and 3D -- from the saved project.
"""

from __future__ import annotations

import json
import os
import shutil
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault(
    "QT_QPA_FONTDIR",
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from pebble.textutil import ensure_fonts  # noqa: E402

ensure_fonts()

from pebble.project import Project  # noqa: E402
from pebble.runtime import Runtime  # noqa: E402
from pebble.templates import TEMPLATES  # noqa: E402

WEB = os.path.join(ROOT, "web")
PROJECTS = os.path.join(WEB, "projects")

# Presentation details that have no place in the scene file.
INFO = {
    "blank": {
        "tagline": "An empty 2D scene: a camera, a background and nothing else.",
        "mode": "2D",
        "accent": "#5aa9e6",
        "controls": ["F5 to play", "Add objects in the Inspector"],
        "features": ["Scene graph", "Inspector", "2D canvas"],
    },
    "blank3d": {
        "tagline": "An empty 3D stage: a sun, a floor and a perspective camera.",
        "mode": "3D",
        "accent": "#5aa9e6",
        "controls": ["F5 to play", "Drag the 3D camera in the Inspector"],
        "features": ["3D mesh floor", "Directional light", "Perspective camera"],
    },
    "platformer": {
        "tagline": "A complete side-scrolling game: controls, coins, hazards, HUD and a win flag.",
        "mode": "2D",
        "accent": "#7bd88f",
        "controls": ["A / D or arrows to run", "Space or W to jump", "Collect coins, dodge spikes"],
        "features": ["Rigid-body physics", "Visual scripting", "Particles", "Audio"],
    },
    "depth3d": {
        "tagline": "The same platforming, seen through a pitched 2.5D camera with parallax depth.",
        "mode": "2.5D",
        "accent": "#a78bfa",
        "controls": ["A / D to run", "Space to jump", "Q / E to orbit the view"],
        "features": ["3D mode", "Parallax skyline", "Chase camera"],
    },
    "world3d": {
        "tagline": "A lit level of solid 3D boxes with a chase camera and mouse orbit.",
        "mode": "3D",
        "accent": "#f0a35e",
        "controls": ["W / S walk", "A / D strafe", "Mouse orbits", "Space jumps", "Esc frees the cursor"],
        "features": ["Flat-shaded meshes", "Directional light", "Contact shadows", "Mouse capture"],
    },
    "world3d_fps": {
        "tagline": "The same level through the player's eyes: mouse look, crosshair, solid boxes.",
        "mode": "3D",
        "accent": "#f0a35e",
        "controls": ["W / S walk", "A / D strafe", "Mouse looks", "Space jumps", "Esc frees the cursor"],
        "features": ["First-person camera", "Mouse look", "Billboards", "Contact shadows"],
    },
}


def export_project(slug: str) -> dict:
    meta = TEMPLATES[slug]
    folder = os.path.join(PROJECTS, slug)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)

    project = Project.create(folder, meta["name"], slug)

    scene = project.default_scene()
    runtime = Runtime(scene, project.assets, project.viewport)
    runtime.start()
    for _ in range(40):
        runtime.tick(1 / 60)
    image = runtime.capture_frame(640, 360)
    thumbnail = os.path.join(folder, "thumbnail.png")
    image.save(thumbnail)

    # Python behaviours run on the desktop only; the web build maps them to JS.
    shutil.rmtree(os.path.join(folder, "scripts"), ignore_errors=True)
    project.save()

    entry = {
        "slug": slug,
        "name": meta["name"],
        "description": meta["description"],
        "project": f"projects/{slug}/project.pebble",
        "thumbnail": f"projects/{slug}/thumbnail.png",
        "mode": INFO[slug]["mode"],
        "accent": INFO[slug]["accent"],
        "tagline": INFO[slug]["tagline"],
        "controls": INFO[slug]["controls"],
        "features": INFO[slug]["features"],
        "size": "3D" if scene.is_3d else "2D",
    }
    print(f"{slug:14s} {meta['name']:28s} objects={len(scene.all_objects()):3d} "
          f"errors={len(runtime.errors)}")
    return entry


def main() -> int:
    os.makedirs(PROJECTS, exist_ok=True)
    entries = [export_project(slug) for slug in TEMPLATES]
    from pebble.constants import ENGINE_VERSION

    manifest = {
        "format": "pebble.web/1",
        "name": "Pebble",
        "engine": ENGINE_VERSION,
        "projects": entries,
    }
    with open(os.path.join(PROJECTS, "index.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    print(f"Wrote {len(entries)} projects to {PROJECTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
