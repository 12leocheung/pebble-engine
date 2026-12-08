// Pebble scene graph: the browser port of pebble/scene.py.
//
// Same file format as the desktop editor ($vec2 / $color / $ref tags), same
// component lifecycle, same parent/child transform rules.

import { Vec2, Color, matApply, matFromTrs, matInverse, matMult } from "./math.js";

const COMPONENT_TYPES = new Map();

export function registerComponent(type, cls) {
  COMPONENT_TYPES.set(type, cls);
}

export function componentClass(type) {
  return COMPONENT_TYPES.get(type) || null;
}

export function componentTypes() {
  return Array.from(COMPONENT_TYPES.keys());
}

let idCounter = 0;

export function newId() {
  idCounter += 1;
  return `web${Date.now().toString(36)}${idCounter.toString(36)}`.slice(-12);
}

// -- serialization ----------------------------------------------------------

export function encodeValue(value) {
  if (value instanceof Vec2) return { $vec2: [value.x, value.y] };
  if (value instanceof Color) return { $color: [value.r, value.g, value.b, value.a] };
  if (value instanceof GameObject) return { $ref: value.id };
  if (Array.isArray(value)) return value.map(encodeValue);
  if (value && typeof value === "object") {
    const out = {};
    for (const [key, item] of Object.entries(value)) out[key] = encodeValue(item);
    return out;
  }
  return value;
}

export function decodeValue(value, scene = null) {
  if (Array.isArray(value)) return value.map((item) => decodeValue(item, scene));
  if (value && typeof value === "object") {
    if ("$vec2" in value) return new Vec2(value.$vec2[0], value.$vec2[1]);
    if ("$color" in value) return new Color(...value.$color);
    if ("$ref" in value) return scene ? scene.findById(value.$ref) : null;
    const out = {};
    for (const [key, item] of Object.entries(value)) out[key] = decodeValue(item, scene);
    return out;
  }
  return value;
}

/** Decode a value that may reference objects that do not exist yet. */
function decodeDeferred(value, refs) {
  if (Array.isArray(value)) return value.map((item) => decodeDeferred(item, refs));
  if (value && typeof value === "object") {
    if ("$vec2" in value) return new Vec2(value.$vec2[0], value.$vec2[1]);
    if ("$color" in value) return new Color(...value.$color);
    if ("$ref" in value) {
      const placeholder = { id: value.$ref };
      refs.push(placeholder);
      return placeholder;
    }
    const out = {};
    for (const [key, item] of Object.entries(value)) out[key] = decodeDeferred(item, refs);
    return out;
  }
  return value;
}

// -- components -------------------------------------------------------------

export class Component {
  static typeName = "Component";
  static PROPS = [];

  constructor() {
    this.typeName = this.constructor.typeName;
    this.enabled = true;
    this.id = newId();
    this.gameObject = null;
    this.runtime = null;
    this._started = false;
  }

  get transform() {
    return this.gameObject ? this.gameObject.transform : null;
  }

  get scene() {
    return this.gameObject ? this.gameObject.scene : null;
  }

  onAttach() {}
  onStart() {}
  update() {}
  fixedUpdate() {}
  lateUpdate() {}
  onDestroy() {}
  onCollisionEnter() {}
  onCollisionExit() {}
  onTriggerEnter() {}
  onTriggerExit() {}

  serializedExtras() {
    return {};
  }
}

export class Transform extends Component {
  static typeName = "Transform";
  static PROPS = [
    { name: "position", kind: "vec2", label: "Position", step: 0.1 },
    { name: "position_z", kind: "float", label: "Z (depth)", step: 0.1 },
    { name: "rotation", kind: "float", label: "Rotation", step: 1, suffix: "°" },
    { name: "scale", kind: "vec2", label: "Scale", step: 0.05 },
  ];

  constructor() {
    super();
    this.position = new Vec2();
    this.position_z = 0;
    this.rotation = 0;
    this.scale = new Vec2(1, 1);
  }

  localMatrix() {
    return matFromTrs(this.position, this.rotation, this.scale);
  }

  worldMatrix() {
    let matrix = this.localMatrix();
    let parent = this.gameObject ? this.gameObject.parent : null;
    while (parent) {
      matrix = matMult(parent.transform.localMatrix(), matrix);
      parent = parent.parent;
    }
    return matrix;
  }

  parentMatrix() {
    const parent = this.gameObject ? this.gameObject.parent : null;
    return parent ? parent.transform.worldMatrix() : [1, 0, 0, 1, 0, 0];
  }

  get worldPosition() {
    return matApply(this.worldMatrix(), new Vec2(0, 0));
  }

  set worldPosition(value) {
    this.position = matApply(matInverse(this.parentMatrix()), value);
  }

  get worldRotation() {
    const parent = this.gameObject ? this.gameObject.parent : null;
    return this.rotation + (parent ? parent.transform.worldRotation : 0);
  }

  set worldRotation(value) {
    const parent = this.gameObject ? this.gameObject.parent : null;
    this.rotation = value - (parent ? parent.transform.worldRotation : 0);
  }

  get worldScale() {
    const parent = this.gameObject ? this.gameObject.parent : null;
    return parent
      ? new Vec2(this.scale.x * parent.transform.worldScale.x, this.scale.y * parent.transform.worldScale.y)
      : this.scale.copy();
  }

  get worldZ() {
    let total = Number(this.position_z) || 0;
    let parent = this.gameObject ? this.gameObject.parent : null;
    while (parent) {
      total += Number(parent.transform.position_z) || 0;
      parent = parent.parent;
    }
    return total;
  }

  localToWorld(point) {
    return matApply(this.worldMatrix(), point);
  }

  worldToLocal(point) {
    return matApply(matInverse(this.worldMatrix()), point);
  }

  lookAt(target) {
    const direction = target.sub(this.worldPosition);
    this.rotation = direction.angleDeg() - (this.worldRotation - this.rotation);
  }
}

// -- game objects -----------------------------------------------------------

export class GameObject {
  constructor(name = "GameObject", scene = null) {
    this.id = newId();
    this.name = name;
    this.active = true;
    this.tag = "Untagged";
    this.layer = 0;
    this.components = [];
    this.children = [];
    this.parent = null;
    this.scene = scene;
    this.destroyed = false;
    this.transform = new Transform();
    this._attach(this.transform);
  }

  _attach(component) {
    component.gameObject = this;
    this.components.push(component);
    return component;
  }

  get activeInHierarchy() {
    let object = this;
    while (object) {
      if (!object.active) return false;
      object = object.parent;
    }
    return true;
  }

  get alive() {
    return !this.destroyed;
  }

  addComponent(component) {
    return this._attach(component);
  }

  getComponent(typeOrClass) {
    const isClass = typeof typeOrClass === "function";
    const type = isClass ? typeOrClass.typeName : typeOrClass;
    for (const component of this.components) {
      if (component.typeName === type || (isClass && component instanceof typeOrClass)) return component;
    }
    return null;
  }

  getComponents(typeOrClass) {
    const isClass = typeof typeOrClass === "function";
    const type = isClass ? typeOrClass.typeName : typeOrClass;
    return this.components.filter((component) => component.typeName === type
      || (isClass && component instanceof typeOrClass));
  }

  addChild(child) {
    if (child.parent) child.parent.children = child.parent.children.filter((item) => item !== child);
    child.parent = this;
    this.children.push(child);
    child.scene = this.scene;
    return child;
  }

  *iterSelfAndChildren() {
    yield this;
    for (const child of this.children) yield* child.iterSelfAndChildren();
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.parent) this.parent.children = this.parent.children.filter((item) => item !== this);
    if (this.scene) this.scene._destroyed.push(this);
  }

  find(name) {
    for (const object of this.iterSelfAndChildren()) {
      if (object.name === name) return object;
    }
    return null;
  }
}

// -- scenes -----------------------------------------------------------------

export class Scene {
  constructor(name = "Scene") {
    this.name = name;
    this.background = Color.fromHex("#151a22");
    this.gravity = new Vec2(0, 980);
    this.renderMode = "2d";
    this.objects = [];
    this.metadata = {};
    this._destroyed = [];
  }

  get is3d() {
    return this.renderMode === "3d";
  }

  addObject(object, parent = null) {
    object.scene = this;
    if (parent) {
      parent.addChild(object);
    } else {
      this.objects.push(object);
    }
    return object;
  }

  createObject(name, parent = null) {
    return this.addObject(new GameObject(name, this), parent);
  }

  *iterObjects() {
    for (const object of this.objects) yield* object.iterSelfAndChildren();
  }

  allObjects() {
    return Array.from(this.iterObjects());
  }

  find(name) {
    for (const object of this.iterObjects()) {
      if (object.name === name) return object;
    }
    return null;
  }

  findWithTag(tag) {
    for (const object of this.iterObjects()) {
      if (object.tag === tag) return object;
    }
    return null;
  }

  findById(id) {
    for (const object of this.iterObjects()) {
      if (object.id === id) return object;
    }
    return null;
  }

  camera() {
    for (const object of this.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      const camera = object.getComponent("Camera");
      if (camera && camera.enabled && camera.primary) return camera;
    }
    return null;
  }

  flushDestroyed() {
    if (!this._destroyed.length) return;
    const removed = this._destroyed;
    this._destroyed = [];
    for (const object of removed) {
      for (const child of object.iterSelfAndChildren()) {
        for (const component of child.components) {
          try { component.onDestroy(); } catch (error) { /* user code */ }
        }
        child.components = [];
        child.children = [];
      }
    }
  }
}

// -- loading ----------------------------------------------------------------

export function sceneFromJSON(data, options = {}) {
  const scene = new Scene(data.name || "Scene");
  scene.background = decodeDeferred(data.background, []);
  scene.gravity = decodeDeferred(data.gravity, []);
  scene.renderMode = data.render_mode === "3d" ? "3d" : "2d";
  scene.metadata = data.metadata || {};

  const refs = [];
  const byId = new Map();

  const build = (objectData, parent) => {
    const object = new GameObject(objectData.name || "GameObject", scene);
    object.id = objectData.id || object.id;
    object.active = objectData.active !== false;
    object.tag = objectData.tag || "Untagged";
    object.layer = objectData.layer || 0;
    if (parent) {
      object.parent = parent;
      parent.children.push(object);
    }
    byId.set(object.id, object);
    for (const componentData of objectData.components || []) {
      const cls = componentClass(componentData.type);
      // Every GameObject already owns its Transform; the file's Transform
      // describes that same component, not a second one.
      const component = componentData.type === "Transform"
        ? object.transform
        : (cls ? new cls() : null);
      if (!component) {
        if (options.warn) options.warn(`Unknown component type: ${componentData.type}`);
        continue;
      }
      component.id = componentData.id || component.id;
      component.enabled = componentData.enabled !== false;
      const defaults = component.constructor.PROPS || [];
      for (const [key, raw] of Object.entries(componentData)) {
        if (key === "type" || key === "id" || key === "enabled") continue;
        try {
          component[key] = decodeDeferred(raw, refs);
        } catch (error) {
          if (options.warn) options.warn(`Could not read ${componentData.type}.${key}`);
        }
      }
      // Fill in anything the file omitted so every field is usable.
      for (const prop of defaults) {
        if (component[prop.name] !== undefined) continue;
        const fallback = typeof prop.default === "function" ? prop.default() : prop.default;
        component[prop.name] = fallback instanceof Vec2 || fallback instanceof Color
          ? fallback.copy()
          : fallback;
      }
      if (component !== object.transform) object.addComponent(component);
    }
    for (const childData of objectData.children || []) build(childData, object);
    return object;
  };

  for (const objectData of data.objects || []) {
    scene.objects.push(build(objectData, null));
  }

  // Resolve $ref placeholders now that every object exists.
  for (const placeholder of refs) {
    const target = byId.get(placeholder.id) || null;
    placeholder.resolve = target;
  }
  const resolveRefs = (value, depth = 0) => {
    if (depth > 64) return;
    if (Array.isArray(value)) {
      value.forEach((item) => resolveRefs(item, depth + 1));
      return;
    }
    if (value && typeof value === "object") {
      if (value.resolve !== undefined) return;
      if (value.__refTarget !== undefined) return;
      for (const key of Object.keys(value)) {
        const item = value[key];
        if (item && typeof item === "object" && "resolve" in item && !("$vec2" in item)) {
          value[key] = item.resolve;
        } else {
          resolveRefs(item, depth + 1);
        }
      }
    }
  };
  for (const object of scene.iterObjects()) {
    for (const component of object.components) {
      for (const key of Object.keys(component)) {
        if (key === "gameObject" || key === "runtime") continue;
        const value = component[key];
        if (value && typeof value === "object" && "resolve" in value && !("$vec2" in value)) {
          component[key] = value.resolve;
        } else {
          resolveRefs(value);
        }
      }
    }
  }
  return scene;
}

export function sceneToJSON(scene) {
  const encodeObject = (object) => ({
    id: object.id,
    name: object.name,
    active: object.active,
    tag: object.tag,
    layer: object.layer,
    components: object.components.map((component) => {
      const data = { type: component.typeName, id: component.id, enabled: component.enabled };
      for (const prop of component.constructor.PROPS || []) {
        data[prop.name] = encodeValue(component[prop.name]);
      }
      Object.assign(data, encodeValue(component.serializedExtras()));
      return data;
    }),
    children: object.children.map(encodeObject),
  });
  return {
    format: "pebble.scene/1",
    name: scene.name,
    background: encodeValue(scene.background),
    gravity: encodeValue(scene.gravity),
    render_mode: scene.renderMode,
    objects: scene.objects.map(encodeObject),
    metadata: scene.metadata,
  };
}
