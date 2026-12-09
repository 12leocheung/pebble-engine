import fs from "node:fs";
import "./js/components.js";
import { sceneFromJSON } from "./js/scene.js";
import { Renderer3D } from "./js/render3d.js";

const data = JSON.parse(fs.readFileSync("projects/world3d/scenes/Main.pebblescene", "utf8"));
const scene = sceneFromJSON(data);
const reader = new Renderer3D(null);
const player = scene.find("Player");
const model = player.children.find((c) => c.name === "Model");
console.log("model children", model.children.map((c) => `${c.name}:${c.components.map((x) => x.typeName).join(",")}`).slice(0, 3));
let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity, faces = 0;
for (const part of model.children) {
  for (const comp of part.components) {
    if (comp.typeName !== "MeshRenderer") continue;
    for (const [, corners] of reader.meshFaces(comp)) {
      faces += 1;
      for (const p of corners) {
        minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
        minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
        minZ = Math.min(minZ, p.z); maxZ = Math.max(maxZ, p.z);
      }
    }
  }
}
console.log("faces", faces, "w", (maxX - minX).toFixed(3), "h", (maxY - minY).toFixed(3), "d", (maxZ - minZ).toFixed(3));
