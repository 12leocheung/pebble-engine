"""Standalone player used by exported games.

    python -m pebble.player path/to/project.pebble

Also supports headless capture for CI/screenshots:

    python -m pebble.player project.pebble --screenshot shot.png --frames 90
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Optional

__all__ = ["PlayerWindow", "main", "run_project"]


def _ensure_app():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


class PlayerWindow:
    """Minimal QMainWindow wrapper, created lazily so imports stay light."""

    def __init__(self, project, scene=None, scale_to_screen: bool = True):
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QMainWindow

        from .runtime import Runtime
        from .runtimeview import GameSurface
        from .scene import Scene

        if scene is None:
            scene = project.default_scene()
        self.project = project
        self.window = QMainWindow()
        self.window.setWindowTitle(f"{project.name} - Pebble Player")
        self.runtime = Runtime(scene, project.assets, project.viewport, project)
        self.surface = GameSurface(self.runtime)
        self.window.setCentralWidget(self.surface)
        width, height = project.viewport
        if scale_to_screen:
            screen = self.window.screen()
            if screen is not None:
                available = screen.availableGeometry()
                ratio = min(1.0, (available.width() * 0.9) / width, (available.height() * 0.9) / height)
                width = int(width * ratio)
                height = int(height * ratio)
        self.window.resize(max(480, width), max(270, height))
        self.runtime.log_callback = lambda message: None
        self.runtime.start()
        self.surface.setFocus(Qt.OtherFocusReason)
        self.timer = QTimer()
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self._last = time.perf_counter()
        self.timer.start(16)

    def tick(self) -> None:
        now = time.perf_counter()
        dt = now - self._last
        self._last = now
        if self.runtime.running:
            self.runtime.tick(min(dt, 0.1))
            self.surface.update()
        elif self.runtime.quit_requested:
            self.window.close()

    def show(self) -> None:
        self.window.show()

    def close(self) -> None:
        self.timer.stop()
        self.runtime.stop()
        self.window.close()


def run_project(project_path: str, screenshot: Optional[str] = None, frames: int = 60,
                headless: bool = False):
    from .project import Project
    from .runtime import Runtime

    _ensure_app()
    project = Project.open(project_path)
    scene = project.default_scene()
    runtime = Runtime(scene, project.assets, project.viewport, project)
    runtime.start()
    if screenshot or headless:
        for _ in range(max(1, frames)):
            runtime.tick(1 / 60)
            runtime.input.end_frame()
        if screenshot:
            image = runtime.capture_frame()
            os.makedirs(os.path.dirname(os.path.abspath(screenshot)) or ".", exist_ok=True)
            image.save(screenshot)
            print(f"Screenshot saved to {screenshot}")
        runtime.stop()
        return runtime
    window = PlayerWindow(project, scene)
    window.show()
    return window


def main(project_path: Optional[str] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a Pebble game")
    parser.add_argument("project", nargs="?", default=project_path)
    parser.add_argument("--screenshot", default=None)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    if not args.project:
        print("Usage: python -m pebble.player <project.pebble>")
        return 2
    app = _ensure_app()
    run_project(args.project, args.screenshot, args.frames, args.headless)
    if args.headless or args.screenshot:
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
