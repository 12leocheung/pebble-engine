"""Math, scene serialization and asset tests."""

from __future__ import annotations

import json
import math
import os

from pebble.math2d import (
    Color, Rect, Vec2, mat_apply, mat_from_trs, mat_inverse, mat_mult,
)
from pebble.scene import Scene, Transform


def test_vec2_basics():
    a = Vec2(3, 4)
    assert a.length() == 5
    assert a.normalized() == Vec2(0.6, 0.8)
    assert a.rotated(90) == Vec2(-4, 3)
    assert a.dot(Vec2(1, 0)) == 3
    assert (a + Vec2(1, 1)) == Vec2(4, 5)
    assert a.distance_to(Vec2(3, 4)) == 0
    assert Vec2.from_angle(90, 2) == Vec2(0, 2)


def test_matrix_inverse_and_trs():
    matrix = mat_from_trs(Vec2(10, -4), 35, Vec2(2, 3))
    point = Vec2(1.5, -2.5)
    world = mat_apply(matrix, point)
    assert mat_apply(mat_inverse(matrix), world) == point
    parent = mat_from_trs(Vec2(5, 5), 90, Vec2(1, 1))
    child = mat_from_trs(Vec2(1, 0), 0, Vec2(1, 1))
    assert mat_apply(mat_mult(parent, child), Vec2(0, 0)) == Vec2(5, 6)


def test_color_hex_roundtrip():
    color = Color.from_hex("#336699")
    assert color.to_hex(False) == "#336699"
    assert Color.from_hex(color.to_hex()).to_hex() == color.to_hex()
    assert color.with_alpha(0.5).a == 0.5
    assert Color.white().lerp(Color.black(), 0.5).r == 0.5


def test_rect_geometry():
    rect = Rect(0, 0, 10, 4)
    other = Rect(5, 1, 10, 10)
    union = rect.union(other)
    assert union.to_tuple() == (0, 0, 15, 11)
    assert rect.contains(Vec2(2, 2))
    assert not rect.contains(Vec2(-1, 2))
    assert rect.expanded(1).to_tuple() == (-1, -1, 12, 6)
    assert len(rect.corners()) == 4


def test_scene_hierarchy_and_world_transforms(qapp):
    scene = Scene("Test")
    parent = scene.create_object("Parent")
    child = scene.create_object("Child", parent)
    parent.transform.position = Vec2(10, 0)
    parent.transform.rotation = 90
    child.transform.position = Vec2(2, 0)
    assert child.transform.world_position == Vec2(10, 2)
    assert child.parent is parent
    assert child in parent.children
    assert child.active_in_hierarchy
    parent.active = False
    assert not child.active_in_hierarchy


def test_scene_roundtrip_preserves_everything(qapp, tmp_path):
    scene = Scene("Roundtrip")
    scene.background = Color.from_hex("#102030")
    obj = scene.create_object("Thing")
    obj.tag = "Pickup"
    obj.layer = 4
    obj.transform.position = Vec2(-3.5, 7.25)
    obj.transform.rotation = 42
    obj.transform.scale = Vec2(2, 0.5)
    child = scene.create_object("Child", obj)
    child.transform.position = Vec2(1, 1)

    path = tmp_path / "scene.pebblescene"
    scene.save(str(path))
    loaded = Scene.load(str(path))

    clone = loaded.find("Thing")
    assert clone is not None
    assert clone.id == obj.id
    assert clone.tag == "Pickup"
    assert clone.layer == 4
    assert clone.transform.position == Vec2(-3.5, 7.25)
    assert clone.transform.rotation == 42
    assert clone.transform.scale == Vec2(2, 0.5)
    assert clone.child("Child") is not None
    assert loaded.background.to_hex() == scene.background.to_hex()


def test_duplicate_remaps_ids(qapp):
    scene = Scene("Dup")
    obj = scene.create_object("Original")
    obj.transform.position = Vec2(1, 2)
    clone = scene.create_object("Clone")
    clone.transform.position = Vec2(3, 4)
    duplicate = clone.duplicate()
    assert duplicate.name == "Clone (1)"
    assert duplicate.id != clone.id
    assert duplicate.transform.position == clone.transform.position
    for original, copied in zip(clone.components, duplicate.components):
        assert original.cid != copied.cid


def test_assets_scan_and_import(qapp, blank_project):
    assets = blank_project.assets
    entries = assets.scan()
    assert any(a.kind == "scene" for a in entries)
    source = assets.absolute("assets/player.png") if assets.exists("assets/player.png") else None
    if source is None:
        textures = [a for a in entries if a.kind == "texture"]
        assert textures
        source = textures[0].abspath
    rel = assets.import_file(source, "assets")
    assert assets.exists(rel)
    assert os.path.exists(assets.absolute(rel))
    assert assets.texture(rel).width() > 0
    assert assets.relative(assets.absolute(rel)) == rel


def test_scene_json_is_plain_readable(qapp, blank_project):
    path = blank_project.absolute(blank_project.start_scene)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    assert data["format"] == "pebble.scene/1"
    assert isinstance(data["objects"], list)
