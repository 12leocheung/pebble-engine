"""Shared pytest fixtures.

Qt runs offscreen so the suite works on CI and without a desktop session.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault(
    "QT_QPA_FONTDIR",
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    from pebble.textutil import ensure_fonts

    ensure_fonts()
    return app


@pytest.fixture()
def blank_project(qapp, tmp_path):
    from pebble.project import Project

    return Project.create(str(tmp_path / "BlankGame"), "BlankGame", "blank")


@pytest.fixture()
def platformer_project(qapp, tmp_path):
    from pebble.project import Project

    return Project.create(str(tmp_path / "Platformer"), "Platformer", "platformer")


@pytest.fixture()
def depth_project(qapp, tmp_path):
    from pebble.project import Project

    return Project.create(str(tmp_path / "DepthRunner"), "DepthRunner", "depth3d")


@pytest.fixture()
def world_project(qapp, tmp_path):
    from pebble.project import Project

    return Project.create(str(tmp_path / "Blocks3D"), "Blocks3D", "world3d")


@pytest.fixture()
def world_fps_project(qapp, tmp_path):
    from pebble.project import Project

    return Project.create(str(tmp_path / "Blocks3DFPS"), "Blocks3DFPS", "world3d_fps")
