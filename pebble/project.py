"""Pebble project format: folders, settings, scenes and export."""

from __future__ import annotations

import json
import os
import shutil
import sys
from typing import Dict, List, Optional

from .assets import AssetDatabase
from .constants import (
    DEFAULT_SCENE, DEFAULT_VIEWPORT, ENGINE_VERSION, PROJECT_FORMAT,
)

__all__ = ["Project"]

PROJECT_FILE = "project.pebble"


class Project:
    def __init__(self, root: str, data: dict):
        self.root = os.path.abspath(root)
        self.data = data
        self.assets = AssetDatabase(self.root)
        self.path = os.path.join(self.root, PROJECT_FILE)
        self.assets.ensure_dirs()

    # -- creation / loading ---------------------------------------------------
    @classmethod
    def create(cls, root: str, name: str, template: str = "blank") -> "Project":
        root = os.path.abspath(root)
        os.makedirs(root, exist_ok=True)
        for folder in ("assets", "scenes", "scripts"):
            os.makedirs(os.path.join(root, folder), exist_ok=True)
        data = {
            "format": PROJECT_FORMAT,
            "name": name,
            "version": "0.1.0",
            "engine": ENGINE_VERSION,
            "start_scene": DEFAULT_SCENE,
            "viewport": list(DEFAULT_VIEWPORT),
            "gravity": [0.0, 980.0],
            "company": "",
            "description": "",
            "build": {"name": name, "windowed": True, "resizable": True},
        }
        project = cls(root, data)
        project.save()
        from . import templates

        templates.build(project, template)
        project.save()
        return project

    @classmethod
    def open(cls, path: str) -> "Project":
        if os.path.isdir(path):
            path = os.path.join(path, PROJECT_FILE)
        path = os.path.abspath(path)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project not found: {path}")
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("format") != PROJECT_FORMAT:
            raise ValueError("Not a Pebble project file")
        return cls(os.path.dirname(path), data)

    @classmethod
    def is_project(cls, path: str) -> bool:
        if os.path.isdir(path):
            path = os.path.join(path, PROJECT_FILE)
        return os.path.exists(path)

    # -- properties -----------------------------------------------------------
    @property
    def name(self) -> str:
        return str(self.data.get("name", "Untitled"))

    @name.setter
    def name(self, value: str) -> None:
        self.data["name"] = value

    @property
    def version(self) -> str:
        return str(self.data.get("version", "0.1.0"))

    @property
    def start_scene(self) -> str:
        return str(self.data.get("start_scene", DEFAULT_SCENE))

    @start_scene.setter
    def start_scene(self, value: str) -> None:
        self.data["start_scene"] = value

    @property
    def viewport(self) -> tuple:
        size = self.data.get("viewport", list(DEFAULT_VIEWPORT))
        try:
            return (max(160, int(size[0])), max(90, int(size[1])))
        except Exception:
            return DEFAULT_VIEWPORT

    @viewport.setter
    def viewport(self, value) -> None:
        self.data["viewport"] = [int(value[0]), int(value[1])]

    @property
    def gravity(self):
        from .math2d import Vec2

        gravity = self.data.get("gravity", [0.0, 980.0])
        try:
            return Vec2(gravity[0], gravity[1])
        except Exception:
            return Vec2(0, 980)

    @gravity.setter
    def gravity(self, value) -> None:
        self.data["gravity"] = [value.x, value.y]

    @property
    def build_name(self) -> str:
        return str(self.data.get("build", {}).get("name", self.name))

    # -- paths ----------------------------------------------------------------
    def relative(self, path: str) -> str:
        return self.assets.relative(path)

    def absolute(self, rel: str) -> str:
        return self.assets.absolute(rel)

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, indent=2)

    # -- scenes ---------------------------------------------------------------
    def scene_paths(self) -> List[str]:
        folder = os.path.join(self.root, "scenes")
        results = []
        if os.path.isdir(folder):
            for filename in sorted(os.listdir(folder)):
                if filename.endswith(".pebblescene"):
                    results.append(f"scenes/{filename}")
        return results

    def load_scene(self, rel_path: str):
        from .scene import Scene

        scene = Scene.load(self.absolute(rel_path))
        scene.path = rel_path
        scene.name = os.path.splitext(os.path.basename(rel_path))[0]
        return scene

    def save_scene(self, scene, rel_path: Optional[str] = None) -> str:
        rel_path = rel_path or scene.path or DEFAULT_SCENE
        if not rel_path.endswith(".pebblescene"):
            rel_path += ".pebblescene"
        scene.path = rel_path
        scene.save(self.absolute(rel_path))
        return rel_path

    def unique_scene_path(self, name: str) -> str:
        stem = "".join(c for c in name if c.isalnum() or c in " _-").strip() or "Scene"
        candidate = f"scenes/{stem}.pebblescene"
        counter = 1
        while os.path.exists(self.absolute(candidate)):
            candidate = f"scenes/{stem} {counter}.pebblescene"
            counter += 1
        return candidate

    def default_scene(self):
        for candidate in (self.start_scene, DEFAULT_SCENE):
            if candidate and os.path.exists(self.absolute(candidate)):
                return self.load_scene(candidate)
        paths = self.scene_paths()
        if paths:
            return self.load_scene(paths[0])
        return self.new_scene()

    def new_scene(self, name: str = "Scene"):
        from .components import Camera
        from .math2d import Color
        from .scene import Scene

        scene = Scene(name)
        scene.gravity = self.gravity.copy()
        camera = scene.create_object("Main Camera")
        camera.add_component(Camera)
        scene.background = Color.from_hex("#151a22")
        return scene

    # -- export ---------------------------------------------------------------
    def export(self, destination: str, include_engine: bool = True) -> str:
        destination = os.path.abspath(destination)
        os.makedirs(destination, exist_ok=True)
        # Project data
        for folder in ("assets", "scenes", "scripts"):
            source = os.path.join(self.root, folder)
            if not os.path.isdir(source):
                continue
            target = os.path.join(destination, folder)
            if os.path.isdir(target):
                shutil.rmtree(target)
            shutil.copytree(source, target)
        self.save()
        shutil.copy2(self.path, os.path.join(destination, PROJECT_FILE))

        if include_engine:
            engine_source = os.path.dirname(os.path.abspath(__file__))
            engine_target = os.path.join(destination, "_engine", "pebble")
            if os.path.isdir(engine_target):
                shutil.rmtree(engine_target)
            shutil.copytree(
                engine_source, engine_target,
                ignore=shutil.ignore_patterns("__pycache__", "editor", "*.pyc"),
            )

        build_name = self.build_name
        for invalid in '\\/:*?"<>|%':
            build_name = build_name.replace(invalid, "")
        build_name = build_name.strip() or "Game"
        launcher = _LAUNCHER.format(build_name=build_name)
        with open(os.path.join(destination, "run.py"), "w", encoding="utf-8") as handle:
            handle.write(launcher)

        bat = _BUILD_BAT.format(build_name=build_name)
        with open(os.path.join(destination, "Build.bat"), "w", encoding="utf-8") as handle:
            handle.write(bat)

        readme = _README.format(name=self.name, version=self.version, engine=ENGINE_VERSION)
        with open(os.path.join(destination, "README.txt"), "w", encoding="utf-8") as handle:
            handle.write(readme)
        return destination

    def __repr__(self) -> str:
        return f"<Project {self.name!r} at {self.root}>"


_LAUNCHER = '''"""Standalone launcher for {build_name} - generated by Pebble."""
import os
import sys

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(BASE, "_engine"))

from pebble.player import main

if __name__ == "__main__":
    main(os.path.join(BASE, "project.pebble"))
'''

_BUILD_BAT = '''@echo off
setlocal
cd /d "%~dp0"
rem Builds a standalone Windows executable with PyInstaller.
python -m PyInstaller --noconfirm --clean --windowed --name "{build_name}" --paths "_engine" run.py
if errorlevel 1 (
  echo Build failed. Is PyInstaller installed? Run: pip install pyinstaller
  pause
  exit /b 1
)
set "OUT=dist\\{build_name}"
if exist "%OUT%" (
  copy /Y "project.pebble" "%OUT%\" >nul
  if exist "assets" xcopy "assets" "%OUT%\\assets" /E /I /Y >nul
  if exist "scenes" xcopy "scenes" "%OUT%\\scenes" /E /I /Y >nul
  if exist "scripts" xcopy "scripts" "%OUT%\\scripts" /E /I /Y >nul
  if exist "README.txt" copy /Y "README.txt" "%OUT%\" >nul
)
echo.
echo Build finished: %OUT%\\{build_name}.exe
pause
'''

_README = '''{name} - version {version}
Built with Pebble Engine {engine}

Run from source:
    python run.py

Build a Windows executable:
    double-click Build.bat
    (requires: pip install pyinstaller)

The game files are copied next to the executable automatically, so the
finished build in dist/ is ready to run and share.

Controls for the editor: see the Pebble documentation.
'''
