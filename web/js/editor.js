// The web editor: scene tree, inspector, play controls and console.
//
// The desktop editor's authoring tools (graph editing, tile painting, the
// animation timeline) are not part of the web build. Everything here operates
// on the same scene data and the same Runtime as the desktop Play button.

import { Vec2, Color } from "./math.js";
import { sceneFromJSON, sceneToJSON } from "./scene.js";
import { Runtime } from "./runtime.js";
import { keyNameFromEvent } from "./input.js";

export class Editor {
  constructor({ project, scene, assets, elements, onStatus = null }) {
    this.project = project;
    this.scene = scene;
    this.assets = assets;
    this.elements = elements;
    this.onStatus = onStatus;
    this.selection = null;
    this.playing = false;
    this.paused = false;
    this.runtime = this._makeRuntime(scene, false);
    this._dirtyPreview = false;
    this._pointerReleased = false;
    this._lastTime = 0;

    this._bindToolbar();
    this._bindCanvas();
    this._bindKeyboard();
    this._bindPointerLock();
    this.rebuildHierarchy();
    this.showInspector();
    this.updateStatus();
  }

  // -- runtime --------------------------------------------------------------
  _cloneScene(scene) {
    return sceneFromJSON(JSON.parse(JSON.stringify(sceneToJSON(scene))), {
      warn: (message) => this.log(`[warning] ${message}`),
    });
  }

  _makeRuntime(scene, start) {
    const clone = this._cloneScene(scene);
    const runtime = new Runtime(clone, this.assets, this.project.viewport, this.project);
    runtime.logCallback = (message) => this.log(message);
    if (start) runtime.start();
    runtime.updateCamera(0);
    return runtime;
  }

  // -- play controls --------------------------------------------------------
  play() {
    if (this.runtime.running) return;
    this.runtime = this._makeRuntime(this.scene, true);
    this.playing = true;
    this.paused = false;
    this.input.clear();
    this.setControlsEnabled(false);
    this.audio.resume();
    this.log("Press Esc to release the mouse");
    this.updateStatus();
  }

  pause() {
    if (!this.runtime.running) return;
    this.runtime.paused = !this.runtime.paused;
    this.paused = this.runtime.paused;
    this.updateStatus();
  }

  stop() {
    if (this.runtime.running) this.runtime.stop();
    this.runtime = this._makeRuntime(this.scene, false);
    this.playing = false;
    this.paused = false;
    this._pointerReleased = false;
    this.input.lockMouse(false);
    if (document.pointerLockElement) document.exitPointerLock();
    this.setControlsEnabled(true);
    this.rebuildHierarchy();
    this.showInspector();
    this.updateStatus();
  }

  reset() {
    const fresh = this.project.sceneFromFile();
    if (!fresh) return;
    this.scene = fresh;
    this.selection = null;
    this.stop();
    this.rebuildHierarchy();
    this.showInspector();
    this.log("Scene reloaded from the project file");
  }

  get input() {
    return this.runtime.input;
  }

  get audio() {
    return this.runtime.audio;
  }

  togglePlay() {
    if (this.runtime.running) this.stop();
    else this.play();
  }

  // -- frame ----------------------------------------------------------------
  frame(dt) {
    if (this.runtime.running) {
      this.runtime.tick(dt);
      this._syncFps();
    } else if (this._dirtyPreview) {
      this.runtime = this._makeRuntime(this.scene, false);
      this._dirtyPreview = false;
    } else {
      this.runtime.updateCamera(0);
    }
  }

  render(ctx) {
    this.runtime.render(ctx, this.runtime.viewport);
    this._syncFps();
  }

  _syncFps() {
    if (!this.elements.fps) return;
    const stats = this.playing
      ? `${Math.round(this.runtime.time.fps)} fps · ${this.runtime.eventCount} events`
      : `${this.scene.allObjects().length} objects`;
    this.elements.fps.textContent = stats;
  }

  // -- object editing -------------------------------------------------------
  markEdited() {
    this._dirtyPreview = true;
    this.updateStatus();
  }

  select(object) {
    this.selection = object;
    this.rebuildHierarchy();
    this.showInspector();
  }

  rebuildHierarchy() {
    const container = this.elements.hierarchy;
    if (!container) return;
    container.innerHTML = "";
    const source = this.runtime.running ? this.runtime.scene : this.scene;
    const currentId = this.selection ? this.selection.id : null;

    const addRow = (object, depth) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = `tree-row${object.id === currentId ? " selected" : ""}${object.active ? "" : " inactive"}`;
      row.style.paddingLeft = `${10 + depth * 14}px`;
      row.innerHTML = `<span class="dot" style="background:${object.active ? "#7bd88f" : "#4a5a70"}"></span><span class="tree-name"></span>`;
      row.querySelector(".tree-name").textContent = object.name;
      row.addEventListener("click", () => {
        if (this.runtime.running) return;
        this.select(object);
      });
      container.appendChild(row);
      for (const child of object.children) addRow(child, depth + 1);
    };
    for (const object of source.objects) addRow(object, 0);
    this.updateStatus();
  }

  showInspector() {
    const body = this.elements.inspector;
    if (!body) return;
    body.innerHTML = "";
    const object = this.selection;
    if (!object) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Select an object in the scene tree to edit it.";
      body.appendChild(empty);
      return;
    }
    const disabled = this.runtime.running;

    const header = document.createElement("div");
    header.className = "object-header";
    const name = document.createElement("input");
    name.type = "text";
    name.value = object.name;
    name.disabled = disabled;
    name.addEventListener("input", () => {
      object.name = name.value;
      this.rebuildHierarchy();
      this.markEdited();
    });
    header.appendChild(this._field("Name", name));
    const tag = document.createElement("input");
    tag.type = "text";
    tag.value = object.tag;
    tag.disabled = disabled;
    tag.addEventListener("input", () => {
      object.tag = tag.value;
      this.markEdited();
    });
    header.appendChild(this._field("Tag", tag));
    const active = document.createElement("input");
    active.type = "checkbox";
    active.checked = object.active;
    active.disabled = disabled;
    active.addEventListener("change", () => {
      object.active = active.checked;
      this.rebuildHierarchy();
      this.markEdited();
    });
    header.appendChild(this._field("Active", active));
    body.appendChild(header);

    for (const component of object.components) {
      const section = this._componentSection(component, disabled);
      if (section) body.appendChild(section);
    }
  }

  _componentSection(component, disabled) {
    const props = component.constructor.PROPS || [];
    if (!props.length) return null;
    const section = document.createElement("section");
    section.className = "component";
    const title = document.createElement("header");
    const label = document.createElement("span");
    label.textContent = component.typeName === "Script" ? "Script (Python → JS)" : component.typeName;
    title.appendChild(label);
    if (component.typeName !== "Transform") {
      const enabled = document.createElement("input");
      enabled.type = "checkbox";
      enabled.checked = component.enabled;
      enabled.title = "Enabled";
      enabled.disabled = disabled;
      enabled.addEventListener("change", () => {
        component.enabled = enabled.checked;
        this.markEdited();
      });
      title.appendChild(enabled);
    }
    section.appendChild(title);

    const grid = document.createElement("div");
    grid.className = "props";
    for (const prop of props) {
      const value = component[prop.name];
      if (value === undefined) continue;
      const control = this._controlFor(component, prop, value, disabled);
      if (control) grid.appendChild(this._field(prop.label || prop.name, control, prop));
    }
    section.appendChild(grid);
    return section;
  }

  _controlFor(component, prop, value, disabled) {
    const commit = () => this.markEdited();
    if (prop.kind === "vec2") {
      const wrap = document.createElement("div");
      wrap.className = "vec2";
      for (const axis of ["x", "y"]) {
        const input = document.createElement("input");
        input.type = "number";
        input.step = prop.step || 0.1;
        if (prop.min !== undefined) input.min = prop.min;
        input.value = Number(value[axis]).toFixed(3).replace(/\.?0+$/, "");
        input.disabled = disabled;
        input.addEventListener("input", () => {
          value[axis] = Number(input.value) || 0;
          commit();
        });
        wrap.appendChild(input);
      }
      return wrap;
    }
    if (prop.kind === "color") {
      const color = value instanceof Color ? value : Color.fromHex(String(value || "#ffffff"));
      const wrap = document.createElement("div");
      wrap.className = "vec2";
      const input = document.createElement("input");
      input.type = "color";
      input.value = this._hex(color);
      input.disabled = disabled;
      input.addEventListener("input", () => {
        const next = Color.fromHex(input.value);
        color.r = next.r;
        color.g = next.g;
        color.b = next.b;
        component[prop.name] = color;
        commit();
      });
      wrap.appendChild(input);
      const alpha = document.createElement("input");
      alpha.type = "number";
      alpha.min = 0;
      alpha.max = 1;
      alpha.step = 0.05;
      alpha.value = Number(color.a).toFixed(2);
      alpha.title = "Alpha";
      alpha.disabled = disabled;
      alpha.addEventListener("input", () => {
        color.a = Math.max(0, Math.min(1, Number(alpha.value) || 0));
        commit();
      });
      wrap.appendChild(alpha);
      return wrap;
    }
    if (prop.kind === "bool") {
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = !!value;
      input.disabled = disabled;
      input.addEventListener("change", () => {
        component[prop.name] = input.checked;
        commit();
      });
      return input;
    }
    if (prop.kind === "enum") {
      const select = document.createElement("select");
      select.disabled = disabled;
      for (const option of prop.options || []) {
        const item = document.createElement("option");
        item.value = option;
        item.textContent = option;
        select.appendChild(item);
      }
      select.value = value;
      select.addEventListener("change", () => {
        component[prop.name] = select.value;
        commit();
      });
      return select;
    }
    if (prop.kind === "object") {
      const select = document.createElement("select");
      select.disabled = disabled;
      const none = document.createElement("option");
      none.value = "";
      none.textContent = "None";
      select.appendChild(none);
      for (const object of this.scene.allObjects()) {
        const item = document.createElement("option");
        item.value = object.id;
        item.textContent = object.name;
        select.appendChild(item);
      }
      select.value = value ? value.id : "";
      select.addEventListener("change", () => {
        component[prop.name] = select.value ? this.scene.findById(select.value) : null;
        commit();
      });
      return select;
    }
    if (prop.kind === "text") {
      const area = document.createElement("textarea");
      area.rows = 2;
      area.value = String(value);
      area.disabled = disabled;
      area.addEventListener("input", () => {
        component[prop.name] = area.value;
        commit();
      });
      return area;
    }
    const input = document.createElement("input");
    input.type = prop.kind === "float" || prop.kind === "int" ? "number" : "text";
    if (prop.kind === "float") input.step = prop.step || 0.1;
    if (prop.kind === "int") input.step = 1;
    if (prop.min !== undefined) input.min = prop.min;
    if (prop.max !== undefined) input.max = prop.max;
    input.value = value;
    input.disabled = disabled;
    input.addEventListener("input", () => {
      let next = input.value;
      if (prop.kind === "float" || prop.kind === "int") {
        next = Number(input.value) || 0;
        if (prop.kind === "int") next = Math.round(next);
      }
      component[prop.name] = next;
      commit();
    });
    return input;
  }

  _hex(color) {
    const part = (value) => Math.max(0, Math.min(255, Math.round(value * 255))).toString(16).padStart(2, "0");
    return `#${part(color.r)}${part(color.g)}${part(color.b)}`;
  }

  _field(labelText, control, prop = {}) {
    const row = document.createElement("label");
    row.className = "field";
    const span = document.createElement("span");
    span.textContent = labelText + (prop.suffix || "");
    row.appendChild(span);
    row.appendChild(control);
    return row;
  }

  // -- console --------------------------------------------------------------
  log(message) {
    const text = String(message);
    if (this.elements.console) {
      const line = document.createElement("div");
      line.className = text.startsWith("[error]") ? "log-error" : text.startsWith("[warning]") ? "log-warn" : "";
      line.textContent = text;
      this.elements.console.appendChild(line);
      while (this.elements.console.children.length > 200) this.elements.console.removeChild(this.elements.console.firstChild);
      this.elements.console.scrollTop = this.elements.console.scrollHeight;
    }
    if (text.startsWith("[error]")) console.error(text);
  }

  setControlsEnabled(enabled) {
    if (this.elements.play) {
      this.elements.play.disabled = !enabled;
      this.elements.play.textContent = enabled ? "Play" : "Playing";
    }
    if (this.elements.reset) this.elements.reset.disabled = !enabled;
    if (this.elements.pause) this.elements.pause.disabled = enabled;
  }

  updateStatus() {
    if (this.elements.mode) this.elements.mode.textContent = this.scene.is3d ? "3D" : "2D";
    if (this.elements.sceneName) this.elements.sceneName.textContent = this.scene.name;
    if (this.elements.playing) this.elements.playing.textContent = this.runtime.running ? (this.paused ? "Paused" : "Playing") : "Stopped";
    for (const toggle of this.elements.modeToggles || []) {
      toggle.textContent = this.scene.is3d ? "View as 2D" : "View as 3D";
    }
  }

  toggleMode() {
    if (this.runtime.running) return;
    this.scene.renderMode = this.scene.is3d ? "2d" : "3d";
    this._dirtyPreview = true;
    this.updateStatus();
    this.log(`Scene set to ${this.scene.is3d ? "3D" : "2D"} mode`);
  }

  // -- input wiring ---------------------------------------------------------
  _bindToolbar() {
    const e = this.elements;
    if (e.play) e.play.addEventListener("click", () => this.play());
    if (e.pause) e.pause.addEventListener("click", () => this.pause());
    if (e.stop) e.stop.addEventListener("click", () => this.stop());
    if (e.reset) e.reset.addEventListener("click", () => this.reset());
    for (const toggle of e.modeToggles || []) toggle.addEventListener("click", () => this.toggleMode());
  }

  _bindKeyboard() {
    this._onKeyDown = (event) => {
      if (!this.runtime.running) return;
      if (event.target && ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)) return;
      const key = keyNameFromEvent(event);
      if (["space", "left", "right", "up", "down", "tab"].includes(key)) event.preventDefault();
      if (key === "esc") {
        this.input.unlockMouse();
        this._pointerReleased = true;
        return;
      }
      this.input.feedKeyDown(key, event.repeat);
    };
    this._onKeyUp = (event) => {
      if (!this.runtime.running) return;
      this.input.feedKeyUp(keyNameFromEvent(event));
    };
    window.addEventListener("keydown", this._onKeyDown);
    window.addEventListener("keyup", this._onKeyUp);
  }

  _bindPointerLock() {
    const canvas = this.elements.canvas;
    this._onLockChange = () => {
      const locked = document.pointerLockElement === canvas;
      this.input.setMouseLocked(locked);
      if (!locked) this._pointerReleased = true;
      if (this.elements.hint) this.elements.hint.classList.toggle("hidden", locked);
    };
    document.addEventListener("pointerlockchange", this._onLockChange);
    this.input.addMouseLockListener(() => {
      if (!this.elements.canvas) return;
      if (this.input.mouseLockWanted && !document.pointerLockElement && !this._pointerReleased) {
        this.elements.canvas.requestPointerLock();
      }
      if (!this.input.mouseLockWanted && document.pointerLockElement) document.exitPointerLock();
    });
  }

  _bindCanvas() {
    const canvas = this.elements.canvas;
    if (!canvas) return;
    const toViewport = (event) => {
      const rect = canvas.getBoundingClientRect();
      return new Vec2(
        ((event.clientX - rect.left) / Math.max(1, rect.width)) * this.runtime.viewport[0],
        ((event.clientY - rect.top) / Math.max(1, rect.height)) * this.runtime.viewport[1],
      );
    };
    canvas.addEventListener("mousemove", (event) => {
      if (!this.runtime.running) return;
      if (document.pointerLockElement === canvas) {
        const scaleX = this.runtime.viewport[0] / Math.max(1, canvas.getBoundingClientRect().width);
        const scaleY = this.runtime.viewport[1] / Math.max(1, canvas.getBoundingClientRect().height);
        this.input.feedMouseDelta(event.movementX * scaleX, event.movementY * scaleY);
      } else {
        this.input.feedMouseMove(toViewport(event).x, toViewport(event).y);
      }
    });
    canvas.addEventListener("mousedown", (event) => {
      if (!this.runtime.running) return;
      this.input.feedMouseDown(event.button);
      if (this.input.mouseLockWanted && !document.pointerLockElement) {
        this._pointerReleased = false;
        canvas.requestPointerLock();
      }
    });
    window.addEventListener("mouseup", (event) => {
      if (!this.runtime.running) return;
      this.input.feedMouseUp(event.button);
    });
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    canvas.addEventListener("wheel", (event) => {
      if (!this.runtime.running) return;
      event.preventDefault();
      this.input.feedWheel(-event.deltaY / 100);
    }, { passive: false });
    canvas.addEventListener("touchstart", (event) => {
      this.audio.resume();
      void event;
    }, { passive: true });
  }

  dispose() {
    this.stop();
    window.removeEventListener("keydown", this._onKeyDown);
    window.removeEventListener("keyup", this._onKeyUp);
    document.removeEventListener("pointerlockchange", this._onLockChange);
    this.assets.onLoad = null;
  }
}
