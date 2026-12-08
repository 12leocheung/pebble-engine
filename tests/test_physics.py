"""Physics solver behaviour."""

from __future__ import annotations

import math

import pytest

from pebble.math2d import Vec2
from pebble.physics import BoxCollider, CircleCollider, PhysicsWorld, RigidBody
from pebble.scene import Scene


def _ground(scene, position=Vec2(0, 3.0), size=Vec2(20, 1)):
    ground = scene.create_object("Ground")
    ground.transform.position = position
    collider = ground.add_component(BoxCollider)
    collider.size = size
    body = ground.add_component(RigidBody)
    body.body_type = "static"
    return ground


def _circle(scene, position, radius=0.5):
    ball = scene.create_object("Ball")
    ball.transform.position = position
    collider = ball.add_component(CircleCollider)
    collider.radius = radius
    body = ball.add_component(RigidBody)
    body.body_type = "dynamic"
    body.freeze_rotation = True
    body.restitution = 0.0
    return ball


def _run(world, steps=180):
    for _ in range(steps):
        world.step(1 / 60)


def test_circle_falls_and_rests_on_ground(qapp):
    scene = Scene("Drop")
    ground = _ground(scene)
    ball = _circle(scene, Vec2(0, 0))
    world = PhysicsWorld(scene)
    world.sync_from_scene()
    _run(world, 240)
    assert ball.transform.world_position.y == pytest.approx(2.0, abs=0.03)
    assert ball.get_component(RigidBody).grounded


def test_fast_falling_body_is_not_tunnelled(qapp):
    scene = Scene("Fast")
    _ground(scene)
    ball = _circle(scene, Vec2(0, -10))
    body = ball.get_component(RigidBody)
    body.velocity = Vec2(0, 1000)
    world = PhysicsWorld(scene)
    world.sync_from_scene()
    _run(world, 240)
    assert ball.transform.world_position.y == pytest.approx(2.0, abs=0.1)


def test_box_stack_is_stable(qapp):
    scene = Scene("Stack")
    _ground(scene)
    boxes = []
    for index in range(3):
        box = scene.create_object(f"Box{index}")
        box.transform.position = Vec2(0, 2.0 - index * 1.0)
        collider = box.add_component(BoxCollider)
        collider.size = Vec2(1, 1)
        body = box.add_component(RigidBody)
        body.body_type = "dynamic"
        body.friction = 0.6
        body.restitution = 0.0
        boxes.append(box)
    world = PhysicsWorld(scene)
    world.sync_from_scene()
    _run(world, 300)
    settled = [box.transform.world_position.copy() for box in boxes]
    _run(world, 90)
    ys = sorted(box.transform.world_position.y for box in boxes)
    # Bottom box rests on the ground; the other two stack above it without
    # sinking noticeably or sliding away.
    assert ys[2] == pytest.approx(2.03, abs=0.18)
    assert ys[1] - ys[0] > 0.85
    assert ys[2] - ys[1] > 0.85
    for box, before in zip(boxes, settled):
        assert abs(box.transform.world_position.x) < 0.25
        assert box.transform.world_position.distance_to(before) < 0.03


def test_raycast_hits_nearest_collider(qapp):
    scene = Scene("Ray")
    ground = _ground(scene)
    world = PhysicsWorld(scene)
    world.sync_from_scene()
    hit = world.raycast(Vec2(3, -5), Vec2(0, 1), 30)
    assert hit is not None
    assert hit.game_object is ground
    assert hit.point.y == pytest.approx(2.5, abs=0.05)
    assert world.raycast(Vec2(3, -5), Vec2(0, -1), 5) is None


def test_trigger_reports_enter_and_exit(qapp):
    scene = Scene("Trigger")
    player = _circle(scene, Vec2(0, 0))
    zone = scene.create_object("Zone")
    zone.transform.position = Vec2(3, 0)
    collider = zone.add_component(BoxCollider)
    collider.size = Vec2(2, 2)
    collider.is_trigger = True
    world = PhysicsWorld(scene)
    world.sync_from_scene()

    player.transform.position = Vec2(2.9, 0)
    events = world.step(1 / 60)
    kinds = [event[0] for event in events]
    assert "trigger_enter" in kinds

    player.transform.position = Vec2(20, 0)
    events = world.step(1 / 60)
    kinds = [event[0] for event in events]
    assert "trigger_exit" in kinds


def test_triggers_can_be_limited_in_depth(qapp):
    scene = Scene("DepthTrigger")
    player = _circle(scene, Vec2(2.9, 0))
    zone = scene.create_object("Zone")
    zone.transform.position = Vec2(3, 0)
    zone_collider = zone.add_component(BoxCollider)
    zone_collider.size = Vec2(2, 2)
    zone_collider.is_trigger = True
    world = PhysicsWorld(scene)
    world.sync_from_scene()

    # Depth 0 keeps the ordinary 2D trigger: overlapping in XY is enough.
    assert "trigger_enter" in [event[0] for event in world.step(1 / 60)]

    # With a depth on both sides, two units apart in Z is not an overlap.
    player.get_component(CircleCollider).depth = 1.0
    zone_collider.depth = 1.0
    player.transform.position_z = 2.0
    assert "trigger_exit" in [event[0] for event in world.step(1 / 60)]

    # Lining up inside the two half-depths fires again.
    player.transform.position_z = 0.5
    assert "trigger_enter" in [event[0] for event in world.step(1 / 60)]

    # Walking on past the teeth still leaves the zone in Z too.
    player.transform.position_z = -3.0
    assert "trigger_exit" in [event[0] for event in world.step(1 / 60)]


def test_solid_colliders_only_block_inside_their_depth(qapp):
    scene = Scene("DepthSolid")
    scene.gravity = Vec2(0, 0)
    wall = scene.create_object("Wall")
    wall.transform.position = Vec2(0, 0)
    wall_collider = wall.add_component(BoxCollider)
    wall_collider.size = Vec2(1, 4)
    wall_collider.depth = 1.0

    ball = _circle(scene, Vec2(-3, 0), radius=0.4)
    ball.get_component(CircleCollider).depth = 1.0
    body = ball.get_component(RigidBody)
    world = PhysicsWorld(scene)
    world.sync_from_scene()

    # Lined up in Z the wall is solid: the ball stops just short of it.
    ball.transform.position_z = 0.0
    body.velocity = Vec2(6, 0)
    for _ in range(60):
        world.step(1 / 60)
    assert ball.transform.world_position.x < -0.5

    # Three units away in depth the same wall is out of the way.
    ball.transform.position = Vec2(-3, 0)
    ball.transform.position_z = 3.0
    body.velocity = Vec2(6, 0)
    body.sleeping = False
    for _ in range(60):
        world.step(1 / 60)
    assert ball.transform.world_position.x > 1.0


def test_bodies_fall_asleep_when_settled(qapp):
    scene = Scene("Sleep")
    _ground(scene)
    balls = [_circle(scene, Vec2(-2 + i * 1.2, 0)) for i in range(4)]
    world = PhysicsWorld(scene)
    world.sync_from_scene()
    _run(world, 600)
    sleeping = [ball.get_component(RigidBody).sleeping for ball in balls]
    assert all(sleeping)
