// Game runtime: fixed-step loop, systems and rendering.
// The browser port of pebble/runtime.py, sharing the same update order.

import { Vec2, clamp } from "./math.js";
import { Input } from "./input.js";
import { AudioSystem } from "./audio.js";
import { PhysicsWorld } from "./physics.js";
import { CameraView, Renderer2D } from "./render2d.js";
import { Camera3D, Renderer3D } from "./render3d.js";
import { UISystem } from "./ui.js";
import { sceneFromJSON } from "./scene.js";

export class Runtime {
  constructor(scene, assets, viewport = [1280, 720], project = null) {
    this.scene = scene;
    this.assets = assets;
    this.project = project;
    this.viewport = [Math.floor(viewport[0]), Math.floor(viewport[1])];
    this.input = new Input();
    this.input.viewportSize = new Vec2(...this.viewport);
    this.time = { deltaTime: 0, unscaledDeltaTime: 0, time: 0, frameCount: 0, timeScale: 1, fps: 0 };
    this.audio = new AudioSystem(assets);
    this.physics = new PhysicsWorld(scene);
    this.ui = new UISystem(this);
    this.renderer = new Renderer2D(assets);
    this.renderer3d = new Renderer3D(assets);
    this.cameraView = new CameraView(new Vec2(), 0, this.viewport[1] / 100, 1, scene.background);
    this.camera3d = new Camera3D({ viewport: this.viewport, background: scene.background });
    this.running = false;
    this.paused = false;
    this.errors = [];
    this.logs = [];
    this.logCallback = null;
    this.variables = {};
    this._scheduled = [];
    this._pendingScene = null;
    this._accumulator = 0;
    this.maxFixedSteps = 5;
    this.eventCount = 0;
    this.eventLog = [];
    this.trackEvents = false;
    this.quitRequested = false;
    this.lastFrameMs = 0;
    this.drawCalls = 0;
    this._prefabs = new Map();
    this._started = false;
  }

  // -- lifecycle ------------------------------------------------------------
  start() {
    this.running = true;
    this.paused = false;
    this.time = { deltaTime: 0, unscaledDeltaTime: 0, time: 0, frameCount: 0, timeScale: 1, fps: 0 };
    this.physics = new PhysicsWorld(this.scene);
    this.physics.syncFromScene();
    this.ui = new UISystem(this);
    this._prepareScene(this.scene);
    this.updateCamera(0);
    this.log(`Play started: ${this.scene.name}`);
  }

  _setRuntime(object) {
    for (const component of object.components) component.runtime = this;
  }

  _prepareScene(scene) {
    for (const object of scene.iterObjects()) this._setRuntime(object);
    for (const object of scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components) {
        if (component.enabled && !component._started) {
          component._started = true;
          try { component.onStart(); } catch (error) { this.error(`Start error in ${object.name}/${component.typeName}: ${error.message}`); }
        }
      }
    }
  }

  stop() {
    if (!this.running) return;
    this.running = false;
    for (const object of this.scene.iterObjects()) {
      for (const component of object.components) {
        try { component.onDestroy(); } catch (error) { /* user code */ }
      }
    }
    this.audio.stopAll();
    this._scheduled = [];
    this.log("Play stopped");
  }

  log(message) {
    const text = String(message);
    this.logs.push(text);
    if (this.logs.length > 400) this.logs.shift();
    if (this.logCallback) this.logCallback(text);
  }

  error(message) {
    const text = String(message);
    this.errors.push(text);
    this.log(`[error] ${text}`);
  }

  warn(message) {
    this.log(`[warning] ${String(message)}`);
  }

  // -- frame ----------------------------------------------------------------
  tick(dt = 1 / 60) {
    if (!this.running || this.paused) return;
    const raw = clamp(Number(dt) || 0, 0, 0.1);
    if (raw <= 0) return;
    const started = performance.now();
    this.time.unscaledDeltaTime = raw;
    this.time.deltaTime = raw * this.time.timeScale;
    this.time.time += this.time.deltaTime;
    this.time.frameCount += 1;
    this.time.fps = this.time.fps ? this.time.fps * 0.9 + (1 / raw) * 0.1 : 1 / raw;

    const frameDt = this.time.deltaTime;
    this._accumulator += frameDt;
    let steps = 0;
    while (this._accumulator >= 1 / 60 && steps < this.maxFixedSteps) {
      this._fixedStep(1 / 60);
      this._accumulator -= 1 / 60;
      steps += 1;
      if (steps >= this.maxFixedSteps) this._accumulator = 0;
    }
    this._updateComponents(frameDt);
    this._processScheduled();
    this.scene.flushDestroyed();
    this.updateCamera(frameDt);
    this.ui.update(frameDt);
    this._processScheduled();
    this.scene.flushDestroyed();
    this.input.endFrame();
    this.lastFrameMs = performance.now() - started;
    if (this._pendingScene !== null) {
      const path = this._pendingScene;
      this._pendingScene = null;
      this._switchScene(path);
    }
  }

  _fixedStep(dt) {
    for (const object of this.scene.allObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components.slice()) {
        if (!component.enabled) continue;
        try { component.fixedUpdate(dt); } catch (error) { this.error(`FixedUpdate error in ${object.name}/${component.typeName}: ${error.message}`); }
      }
    }
    const events = this.physics.step(dt);
    if (events.length) this._dispatchCollisionEvents(events);
  }

  _updateComponents(dt) {
    for (const object of this.scene.allObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components.slice()) {
        if (!component.enabled) continue;
        try { component.update(dt); } catch (error) { this.error(`Update error in ${object.name}/${component.typeName}: ${error.message}`); }
      }
    }
    for (const object of this.scene.allObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components.slice()) {
        if (!component.enabled) continue;
        try { component.lateUpdate(dt); } catch (error) { /* late update errors are not fatal */ }
      }
    }
  }

  _dispatchCollisionEvents(events) {
    for (const [kind, objA, objB, normal, point] of events) {
      if (!objA || !objB) continue;
      this.eventCount += 1;
      if (this.trackEvents) {
        this.eventLog.push(`${kind}:${objA.name}:${objB.name}`);
        if (this.eventLog.length > 200) this.eventLog.shift();
      }
      if (kind === "collision_enter") {
        this._notify(objA, "onCollisionEnter", objB, normal, point);
        this._notify(objB, "onCollisionEnter", objA, normal.negated(), point);
      } else if (kind === "collision_exit") {
        this._notify(objA, "onCollisionExit", objB);
        this._notify(objB, "onCollisionExit", objA);
      } else if (kind === "trigger_enter") {
        this._notify(objA, "onTriggerEnter", objB);
        this._notify(objB, "onTriggerEnter", objA);
      } else if (kind === "trigger_exit") {
        this._notify(objA, "onTriggerExit", objB);
        this._notify(objB, "onTriggerExit", objA);
      }
    }
  }

  _notify(object, method, ...args) {
    if (!object || !object.alive) return;
    for (const component of object.components.slice()) {
      if (!component.enabled) continue;
      const handler = component[method];
      if (typeof handler !== "function") continue;
      try { handler.apply(component, args); } catch (error) { this.error(`${method} error in ${object.name}/${component.typeName}: ${error.message}`); }
    }
  }

  // -- scheduling -----------------------------------------------------------
  schedule(delay, callback) {
    this._scheduled.push([this.time.time + Math.max(0, Number(delay) || 0), callback]);
  }

  _processScheduled() {
    if (!this._scheduled.length) return;
    const due = this._scheduled.filter((item) => item[0] <= this.time.time);
    if (!due.length) return;
    this._scheduled = this._scheduled.filter((item) => item[0] > this.time.time);
    for (const [, callback] of due) {
      try { callback(); } catch (error) { this.error(`Scheduled callback error: ${error.message}`); }
    }
  }

  // -- camera ---------------------------------------------------------------
  updateCamera(dt) {
    const camera = this.scene.camera();
    if (camera) {
      const target = camera.target;
      if (target && target.alive && target.scene === this.scene) {
        const current = camera.transform.worldPosition;
        const desired = target.transform.worldPosition.add(camera.target_offset);
        if (!camera.follow_x) desired.x = current.x;
        if (!camera.follow_y) desired.y = current.y;
        const followDepth = camera.follow_z && this.scene.renderMode === "3d";
        const depth = target.transform.worldZ;
        if (camera.follow_smoothing <= 0) {
          camera.transform.worldPosition = desired;
          if (followDepth) camera.transform.position_z = depth;
        } else {
          const factor = 1 - Math.exp(-camera.follow_smoothing * Math.max(dt, 0));
          camera.transform.worldPosition = current.lerp(desired, factor);
          if (followDepth) camera.transform.position_z += (depth - camera.transform.position_z) * factor;
        }
      }
      this.cameraView = new CameraView(
        camera.cameraPosition(), 0, camera.effectiveHeight(), 1, camera.background,
      );
    } else {
      this.cameraView = new CameraView(
        new Vec2(), 0, this.viewport[1] / 100, 1, this.scene.background,
      );
    }
    this.camera3d = camera
      ? camera.camera3d(this.viewport)
      : new Camera3D({ viewport: this.viewport, background: this.scene.background });
    this.input.viewportSize = new Vec2(...this.viewport);
    if (this.scene.renderMode === "3d") {
      const hit = this.camera3d.screenToPlane(this.input.mousePosition, 0);
      this.input.mouseWorldPosition = hit ? new Vec2(hit.x, hit.y) : new Vec2();
    } else {
      this.input.mouseWorldPosition = this.cameraView.screenToWorld(this.input.mousePosition, this.viewport);
    }
  }

  resolveCamera() {
    return this.scene.camera();
  }

  sceneLight() {
    for (const object of this.scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components) {
        if (component.typeName === "DirectionalLight" && component.enabled) return component.toLight();
      }
    }
    return null;
  }

  // -- rendering ------------------------------------------------------------
  collectDrawItems() {
    const items = [];
    let sequence = 0;
    for (const object of this.scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components) {
        if (!component.enabled) continue;
        const kind = component.typeName;
        if (!["SpriteRenderer", "Tilemap", "ShapeRenderer", "MeshRenderer", "TextRenderer", "ParticleEmitter"].includes(kind)) continue;
        if (kind === "ParticleEmitter" && !component.particles.length) continue;
        if (component.visible === false) continue;
        items.push({
          key: [component.sorting_layer || 0, component.order || 0, component.transform.worldPosition.y, sequence],
          kind,
          comp: component,
        });
        sequence += 1;
      }
    }
    if (this.scene.renderMode === "3d") {
      const light = this.sceneLight();
      this.renderer3d.light = light || this.renderer3d.light;
      for (const item of items) {
        const position = item.comp.transform.worldPosition;
        const depth = this.camera3d.depthOf({ x: position.x, y: position.y, z: item.comp.transform.worldZ });
        item.key = [item.comp.sorting_layer || 0, depth === null ? 0 : -depth, item.comp.order || 0];
        item.hidden = depth === null;
      }
      items.sort((a, b) => a.key[0] - b.key[0] || a.key[1] - b.key[1] || a.key[2] - b.key[2]);
    } else {
      items.sort((a, b) => a.key[0] - b.key[0] || a.key[1] - b.key[1] || a.key[2] - b.key[2] || a.key[3] - b.key[3]);
    }
    return items;
  }

  render(ctx, viewport = this.viewport) {
    const target = [Math.max(1, Math.floor(viewport[0])), Math.max(1, Math.floor(viewport[1]))];
    if (this.scene.renderMode === "3d") {
      if (this.camera3d.viewport[0] !== target[0] || this.camera3d.viewport[1] !== target[1]) {
        this.camera3d = this.camera3d.withViewport(target, this.scene.background);
      }
      const items = this.collectDrawItems();
      if (this.three && this.three.ready) {
        // three.js draws the solids with a real depth buffer; the canvas keeps
        // the billboards, text, particles and UI on top of that image.
        this.three.sync(this);
        this.three.render();
        this.renderer3d.begin(ctx, target, this.camera3d, false);
        for (const item of items) {
          if (item.hidden || item.kind === "MeshRenderer") continue;
          this._draw3d(item);
        }
        this.renderer3d.end();
        this.drawCalls = this.renderer3d.drawCalls + this.three.drawCalls;
        this.ui.render(ctx, target);
        return;
      }
      this.renderer3d.begin(ctx, target, this.camera3d, true);
      for (const item of items) {
        if (item.hidden) continue;
        this._draw3d(item);
      }
      this.renderer3d.end();
      this.drawCalls = this.renderer3d.drawCalls;
    } else {
      this.renderer.begin(ctx, target, this.cameraView, true);
      for (const item of this.collectDrawItems()) this._draw2d(item);
      this.renderer.end();
      this.drawCalls = this.renderer.drawCalls;
    }
    this.ui.render(ctx, target);
  }

  // Attach a three.js viewport (see js/three3d.js).  Until it has finished
  // loading, and whenever WebGL is unavailable, the canvas painter is used.
  attachThree(view) {
    if (!view) return;
    this.three = view;
    this.three.load();
  }

  detachThree() {
    if (this.three) {
      this.three.dispose();
      this.three = null;
    }
  }

  _draw2d(item) {
    const { kind, comp } = item;
    if (kind === "SpriteRenderer") this.renderer.drawSprite(comp, this.assets);
    else if (kind === "Tilemap") this.renderer.drawTilemap(comp, this.assets);
    else if (kind === "ShapeRenderer") this.renderer.drawShape(comp);
    else if (kind === "ParticleEmitter") this.renderer.drawParticles(comp, this.assets);
    else if (kind === "TextRenderer") this.renderer.drawText(comp);
    else if (kind === "MeshRenderer") {
      const ctx = this.renderer.ctx;
      if (!ctx || !comp.visible) return;
      const size = comp.worldSize();
      ctx.save();
      this.renderer.applyMatrix(comp.transform.worldMatrix());
      ctx.globalAlpha = comp.color.a;
      ctx.fillStyle = comp.color.css();
      ctx.fillRect(-size.x / 2, -size.y / 2, size.x, size.y);
      ctx.restore();
    }
  }

  _draw3d(item) {
    const { kind, comp } = item;
    if (kind === "SpriteRenderer") this.renderer3d.drawSpriteComponent(comp, this.assets);
    else if (kind === "Tilemap") this.renderer3d.drawTilemap(comp, this.assets);
    else if (kind === "ShapeRenderer") this.renderer3d.drawShapeComponent(comp);
    else if (kind === "ParticleEmitter") this.renderer3d.drawParticles(comp, this.assets);
    else if (kind === "TextRenderer") this.renderer3d.drawTextComponent(comp);
    else if (kind === "MeshRenderer") this.renderer3d.drawMeshComponent(comp);
  }

  // -- queries --------------------------------------------------------------
  find(name) {
    return this.scene.find(name);
  }

  findWithTag(tag) {
    return this.scene.findWithTag(tag);
  }

  destroy(object) {
    if (object) object.destroy();
  }

  spawnFromDict(data, position, parent = null) {
    const objectData = data && data.object ? data.object : data;
    if (!objectData || typeof objectData !== "object") return null;
    const wrapper = {
      objects: [objectData],
      background: { $color: [0, 0, 0, 0] },
      gravity: { $vec2: [0, 0] },
    };
    const scene = sceneFromJSON(wrapper);
    const object = scene.objects[0];
    if (!object) return null;
    object.scene = this.scene;
    this.scene.addObject(object, parent);
    object.transform.worldPosition = position;
    this._prepareSceneObject(object);
    return object;
  }

  _prepareSceneObject(object) {
    for (const target of object.iterSelfAndChildren()) this._setRuntime(target);
    for (const target of object.iterSelfAndChildren()) {
      if (!target.activeInHierarchy) continue;
      for (const component of target.components) {
        if (component.enabled && !component._started) {
          component._started = true;
          try { component.onStart(); } catch (error) { this.error(`Start error in ${target.name}/${component.typeName}: ${error.message}`); }
        }
      }
    }
  }

  async spawnPrefab(path, position, parent = null) {
    try {
      let data = this._prefabs.get(path);
      if (!data) {
        const response = await fetch(this.assets.url(path));
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        data = await response.json();
        this._prefabs.set(path, data);
      }
      return this.spawnFromDict(data, position, parent);
    } catch (error) {
      this.error(`Could not load prefab ${path}: ${error.message}`);
      return null;
    }
  }

  requestScene(path) {
    this._pendingScene = path;
  }

  async _switchScene(path) {
    try {
      if (!this.project || !this.project.loadScene) throw new Error("No project loader");
      const scene = await this.project.loadScene(path);
      this.scene = scene;
      this.physics = new PhysicsWorld(scene);
      this.physics.syncFromScene();
      for (const object of scene.iterObjects()) {
        for (const component of object.components) component._started = false;
      }
      this._prepareScene(scene);
      this.updateCamera(0);
      this.log(`Loaded scene: ${scene.name}`);
    } catch (error) {
      this.error(`Could not load scene ${path}: ${error.message}`);
    }
  }

  quit() {
    this.quitRequested = true;
    this.running = false;
  }
}
