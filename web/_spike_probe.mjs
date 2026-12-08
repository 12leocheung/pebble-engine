import { readFileSync } from "node:fs";
import { Vec2 } from "./js/math.js";
import { sceneFromJSON } from "./js/scene.js";
import "./js/components.js";
import "./js/behaviours.js";
import { Runtime } from "./js/runtime.js";

const base = new URL("./projects/world3d/", import.meta.url);
const project = JSON.parse(readFileSync(new URL("project.pebble", base), "utf8"));
const scene = sceneFromJSON(JSON.parse(readFileSync(new URL(project.start_scene, base), "utf8")));
const runtime = new Runtime(scene, null, project.viewport, null);
runtime.start();
const tick = (n) => { for (let i = 0; i < n; i += 1) runtime.tick(1 / 60); };
tick(20);

const player = scene.find("Player");
const spikes = scene.allObjects().find((object) => object.name === "Spikes");
console.log("spikes at", spikes.transform.worldPosition, "player at", player.transform.worldPosition);
const trig = spikes.components.filter((c) => c.typeName === "BoxCollider");
console.log("triggers", trig.map((c) => [c.worldCenter().x, c.worldCenter().y, c.size.x, c.size.y]));

player.transform.worldPosition = spikes.transform.worldPosition.add(new Vec2(0.5, 0));
player.getComponent("RigidBody").sleeping = false;
console.log("teleported to", player.transform.worldPosition);
for (let i = 0; i < 6; i += 1) {
  runtime.tick(1 / 60);
  console.log(i, player.transform.worldPosition.x.toFixed(2), player.transform.worldPosition.y.toFixed(2),
    runtime.physics.events.length, runtime.physics.events.map((e) => e[0]).join(","));
}
