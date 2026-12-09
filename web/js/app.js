// Pebble web: hub, project loading and the editor shell.
//
// Everything is static: the browser fetches `projects/index.json`, then the
// same `project.pebble` and `.pebblescene` files the desktop editor saves.

import "./components.js";
import "./physics.js";
import "./ui.js";
import "./behaviours.js";

import { Vec2 } from "./math.js";
import { AssetStore } from "./assets.js";
import { sceneFromJSON } from "./scene.js";
import { Runtime } from "./runtime.js";
import { Three3D } from "./three3d.js";
import { Editor } from "./editor.js";

const state = {
  manifest: null,
  project: null,
  editor: null,
  raf: 0,
  last: 0,
  base: "",
  gl: null,
  glView: null,
};

const $ = (id) => document.getElementById(id);

class Project {
  constructor(entry, base) {
    this.entry = entry;
    this.base = base;
    this.root = `${base}projects/${entry.slug}/`;
    this.data = null;
    this.sceneData = null;
    this.viewport = [1280, 720];
    this.assets = new AssetStore(this.root);
  }

  async load() {
    const response = await fetch(this.root + "project.pebble");
    if (!response.ok) throw new Error(`Could not load project (${response.status})`);
    this.data = await response.json();
    this.viewport = this.data.viewport || [1280, 720];
    const sceneResponse = await fetch(this.url(this.data.start_scene));
    if (!sceneResponse.ok) throw new Error(`Could not load scene (${sceneResponse.status})`);
    this.sceneData = await sceneResponse.json();
    return this.sceneFromFile();
  }

  url(path) {
    return this.root + String(path).replace(/^\//, "");
  }

  sceneFromFile() {
    if (!this.sceneData) return null;
    return sceneFromJSON(JSON.parse(JSON.stringify(this.sceneData)), {
      warn: (message) => console.warn(message),
    });
  }

  async loadScene(path) {
    const response = await fetch(this.url(path));
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return sceneFromJSON(await response.json(), { warn: (message) => console.warn(message) });
  }
}

async function init() {
  document.body.classList.add("booting");
  try {
    const response = await fetch("projects/index.json");
    if (!response.ok) throw new Error(`Could not load the project list (${response.status})`);
    state.manifest = await response.json();
  } catch (error) {
    showFatal(`Could not load the project list: ${error.message}. Serve this folder over HTTP (not file://).`);
    return;
  }
  document.body.classList.remove("booting");
  window.addEventListener("hashchange", route);
  document.addEventListener("pointerdown", () => {
    if (state.editor) state.editor.audio.resume();
  }, { once: false });
  if (new URLSearchParams(location.search).has("selftest")) {
    runSelftest();
    return;
  }
  renderHub();
  route();
}

function showFatal(message) {
  const node = $("fatal");
  if (!node) return;
  node.hidden = false;
  node.textContent = message;
}

// -- hub --------------------------------------------------------------------

function renderHub() {
  const cards = $("project-cards");
  if (!cards || !state.manifest) return;
  cards.innerHTML = "";
  for (const entry of state.manifest.projects) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "project-card";
    card.style.setProperty("--accent", entry.accent || "#5aa9e6");
    card.innerHTML = `
      <span class="thumb"><img alt="" loading="lazy"></span>
      <span class="card-body">
        <span class="card-title"><strong></strong><em class="badge"></em></span>
        <span class="card-tagline"></span>
        <span class="card-meta"></span>
      </span>`;
    const image = card.querySelector("img");
    image.src = entry.thumbnail;
    image.alt = `${entry.name} preview`;
    card.querySelector("strong").textContent = entry.name;
    card.querySelector(".badge").textContent = entry.mode;
    card.querySelector(".card-tagline").textContent = entry.tagline || entry.description;
    card.querySelector(".card-meta").textContent = (entry.features || []).join(" · ");
    card.addEventListener("click", () => {
      location.hash = `#/edit/${entry.slug}`;
    });
    cards.appendChild(card);
  }
  const count = $("hub-count");
  if (count) count.textContent = `${state.manifest.projects.length} starter projects`;
  const version = $("hub-version");
  if (version) version.textContent = `Pebble web · engine ${state.manifest.engine || "1.0"}`;
}

// -- routing ----------------------------------------------------------------

async function route() {
  const match = /^#\/edit\/([a-z0-9_-]+)$/i.exec(location.hash);
  if (!match) {
    teardownEditor();
    $("hub").hidden = false;
    $("editor-shell").hidden = true;
    document.title = "Pebble — 2D & 3D game engine";
    return;
  }
  const entry = (state.manifest.projects || []).find((item) => item.slug === match[1]);
  if (!entry) {
    location.hash = "#/";
    return;
  }
  await openEditor(entry);
}

async function openEditor(entry) {
  teardownEditor();
  $("hub").hidden = true;
  $("editor-shell").hidden = false;
  $("editor-title").textContent = entry.name;
  document.title = `${entry.name} — Pebble`;
  const canvas = $("canvas");
  const project = new Project(entry, state.base);
  state.project = project;
  try {
    const scene = await project.load();
    canvas.width = project.viewport[0];
    canvas.height = project.viewport[1];
    const editor = new Editor({
      project,
      scene,
      assets: project.assets,
      elements: {
        canvas,
        hierarchy: $("hierarchy-list"),
        inspector: $("inspector-body"),
        console: $("console-log"),
        play: $("btn-play"),
        pause: $("btn-pause"),
        stop: $("btn-stop"),
        reset: $("btn-reset"),
        fps: $("stat-fps"),
        mode: $("stat-mode"),
        sceneName: $("stat-scene"),
        playing: $("stat-playing"),
        hint: $("stage-hint"),
        modeToggles: document.querySelectorAll("[data-action='toggle-mode']"),
      },
    });
    state.editor = editor;
    if (editor.scene && editor.scene.objects.length && !editor.selection) {
      editor.select(editor.scene.objects[0]);
    }
    const ctx = canvas.getContext("2d");
    state.gl = $("gl");
    state.last = performance.now();
    const hint = $("stage-hint");
    if (hint) {
      hint.innerHTML = (entry.controls || []).map((line) => `<span>${line}</span>`).join("");
      hint.classList.remove("hidden");
    }
    const loop = (now) => {
      state.raf = requestAnimationFrame(loop);
      const dt = Math.min(0.05, (now - state.last) / 1000);
      state.last = now;
      editor.frame(dt);
      syncThree(editor);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      editor.render(ctx);
      if (hint) hint.classList.toggle("hidden", editor.runtime.running && editor.input.mouseLocked);
    };
    state.raf = requestAnimationFrame(loop);
  } catch (error) {
    showFatal(`${entry.name}: ${error.message}`);
    $("editor-shell").hidden = true;
    $("hub").hidden = false;
  }
}

// Keep the WebGL layer in step with the editor: it is switched on only for 3D
// scenes once three.js has loaded, and off again for 2D, where the canvas
// painter draws everything on its own.
function syncThree(editor) {
  const runtime = editor.runtime;
  const scene = runtime && runtime.scene;
  const frame = state.gl && state.gl.parentElement;
  const wants = !!scene && scene.renderMode === "3d";
  if (!wants) {
    if (frame) frame.classList.remove("gl-on");
    if (runtime && runtime.three) runtime.detachThree();
    return;
  }
  if (runtime && !runtime.three) {
    if (!state.glView) state.glView = new Three3D(state.gl);
    runtime.attachThree(state.glView);
  }
  if (frame) frame.classList.toggle("gl-on", !!(runtime && runtime.three && runtime.three.ready));
}

function teardownEditor() {
  if (state.raf) cancelAnimationFrame(state.raf);
  state.raf = 0;
  if (state.glView) {
    state.glView.dispose();
    state.glView = null;
  }
  if (state.editor) {
    state.editor.dispose();
    state.editor = null;
  }
  state.project = null;
}

// -- console panel ----------------------------------------------------------

function toggleConsole() {
  const panel = $("console-panel");
  if (panel) panel.classList.toggle("collapsed");
}

// -- selftest ---------------------------------------------------------------

async function preloadTextures(assets, scene) {
  const paths = new Set();
  for (const object of scene.iterObjects()) {
    for (const component of object.components) {
      for (const key of ["sprite", "texture", "tileset"]) {
        if (component[key]) paths.add(component[key]);
      }
    }
  }
  await assets.preload(paths);
}

function pixelStats(ctx, width, height) {
  const data = ctx.getImageData(0, 0, width, height).data;
  const colors = new Set();
  let filled = 0;
  for (let y = 0; y < height; y += 12) {
    for (let x = 0; x < width; x += 12) {
      const index = (y * width + x) * 4;
      const key = `${data[index]},${data[index + 1]},${data[index + 2]}`;
      colors.add(key);
      if (data[index] + data[index + 1] + data[index + 2] > 12) filled += 1;
    }
  }
  return { colors: colors.size, filled };
}

async function runSelftest() {
  const results = [];
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 360;
  document.body.appendChild(canvas);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  $("hub").hidden = true;
  $("editor-shell").hidden = true;
  const output = document.createElement("pre");
  output.id = "selftest";
  output.style.position = "fixed";
  output.style.left = "-9999px";
  document.body.appendChild(output);

  for (const entry of state.manifest.projects) {
    const project = new Project(entry, state.base);
    const record = { slug: entry.slug, ok: false, errors: [], checks: {} };
    try {
      const scene = await project.load();
      await preloadTextures(project.assets, scene);
      const runtime = new Runtime(scene, project.assets, [640, 360], project);
      runtime.start();
      let glView = null;
      if (scene.renderMode === "3d") {
        const glCanvas = document.createElement("canvas");
        glCanvas.width = 640;
        glCanvas.height = 360;
        glView = new Three3D(glCanvas);
        await glView.load();
        if (glView.ready) runtime.attachThree(glView);
        record.three = !!glView.ready;
        if (glView.error) record.threeError = glView.error;
      }
      for (let frame = 0; frame < 60; frame += 1) runtime.tick(1 / 60);
      runtime.render(ctx, [640, 360]);
      let statsCtx = ctx;
      if (glView && glView.ready) {
        const composite = document.createElement("canvas");
        composite.width = 640;
        composite.height = 360;
        statsCtx = composite.getContext("2d", { willReadFrequently: true });
        statsCtx.fillStyle = "#000";
        statsCtx.fillRect(0, 0, 640, 360);
        statsCtx.drawImage(glView.canvas, 0, 0);
        statsCtx.drawImage(canvas, 0, 0);
      }
      const stats = pixelStats(statsCtx, 640, 360);
      record.objects = scene.allObjects().length;
      record.drawCalls = runtime.drawCalls;
      record.colors = stats.colors;
      record.filled = stats.filled;
      record.errors = runtime.errors.slice();

      runtime.trackEvents = true;
      const player = scene.find("Player");
      if (player && entry.slug === "platformer") {
        const startX = player.transform.worldPosition.x;
        runtime.input.feedKeyDown("d");
        for (let frame = 0; frame < 24; frame += 1) runtime.tick(1 / 60);
        runtime.input.feedKeyUp("d");
        record.checks.moved = player.transform.worldPosition.x > startX + 0.4;
      }
      if (player && entry.slug === "platformer") {
        const coins = scene.allObjects().filter((object) => object.tag === "Coin");
        if (coins.length) {
          player.transform.worldPosition = coins[0].transform.worldPosition.copy();
          for (let frame = 0; frame < 6; frame += 1) runtime.tick(1 / 60);
          const label = scene.find("Score Text");
          const text = label ? label.getComponent("UIText") : null;
          record.checks.scored = !!text && /[1-9]/.test(text.text);
          record.scoreText = text ? text.text : null;
          record.scoreVariable = runtime.variables.score;
          record.coinsAlive = scene.allObjects().filter((object) => object.tag === "Coin" && object.alive).length;
        }
      }
      if (player && entry.slug.startsWith("world3d")) {
        const start = player.transform.worldPosition.x;
        const model = player.children.find((child) => child.name === "Model");
        const arm = model && model.children.find((child) => child.name === "Arm Right");
        const armMesh = arm ? arm.getComponent("MeshRenderer") : null;
        let swing = 0;
        runtime.input.feedKeyDown("w");
        for (let frame = 0; frame < 24; frame += 1) {
          runtime.tick(1 / 60);
          if (armMesh) swing = Math.max(swing, Math.abs(armMesh.roll));
        }
        runtime.input.feedKeyUp("w");
        record.checks.walked = player.transform.worldPosition.x > start + 0.4;
        // The arms must leave their rest pose while walking.
        record.checks.swings = swing > 3;
        record.swing = Math.round(swing * 10) / 10;
      }
      record.ok = record.errors.length === 0 && stats.colors > 2 && stats.filled > 20
        && Object.values(record.checks).every(Boolean);
    } catch (error) {
      record.errors.push(String(error && error.stack ? error.stack : error));
    }
    results.push(record);
  }
  output.textContent = JSON.stringify({ projects: results }, null, 2);
  window.__pebbleSelftest = results;
  console.log("Pebble selftest", results);
}

document.addEventListener("DOMContentLoaded", () => {
  state.base = new URL(".", document.baseURI).pathname;
  const consoleToggle = $("console-toggle");
  if (consoleToggle) consoleToggle.addEventListener("click", toggleConsole);
  init();
});
