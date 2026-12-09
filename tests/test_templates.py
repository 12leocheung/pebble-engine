"""Templates, Python scripting, gameplay and export."""

from __future__ import annotations

import os

import pytest

from pebble.math2d import Vec2
from pebble.project import Project
from pebble.runtime import Runtime
from pebble.scene import Scene
from pebble.scripting import peek_script_class


def _runtime(project, frames=90):
    scene = project.default_scene()
    runtime = Runtime(scene, project.assets, project.viewport, project)
    runtime.start()
    for _ in range(frames):
        runtime.tick(1 / 60)
    return runtime


def test_blank_3d_project_builds_an_empty_lit_stage(qapp, tmp_path):
    from pebble.components import (
        Camera, DirectionalLight, MeshRenderer, ScriptComponent,
    )

    project = Project.create(str(tmp_path / "Blank3D"), "Blank3D", "blank3d")
    scene = project.default_scene()
    assert scene.is_3d
    assert scene.find("Sun").get_component(DirectionalLight) is not None
    assert scene.find("Floor").get_component(MeshRenderer) is not None

    camera = scene.find("Main Camera").get_component(Camera)
    assert camera.projection == "perspective"
    assert camera.distance > 5

    # Blank means blank: no player, no HUD and no script to delete first.
    assert scene.find("Player") is None
    assert not [obj for obj in scene.iter_objects()
                if obj.get_component(ScriptComponent) is not None]

    runtime = Runtime(scene, project.assets, project.viewport)
    runtime.start()
    for _ in range(30):
        runtime.tick(1 / 60)
    assert runtime.errors == []

    # The camera opens on the stage: the floor and the mascot are on screen.
    from pebble.math3d import Vec3

    width, height = runtime.viewport
    for point in (Vec3(0, 3.5, 0), Vec3(0, 3.82, 0)):
        projected = runtime.camera3d.project(point)
        assert projected is not None
        assert 0.0 <= projected[0] <= width and 0.0 <= projected[1] <= height

    assert not runtime.capture_frame(640, 360).isNull()
    assert runtime.renderer3d.draw_calls > 0


def test_new_project_dialog_offers_blank_2d_3d_and_the_presets(qapp):
    from PySide6.QtCore import Qt

    from pebble import templates
    from pebble.editor.dialogs import NewProjectDialog
    from pebble.editor.dialogs import TEMPLATES as DIALOG_TEMPLATES

    ids = [template_id for template_id, _name, _description, _group in DIALOG_TEMPLATES]
    assert ids[:2] == ["blank", "blank3d"]
    # Every template the engine knows is offered, and nothing stale is listed.
    assert set(ids) == set(templates.TEMPLATES)
    assert {"platformer", "depth3d", "world3d", "world3d_fps"} <= set(ids)

    dialog = NewProjectDialog()
    listed = [dialog.template_list.item(row) for row in range(dialog.template_list.count())]
    offered = [item.data(Qt.UserRole) for item in listed if item.data(Qt.UserRole)]
    assert offered == ids
    # Group headings are separators, not choices.
    assert len(offered) == len(ids) < len(listed)
    assert dialog.template_list.currentItem().data(Qt.UserRole) == "platformer"
    dialog.deleteLater()


def test_blank_project_builds_and_runs(blank_project):
    scene = blank_project.default_scene()
    assert scene.find("Main Camera") is not None
    runtime = Runtime(scene, blank_project.assets, blank_project.viewport)
    runtime.start()
    for _ in range(30):
        runtime.tick(1 / 60)
    assert runtime.errors == []
    assert runtime.scene.find("Main Camera") is not None


def test_player_script_is_loaded_with_properties(platformer_project):
    runtime = _runtime(platformer_project, 20)
    player = runtime.scene.find("Player")
    from pebble.components import ScriptComponent

    component = player.get_component(ScriptComponent)
    assert component is not None
    assert component.behaviour is not None
    assert component.values["speed"] == pytest.approx(6.5)

    cls = peek_script_class("scripts/player.py", platformer_project.root)
    assert cls is not None
    assert {"speed", "jump_force", "max_fall_speed"} <= set(cls.properties)


def test_player_moves_jumps_and_lands(platformer_project):
    runtime = _runtime(platformer_project, 90)
    player = runtime.scene.find("Player")
    start_x = player.transform.world_position.x
    assert 2.3 < player.transform.world_position.y < 2.6
    from pebble.physics import RigidBody

    assert player.get_component(RigidBody).grounded

    runtime.input.feed_key_down("d")
    for _ in range(18):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("d")
    assert player.transform.world_position.x > start_x + 0.8

    for _ in range(30):
        runtime.tick(1 / 60)
    baseline = player.transform.world_position.y
    runtime.input.feed_key_down("space")
    runtime.tick(1 / 60)
    runtime.input.feed_key_up("space")
    # The script applies jump velocity during its update, so the body moves on
    # the following fixed steps.
    for _ in range(4):
        runtime.tick(1 / 60)
    assert player.transform.world_position.y < baseline - 0.05
    for _ in range(90):
        runtime.tick(1 / 60)
    assert 2.3 < player.transform.world_position.y < 2.6
    assert runtime.errors == []


def test_coin_collects_updates_hud_and_scores(platformer_project):
    runtime = _runtime(platformer_project, 30)
    coins = [obj for obj in runtime.scene.iter_objects() if obj.tag == "Coin"]
    assert coins
    player = runtime.scene.find("Player")
    player.transform.world_position = coins[0].transform.world_position.copy()
    for _ in range(4):
        runtime.tick(1 / 60)
    assert runtime.variables.get("score", 0) >= 1
    score_text = runtime.scene.find("Score Text")
    from pebble.ui import UIText

    label = score_text.get_component(UIText)
    assert label is not None
    assert label.text.startswith("Score:")
    assert runtime.errors == []


def test_hazard_respawns_player(platformer_project):
    runtime = _runtime(platformer_project, 30)
    player = runtime.scene.find("Player")
    spikes = [obj for obj in runtime.scene.iter_objects() if obj.tag == "Hazard"]
    assert spikes
    player.transform.world_position = spikes[0].transform.world_position.copy()
    for _ in range(3):
        runtime.tick(1 / 60)
    assert player.transform.world_position.distance_to(Vec2(-8.6, 1.4)) < 1.0
    assert runtime.errors == []


def test_goal_shows_win_message(platformer_project):
    runtime = _runtime(platformer_project, 30)
    player = runtime.scene.find("Player")
    goal = runtime.scene.find("Goal")
    player.transform.world_position = goal.transform.world_position.copy()
    for _ in range(3):
        runtime.tick(1 / 60)
    from pebble.ui import UIText

    label = runtime.scene.find("Score Text").get_component(UIText)
    assert label is not None
    assert "Win" in label.text
    assert runtime.errors == []


def test_project_export_is_runnable(platformer_project, tmp_path):
    destination = tmp_path / "export"
    result = platformer_project.export(str(destination), include_engine=True)
    for name in ("run.py", "Build.bat", "project.pebble", "README.txt"):
        assert os.path.exists(os.path.join(result, name))
    assert os.path.isdir(os.path.join(result, "assets"))
    assert os.path.isdir(os.path.join(result, "scenes"))
    assert os.path.isdir(os.path.join(result, "_engine", "pebble"))
    assert not os.path.isdir(os.path.join(result, "_engine", "pebble", "editor"))

    exported = Project.open(os.path.join(result, "project.pebble"))
    runtime = Runtime(exported.default_scene(), exported.assets, exported.viewport)
    runtime.start()
    for _ in range(20):
        runtime.tick(1 / 60)
    assert runtime.errors == []


def test_depth_template_starts_in_3d_with_a_pitched_chase_camera(depth_project):
    scene = depth_project.default_scene()
    assert scene.is_3d
    camera = scene.camera()
    assert camera is not None
    assert camera.projection == "perspective"
    assert camera.pitch > 10
    assert camera.distance > 10
    assert camera.target is not None and camera.target.name == "Player"

    # Depth is real: scenery sits behind and in front of the play plane.
    assert scene.find("Sky").transform.world_z == pytest.approx(0.0)
    assert scene.find("Moon").transform.world_z > 5
    assert scene.find("Island Far").transform.world_z > 0
    assert scene.find("Player").transform.world_z == pytest.approx(0.0)


def test_depth_template_runs_and_the_player_lands(depth_project):
    runtime = _runtime(depth_project, 90)
    player = runtime.scene.find("Player")
    assert 2.3 < player.transform.world_position.y < 2.6
    image = runtime.capture_frame(640, 360)
    assert not image.isNull()
    assert runtime.renderer3d.draw_calls > 0
    assert runtime.errors == []


def test_depth_camera_orbits_with_q_and_returns(depth_project):
    runtime = _runtime(depth_project, 20)
    camera = runtime.scene.camera()
    start = camera.yaw
    runtime.input.feed_key_down("q")
    for _ in range(20):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("q")
    assert camera.yaw < start - 1.0

    for _ in range(240):
        runtime.tick(1 / 60)
    assert abs(camera.yaw - start) < 0.5
    assert runtime.errors == []


def test_depth_template_keeps_3d_after_saving_and_loading(depth_project):
    scene = depth_project.default_scene()
    restored = Scene.from_dict(scene.to_dict())
    assert restored.is_3d
    assert restored.find("Moon").transform.position_z == pytest.approx(9.2)

    runtime = Runtime(restored, depth_project.assets, depth_project.viewport)
    runtime.start()
    for _ in range(10):
        runtime.tick(1 / 60)
    assert runtime.camera3d.pitch == pytest.approx(22.0)
    assert runtime.errors == []


def test_world_template_builds_solid_lit_boxes(world_project):
    from pebble.components import DirectionalLight, MeshRenderer
    from pebble.physics import BoxCollider

    scene = world_project.default_scene()
    assert scene.is_3d
    assert scene.find("Sun").get_component(DirectionalLight) is not None

    meshes = [obj for obj in scene.iter_objects() if obj.get_component(MeshRenderer)]
    assert len(meshes) >= 10
    solid = [obj for obj in meshes if obj.get_component(BoxCollider) is not None]
    assert len(solid) >= 5
    for obj in solid:
        mesh = obj.get_component(MeshRenderer)
        collider = obj.get_component(BoxCollider)
        assert collider.size.x == pytest.approx(mesh.size.x)
        assert collider.size.y == pytest.approx(mesh.size.y)

    # Gameplay stays on the play plane; only scenery uses depth.
    assert scene.find("Player").transform.world_z == pytest.approx(0.0)
    assert scene.find("Skyline 1").transform.world_z > 5
    assert scene.find("Crate A").get_component(MeshRenderer).yaw == pytest.approx(26.0)


def test_world_template_runs_and_the_player_lands(world_project):
    runtime = _runtime(world_project, 90)
    player = runtime.scene.find("Player")
    # The plaza floor is the world grid: the player stands just above Y 0.
    assert -0.8 < player.transform.world_position.y < -0.6
    image = runtime.capture_frame(640, 360)
    assert not image.isNull()
    assert runtime.renderer3d.draw_calls > 0
    assert runtime.errors == []


def test_world_template_keeps_meshes_and_light_after_saving(world_project):
    scene = world_project.default_scene()
    restored = Scene.from_dict(scene.to_dict())
    from pebble.components import DirectionalLight, MeshRenderer

    ground = restored.find("Ground").get_component(MeshRenderer)
    assert ground.size.x == pytest.approx(56.0)
    assert ground.depth == pytest.approx(56.0)
    sun = restored.find("Sun").get_component(DirectionalLight)
    assert sun.elevation == pytest.approx(52.0)
    assert restored.is_3d


def test_the_two_3d_blocks_templates_are_one_level_with_two_cameras(
        world_project, world_fps_project):
    from pebble.components import Camera, ScriptComponent, SpriteRenderer

    chase_scene = world_project.default_scene()
    eyes_scene = world_fps_project.default_scene()
    chase = chase_scene.find("Main Camera").get_component(Camera)
    eyes = eyes_scene.find("Main Camera").get_component(Camera)
    assert chase.first_person is False
    assert eyes.first_person is True
    assert chase.yaw == pytest.approx(90.0)
    assert eyes.yaw == pytest.approx(90.0)
    assert chase.distance == pytest.approx(10.5)
    assert chase.pitch == pytest.approx(26.0)
    assert chase.fog_start == pytest.approx(8.0)
    assert chase.fog_end == pytest.approx(42.0)
    assert eyes.pitch == pytest.approx(0.0)

    # Both options are the same level, a different point of view, and the same
    # camera-relative controller behind the two look scripts.
    for project in (world_project, world_fps_project):
        assert os.path.exists(project.absolute("scripts/camera_look.py"))
        assert os.path.exists(project.absolute("scripts/player3d.py"))
    for scene in (chase_scene, eyes_scene):
        for name in ("Ground", "Deck A", "Ramp", "Barrel A", "Sun"):
            assert scene.find(name) is not None
        script = scene.find("Player").get_component(ScriptComponent)
        assert script.script == "scripts/player3d.py"
        look = scene.find("Main Camera").get_component(ScriptComponent)
        assert look.script == "scripts/camera_look.py"
        assert look.values["capture_mouse"] is True
        # The character is a modelled group of meshes, not a sprite.
        player = scene.find("Player")
        assert player.get_component(SpriteRenderer) is None
        model = next(child for child in player.children if child.name == "Model")
        assert any(comp.type_name == "MeshRenderer" for child in model.children
                   for comp in child.components)
        # The only extra object in first person is the crosshair.
        chase_names = {item.name for item in chase_scene.iter_objects()}
        eyes_names = {item.name for item in eyes_scene.iter_objects()}
        assert eyes_names - chase_names == {"Crosshair"}
        assert chase_names - eyes_names == set()

    # The chase camera keeps the character visible, first person hides it.
    assert chase_scene.find("Main Camera").get_component(ScriptComponent).values[
        "hide_body"] is False
    assert eyes_scene.find("Main Camera").get_component(ScriptComponent).values[
        "hide_body"] is True


def test_the_world_template_needs_you_to_line_up_with_pickups(world_project):
    from pebble import RigidBody, Vec2

    runtime = _runtime(world_project, 30)
    player = runtime.scene.find("Player")
    body = player.get_component(RigidBody)
    coin = [obj for obj in runtime.scene.iter_objects() if obj.tag == "Coin"][0]
    coin_z = coin.transform.world_z

    # Level with the coin in the scene but three units to the side in depth.
    player.transform.position = coin.transform.world_position.copy()
    player.transform.position_z = coin_z + 3.0
    body.sleeping = False
    for _ in range(6):
        runtime.tick(1 / 60)
    assert runtime.variables.get("score", 0) == 0
    assert coin.alive

    # Line up with it and the pickup fires.
    player.transform.position_z = coin_z
    body.sleeping = False
    for _ in range(6):
        runtime.tick(1 / 60)
    assert runtime.variables.get("score", 0) == 1

    # The same rule applies to spikes: you can walk around them in depth.
    spikes = next(obj for obj in runtime.scene.iter_objects() if obj.tag == "Hazard")
    spike_at = spikes.transform.world_position
    player.transform.position = Vec2(spike_at.x, spike_at.y + 0.31)
    player.transform.position_z = 2.5
    body.sleeping = False
    for _ in range(6):
        runtime.tick(1 / 60)
    assert player.transform.world_position.x == pytest.approx(spike_at.x, abs=0.4)

    player.transform.position_z = 0.0
    body.sleeping = False
    for _ in range(6):
        runtime.tick(1 / 60)
    assert player.transform.world_position.x < -10.0      # sent back to the start


def test_walking_swings_the_arms_and_legs(world_project):
    from pebble.components import MeshRenderer

    runtime = _runtime(world_project, 10)
    player = runtime.scene.find("Player")
    model = next(child for child in player.children if child.name == "Model")
    left = next(child for child in model.children if child.name == "Arm Left").get_component(MeshRenderer)
    right = next(child for child in model.children if child.name == "Arm Right").get_component(MeshRenderer)
    assert left.roll == pytest.approx(0.0, abs=1e-6)

    runtime.input.feed_key_down("w")
    for _ in range(20):
        runtime.tick(1 / 60)
    # The arms swing out of the rest pose, and opposite arms swing opposite ways.
    assert abs(right.roll) > 3.0
    assert right.roll == pytest.approx(-left.roll, abs=0.5)

    runtime.input.feed_key_up("w")
    for _ in range(40):
        runtime.tick(1 / 60)
    assert right.roll == pytest.approx(0.0, abs=0.6)      # standing again


def test_the_modelled_player_keeps_its_shape_whichever_way_it_faces(world_project):
    """Turning the body must rotate it, never squash it sideways."""
    from pebble.components import MeshRenderer, ScriptComponent
    from pebble.render3d import Renderer3D

    runtime = _runtime(world_project, 5)
    player = runtime.scene.find("Player")
    script = player.get_component(ScriptComponent).behaviour
    model = next(child for child in player.children if child.name == "Model")
    renderer = Renderer3D(None)

    def span():
        xs, ys, zs = [], [], []
        for child in model.children:
            mesh = child.get_component(MeshRenderer)
            if mesh is None:
                continue
            for _normal, corners in renderer.mesh_faces(mesh):
                for point in corners:
                    xs.append(point.x)
                    ys.append(point.y)
                    zs.append(point.z)
        return max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)

    script.face(90.0)
    script.turn(1.0)
    across, tall, along = span()
    script.face(0.0)
    script.turn(1.0)
    turned_across, turned_tall, turned_along = span()

    assert turned_tall == pytest.approx(tall, abs=1e-6)    # no vertical squash
    assert along > across                                  # arms sit out to the sides
    assert turned_across > across * 1.5                    # the long axis turns into X


def test_the_body_turns_through_the_angles_between_headings(world_project):
    """A quarter turn sweeps round, instead of snapping to the new heading."""
    from pebble.components import ScriptComponent

    runtime = _runtime(world_project, 5)
    script = runtime.scene.find("Player").get_component(ScriptComponent).behaviour
    script.face(0.0)                 # a quarter turn away from where it stands
    script.turn(1 / 60)              # one frame at 540 deg/s is 9 degrees
    assert script.facing == pytest.approx(81.0, abs=0.5)
    script.turn(1.0)                 # long enough to finish the turn
    assert script.facing == pytest.approx(0.0, abs=0.01)


def test_3d_templates_have_no_stray_particle_cloud(world_project, world_fps_project):
    """A single emitter in the middle of the plaza reads as floating specks."""
    for project in (world_project, world_fps_project):
        runtime = _runtime(project, 2)
        assert runtime.scene.find("Fireflies") is None
        for obj in runtime.scene.iter_objects():
            for comp in obj.components:
                if comp.type_name == "ParticleEmitter":
                    assert not comp.emitting


def test_3d_scenes_are_folded_into_collapsible_groups(qapp, tmp_path):
    """A demo opens as a few short branches in the hierarchy, not forty rows."""
    for template in ("world3d", "depth3d"):
        project = Project.create(str(tmp_path / template), template, template)
        scene = project.default_scene()
        groups = {obj.name: obj for obj in scene.objects
                  if obj.children and [c.type_name for c in obj.components] == ["Transform"]}
        assert {"Scenery", "Pickups", "Hazards"} <= set(groups)
        # The level itself lives inside those groups, not loose at the top.
        assert scene.find("Ground").parent in groups.values()
        coin = next(obj for obj in scene.iter_objects() if obj.tag == "Coin")
        assert coin.parent is groups["Pickups"]


def test_first_person_movement_follows_the_mouse(world_fps_project):
    from pebble.components import Camera, ScriptComponent

    runtime = _runtime(world_fps_project, 30)
    player = runtime.scene.find("Player")
    camera_obj = runtime.scene.find("Main Camera")
    look = camera_obj.get_component(ScriptComponent).behaviour
    assert camera_obj.get_component(Camera).yaw == pytest.approx(90.0)

    # Looking down +X, W walks forwards instead of jumping.
    start = player.transform.world_position.copy()
    runtime.input.feed_key_down("w")
    for _ in range(30):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("w")
    assert player.transform.world_position.x > start.x + 1.0
    assert player.transform.position_z == pytest.approx(0.0, abs=1e-6)

    # Walking +X left the body facing +X, where it started: the arms are out to
    # the sides (along Z), not in front and behind.
    model = next(child for child in player.children if child.name == "Model")
    arm = next(child for child in model.children if child.name == "Arm Right")
    assert abs(arm.transform.position.x) < 0.05
    assert arm.transform.position_z < -0.25

    # Orbiting the camera does not turn the character on the spot.
    look.yaw = 270.0
    for _ in range(4):
        runtime.tick(1 / 60)
    assert arm.transform.position_z < -0.25

    look.yaw = 90.0
    for _ in range(4):
        runtime.tick(1 / 60)
    assert arm.transform.position_z < -0.25

    # Turn to face +Z and the same key walks into the scene, not along world X.
    look.yaw = 0.0
    runtime.tick(1 / 60)
    before = player.transform.world_position.copy()
    runtime.input.feed_key_down("w")
    for _ in range(12):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("w")
    assert player.transform.position_z > 0.8
    assert abs(player.transform.world_position.x - before.x) < 0.1
    # Walking into the scene turned the body to face +Z: the arms swung round to
    # sit either side of the new heading.
    assert arm.transform.position.x > 0.25
    assert abs(arm.transform.position_z) < 0.05
    # The chase camera and the view follow that depth.
    assert camera_obj.transform.world_z == pytest.approx(
        player.transform.world_z, abs=0.2)
    assert runtime.camera3d.eye.z == pytest.approx(player.transform.world_z, abs=0.2)

    # A / D strafe across the view instead of only moving along world X.
    look.yaw = 90.0
    runtime.tick(1 / 60)
    depth = player.transform.position_z
    runtime.input.feed_key_down("d")
    for _ in range(10):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("d")
    assert player.transform.position_z < depth - 0.5

    # Depth is kept on the level, because physics only simulates XY.
    look.yaw = 0.0
    runtime.input.feed_key_down("w")
    for _ in range(150):
        runtime.tick(1 / 60)
    runtime.input.feed_key_up("w")
    assert player.transform.position_z == pytest.approx(4.0, abs=1e-6)
    assert runtime.errors == []


def test_first_person_jumps_with_space_and_locks_the_mouse(world_fps_project):
    from pebble.components import ScriptComponent
    from pebble.physics import RigidBody

    runtime = _runtime(world_fps_project, 30)
    player = runtime.scene.find("Player")
    assert player.get_component(RigidBody).grounded
    assert runtime.input.mouse_lock_wanted is True
    assert runtime.input.mouse_locked is False   # no view is showing the game

    baseline = player.transform.world_position.y
    runtime.input.feed_key_down("space")
    runtime.tick(1 / 60)
    runtime.input.feed_key_up("space")
    for _ in range(6):
        runtime.tick(1 / 60)
    assert player.transform.world_position.y < baseline - 0.2

    camera_obj = runtime.scene.find("Main Camera")
    assert camera_obj.get_component(ScriptComponent).values["hide_body"] is True
    assert runtime.errors == []


def test_first_person_template_hides_the_player_and_draws_the_pickups(
        world_fps_project):
    from pebble.components import SpriteRenderer

    runtime = _runtime(world_fps_project, 30)
    assert runtime.errors == []
    assert runtime.camera3d.first_person is True
    from pebble.components import MeshRenderer

    player = runtime.scene.find("Player")
    model = next(child for child in player.children if child.name == "Model")
    assert model.active is False

    # A solid pickup in front of the camera: hiding its mesh changes the frame.
    coin = [obj for obj in runtime.scene.iter_objects() if obj.tag == "Coin"][0]
    coin_mesh = coin.get_component(MeshRenderer)
    assert coin_mesh.visible is True
    coin.transform.position = Vec2(player.transform.world_position.x + 3.0,
                                   player.transform.world_position.y)
    coin.transform.position_z = 0.0
    with_coin = runtime.capture_frame(640, 360)
    coin_mesh.visible = False
    without_coin = runtime.capture_frame(640, 360)
    assert not with_coin.isNull()
    assert with_coin != without_coin
    assert runtime.renderer3d.draw_calls > 0
