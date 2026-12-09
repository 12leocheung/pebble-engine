// Node regression tests for the Pebble web runtime.
// Run with: node --test web/tests
//
// These load the exported project files exactly like the browser does, so a
// change to the JSON format or the engine breaks them the same way.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { Vec2, Vec3, Color, matInverse, matApply, matMult } from "../js/math.js";
import { sceneFromJSON, sceneToJSON } from "../js/scene.js";
import "../js/components.js";
import "../js/behaviours.js";
import { PhysicsWorld } from "../js/physics.js";
import { GraphRunner } from "../js/vscript.js";
import { Camera3D, Light3D } from "../js/render3d.js";
import { Runtime } from "../js/runtime.js";

const readProject = (slug) => {
  const base = new URL(`../projects/${slug}/`, import.meta.url);
  const project = JSON.parse(readFileSync(new URL("project.pebble", base), "utf8"));
  const scene = JSON.parse(readFileSync(new URL(project.start_scene, base), "utf8"));
  return { project, scene };
};

const loadProject = (slug) => {
  const { project, scene } = readProject(slug);
  return {
    project,
    scene: sceneFromJSON(scene, { warn: (message) => { throw new Error(message); } }),
  };
};

const tick = (runtime, frames) => {
  for (let index = 0; index < frames; index += 1) runtime.tick(1 / 60);
};

test("matrices compose and invert like the desktop engine", () => {
  const local = [2, 0, 0, 2, 5, -3];
  const inverse = matInverse(local);
  const point = new Vec2(7, 11);
  const roundTrip = matApply(inverse, matApply(local, point));
  assert.ok(Math.abs(roundTrip.x - point.x) < 1e-9);
  assert.ok(Math.abs(roundTrip.y - point.y) < 1e-9);

  const parent = matMult([1, 0, 0, 1, 10, 0], [0, -1, 1, 0, 0, 0]);
  const rotated = matApply(parent, new Vec2(1, 0));
  assert.ok(Math.abs(rotated.x - 10) < 1e-9);
  assert.ok(Math.abs(rotated.y - 1) < 1e-9);
});

test("scene loading keeps positions, parents, refs and components", () => {
  const { scene } = loadProject("platformer");
  const player = scene.find("Player");
  assert.equal(player.getComponent("RigidBody").body_type, "dynamic");
  assert.equal(player.getComponent("Script").script, "scripts/player.py");
  assert.equal(player.tag, "Player");
  assert.ok(Math.abs(player.transform.worldPosition.x + 8.6) < 1e-6);
  assert.ok(Math.abs(player.transform.worldPosition.y - 1.4) < 1e-6);

  const ground = scene.find("Ground");
  const grass = ground.children[0].name === "Grass Top" ? ground.children[0] : ground.children[1];
  assert.equal(grass.parent, ground);
  assert.ok(Math.abs(grass.transform.worldPosition.y - (3.6 - 0.92)) < 1e-6);

  const camera = scene.find("Main Camera").getComponent("Camera");
  assert.equal(camera.target, player);
  assert.equal(scene.renderMode, "2d");

  const restored = sceneToJSON(scene);
  const again = sceneFromJSON(JSON.parse(JSON.stringify(restored)));
  assert.equal(again.find("Player").getComponent("Script").values.speed, 6.5);
  assert.equal(again.find("Main Camera").getComponent("Camera").target.name, "Player");
});

test("a falling body lands on the floor and turns into a sleeping body", () => {
  const scene = sceneFromJSON({
    name: "Physics",
    background: { $color: [0, 0, 0, 1] },
    gravity: { $vec2: [0, 32] },
    objects: [
      {
        id: "floor",
        name: "Floor",
        components: [
          { type: "Transform", position: { $vec2: [0, 4] } },
          { type: "BoxCollider", size: { $vec2: [10, 1] } },
        ],
      },
      {
        id: "box",
        name: "Box",
        components: [
          { type: "Transform", position: { $vec2: [0, 0] } },
          { type: "BoxCollider", size: { $vec2: [1, 1] } },
          { type: "RigidBody", freeze_rotation: true },
        ],
      },
    ],
  });
  const world = new PhysicsWorld(scene);
  world.syncFromScene();
  for (let frame = 0; frame < 180; frame += 1) world.step(1 / 60);
  const body = scene.find("Box").transform.worldPosition;
  assert.ok(body.y > 3.0 && body.y < 3.6, `box should rest on the floor, got ${body.y}`);
  assert.equal(scene.find("Box").getComponent("RigidBody").sleeping, true);
});

test("solid colliders only block inside their depth", () => {
  const scene = sceneFromJSON({
    name: "DepthSolid",
    gravity: { $vec2: [0, 0] },
    objects: [
      {
        id: "wall",
        name: "Wall",
        components: [
          { type: "Transform", position: { $vec2: [0, 0] } },
          { type: "BoxCollider", size: { $vec2: [1, 4] }, depth: 1 },
        ],
      },
      {
        id: "ball",
        name: "Ball",
        components: [
          { type: "Transform", position: { $vec2: [-3, 0] } },
          { type: "CircleCollider", radius: 0.4, depth: 1 },
          { type: "RigidBody", freeze_rotation: true },
        ],
      },
    ],
  });
  const world = new PhysicsWorld(scene);
  world.syncFromScene();
  const ball = scene.find("Ball");
  const body = ball.getComponent("RigidBody");

  // Lined up in Z the wall is solid: the ball stops just short of it.
  ball.transform.position_z = 0;
  body.velocity = new Vec2(6, 0);
  for (let frame = 0; frame < 60; frame += 1) world.step(1 / 60);
  assert.ok(ball.transform.worldPosition.x < -0.5);

  // Three units away in depth the same wall is out of the way.
  ball.transform.worldPosition = new Vec2(-3, 0);
  ball.transform.position_z = 3;
  body.velocity = new Vec2(6, 0);
  body.sleeping = false;
  for (let frame = 0; frame < 60; frame += 1) world.step(1 / 60);
  assert.ok(ball.transform.worldPosition.x > 1);
});

test("triggers can be limited in depth", () => {
  const scene = sceneFromJSON({
    name: "DepthTrigger",
    background: { $color: [0, 0, 0, 1] },
    gravity: { $vec2: [0, 32] },
    objects: [
      {
        id: "player",
        name: "Player",
        components: [
          { type: "Transform", position: { $vec2: [2.9, 0] } },
          { type: "CircleCollider", radius: 0.5, depth: 1 },
        ],
      },
      {
        id: "zone",
        name: "Zone",
        components: [
          { type: "Transform", position: { $vec2: [3, 0] } },
          { type: "BoxCollider", size: { $vec2: [2, 2] }, is_trigger: true, depth: 1 },
        ],
      },
    ],
  });
  const world = new PhysicsWorld(scene);
  world.syncFromScene();
  const player = scene.find("Player");
  const kinds = () => world.step(1 / 60).map((event) => event[0]);

  player.transform.position_z = 0.5;
  assert.ok(kinds().includes("trigger_enter"));

  // Two units away in Z is not an overlap, even though XY still overlaps.
  player.transform.position_z = 2.0;
  assert.ok(kinds().includes("trigger_exit"));

  player.transform.position_z = 0.5;
  assert.ok(kinds().includes("trigger_enter"));
});

test("triggers fire enter events and raycasts find the floor", () => {
  const scene = sceneFromJSON({
    name: "Triggers",
    background: { $color: [0, 0, 0, 1] },
    gravity: { $vec2: [0, 0] },
    objects: [
      {
        id: "zone",
        name: "Zone",
        components: [
          { type: "Transform", position: { $vec2: [1, 0] } },
          { type: "BoxCollider", size: { $vec2: [2, 2] }, is_trigger: true },
        ],
      },
      {
        id: "player",
        name: "Player",
        tag: "Player",
        components: [
          { type: "Transform", position: { $vec2: [0, 0] } },
          { type: "BoxCollider", size: { $vec2: [1, 1] } },
          { type: "RigidBody", freeze_rotation: true },
        ],
      },
    ],
  });
  const world = new PhysicsWorld(scene);
  const runtime = new Runtime(scene, null, [640, 360]);
  runtime.physics = world;
  const events = world.step(1 / 60);
  const enters = events.filter((event) => event[0] === "trigger_enter");
  assert.ok(enters.length >= 1);
  const hit = world.raycast(new Vec2(1, -5), new Vec2(0, 1), 10, true);
  assert.ok(hit && hit.gameObject.name === "Zone", "ray should hit the trigger zone");
  assert.ok(hit.distance > 3.9 && hit.distance < 4.1);
  const blocked = world.raycast(new Vec2(1, -5), new Vec2(0, 1), 10, false);
  assert.equal(blocked, null, "triggers are transparent unless asked for");
});

test("visual scripting shares globals and sets UI text", () => {
  const scene = sceneFromJSON({
    name: "Graph",
    background: { $color: [0, 0, 0, 1] },
    gravity: { $vec2: [0, 32] },
    objects: [
      {
        id: "hud",
        name: "HUD",
        components: [{ type: "Transform" }, { type: "Canvas", reference: { $vec2: [1280, 720] } }],
        children: [
          {
            id: "label",
            name: "Score Text",
            components: [
              { type: "Transform" },
              { type: "UIText", text: "Score: 0" },
            ],
          },
        ],
      },
      {
        id: "coin",
        name: "Coin",
        components: [
          { type: "Transform", position: { $vec2: [0, 0] } },
          {
            type: "VisualScript",
            graph: {
              format: "pebble.graph/1",
              nodes: [
                { id: "start", type: "event_start", props: {} },
                { id: "find", type: "get_object_by_name", props: { name: "Score Text" } },
                { id: "change", type: "var_change", props: { name: "score", scope: "global" } },
                { id: "get", type: "var_get", props: { name: "score", scope: "global" } },
                { id: "prefix", type: "value_string", props: { value: "Score: " } },
                { id: "join", type: "text_join", props: {} },
                { id: "label", type: "action_set_text", props: {} },
              ],
              edges: [
                { from: "start", from_port: "then", to: "change", to_port: "in" },
                { from: "change", from_port: "then", to: "label", to_port: "in" },
                { from: "find", from_port: "value", to: "label", to_port: "target" },
                { from: "prefix", from_port: "value", to: "join", to_port: "a" },
                { from: "get", from_port: "value", to: "join", to_port: "b" },
                { from: "join", from_port: "result", to: "label", to_port: "text" },
              ],
              variables: { score: 0 },
            },
          },
        ],
      },
    ],
  });
  const runtime = new Runtime(scene, null, [640, 360]);
  runtime.start();
  tick(runtime, 4);
  assert.equal(runtime.variables.score, 1);
  const text = scene.find("Score Text").getComponent("UIText").text;
  assert.match(text, /Score:\s*1/);
  assert.deepEqual(runtime.errors, []);
});

test("the perspective camera projects, clips and unprojects", () => {
  const camera = new Camera3D({ viewport: [800, 600], distance: 10 });
  const center = camera.project(new Vec3(0, 0, 0));
  assert.ok(Math.abs(center[0] - 400) < 1e-6);
  assert.ok(Math.abs(center[1] - 300) < 1e-6);
  assert.ok(center[2] > 9);
  assert.equal(camera.project(new Vec3(0, 0, -50)), null);

  const eyes = new Camera3D({
    focus: { x: 2, y: 3, z: 4 },
    yaw: 0,
    pitch: 0,
    firstPerson: true,
    viewport: [800, 600],
  });
  const ahead = eyes.project(new Vec3(2, 3, 14));
  assert.ok(Math.abs(ahead[0] - 400) < 1e-6);
  assert.ok(Math.abs(ahead[1] - 300) < 1e-6);
  const plane = eyes.screenToPlane(new Vec2(400, 300), 14);
  assert.ok(Math.abs(plane.x - 2) < 0.5 && Math.abs(plane.y - 3) < 0.001);

  const sideways = new Camera3D({
    focus: { x: 2, y: 3, z: 4 },
    yaw: 90,
    pitch: 0,
    firstPerson: true,
    viewport: [800, 600],
  });
  const right = sideways.project(new Vec3(12, 3, 4));
  assert.ok(Math.abs(right[0] - 400) < 1e-6);

  const light = new Light3D({ yaw: -35, elevation: 52, ambient: 0.4 });
  const top = light.factor(new Vec3(0, -1, 0));
  const bottom = light.factor(new Vec3(0, 1, 0));
  assert.ok(top > bottom);
});

test("every exported template loads and plays", () => {
  for (const slug of ["blank", "blank3d", "platformer", "depth3d", "world3d", "world3d_fps"]) {
    const { project, scene } = loadProject(slug);
    const runtime = new Runtime(scene, null, project.viewport, null);
    runtime.start();
    tick(runtime, 90);
    assert.deepEqual(runtime.errors, [], `${slug} should run without errors`);
    assert.ok(scene.allObjects().length >= 4, `${slug} should have objects`);
  }
});

test("each spike tooth has its own small trigger", () => {
  const { project, scene } = loadProject("world3d");
  const runtime = new Runtime(scene, null, project.viewport, null);
  runtime.start();
  tick(runtime, 20);

  const player = scene.find("Player");
  const spikes = scene.allObjects().find((object) => object.name === "Spikes");
  const triggers = spikes.components.filter((comp) => comp.typeName === "BoxCollider");
  assert.equal(triggers.length, 3);
  assert.deepEqual(triggers.map((comp) => comp.offset.x), [-0.55, 0, 0.55]);
  assert.ok(triggers.every((comp) => comp.size.x < 0.5 && comp.is_trigger));

  // Walking into a tooth sends the player back to the start of the level.
  const startX = player.transform.worldPosition.x;
  player.transform.worldPosition = spikes.transform.worldPosition.add(new Vec2(0.5, 0));
  player.getComponent("RigidBody").sleeping = false;
  tick(runtime, 6);
  // The hazard sends the player back to the start before the next frame.
  assert.ok(Math.abs(player.transform.worldPosition.x - startX) < 0.2);
});

test("the platformer moves, lands and scores in the web runtime", () => {
  const { project, scene } = loadProject("platformer");
  const runtime = new Runtime(scene, null, project.viewport, null);
  runtime.start();
  tick(runtime, 90);
  const player = scene.find("Player");
  assert.ok(player.transform.worldPosition.y > 2.3 && player.transform.worldPosition.y < 2.7);
  assert.equal(player.getComponent("RigidBody").grounded, true);

  const start = player.transform.worldPosition.x;
  runtime.input.feedKeyDown("d");
  tick(runtime, 18);
  runtime.input.feedKeyUp("d");
  assert.ok(player.transform.worldPosition.x > start + 0.8);

  const coin = scene.allObjects().find((object) => object.tag === "Coin" && object.alive);
  assert.ok(coin);
  player.transform.worldPosition = coin.transform.worldPosition.copy();
  tick(runtime, 6);
  assert.ok(runtime.variables.score >= 1);
  assert.match(scene.find("Score Text").getComponent("UIText").text, /[1-9]/);
});

test("3D templates walk relative to the camera and lock the mouse", () => {
  const { project, scene } = loadProject("world3d_fps");
  const runtime = new Runtime(scene, null, project.viewport, null);
  runtime.start();
  tick(runtime, 20);
  assert.equal(runtime.input.mouseLockWanted, true);
  assert.equal(runtime.input.mouseLocked, false);   // no DOM view attached in a test

  const player = scene.find("Player");
  const start = player.transform.worldPosition.x;
  runtime.input.feedKeyDown("w");
  tick(runtime, 20);
  runtime.input.feedKeyUp("w");
  assert.ok(player.transform.worldPosition.x > start + 0.8);

  const look = scene.find("Main Camera").getComponent("Script").behaviour;
  look.yaw = 0;
  runtime.tick(1 / 60);
  const before = player.transform.worldPosition.x;
  runtime.input.feedKeyDown("w");
  tick(runtime, 12);
  runtime.input.feedKeyUp("w");
  assert.ok(player.transform.position_z > 0.5);
  assert.ok(Math.abs(player.transform.worldPosition.x - before) < 0.2);

  // Walking into the scene turned the body to face +Z: the arms swung round to
  // sit either side of the new heading.
  const model = player.children.find((child) => child.name === "Model");
  const arm = model.children.find((child) => child.name === "Arm Right");
  assert.ok(arm.transform.position.x > 0.25);
  assert.ok(Math.abs(arm.transform.position_z) < 0.05);

  // Orbiting the camera does not turn the character on the spot.
  look.yaw = 270;
  tick(runtime, 6);
  assert.ok(arm.transform.position.x > 0.25);

  look.yaw = 90;
  tick(runtime, 6);
  assert.ok(arm.transform.position.x > 0.25);

  // Walking swings the arms, and opposite arms swing opposite ways.
  const leftArm = model.children.find((child) => child.name === "Arm Left").getComponent("MeshRenderer");
  const rightArm = arm.getComponent("MeshRenderer");
  runtime.input.feedKeyDown("w");
  tick(runtime, 20);
  runtime.input.feedKeyUp("w");
  assert.ok(Math.abs(rightArm.roll) > 3);
  assert.ok(Math.abs(rightArm.roll + leftArm.roll) < 1);
  tick(runtime, 40);
  assert.ok(Math.abs(rightArm.roll) < 0.6);        // back to standing
  assert.deepEqual(runtime.errors, []);
});

test("colors parse from hex with alpha", () => {
  const color = Color.fromHex("#1b2230f2");
  assert.ok(Math.abs(color.a - 0xf2 / 255) < 1e-3);
  assert.equal(color.css(0.5).startsWith("rgba(27, 34, 48, 0.47"), true);
});
