// Visual scripting: the browser port of pebble/vscript.py.
//
// The node library, ports and execution model are the same as the desktop
// editor: event nodes start a flow, flow ports choose where to continue and
// data ports are evaluated lazily, with a budget so a bad graph cannot hang
// the page.

import { Vec2, Color, clamp, lerp, degToRad } from "./math.js";

const NUMBER = "number";
const VEC2 = "vec2";
const BOOL = "bool";
const STRING = "string";
const OBJECT = "object";
const COLOR = "color";
const ANY = "any";

export const NODE_DEFS = new Map();

function nd(type, title, category, options = {}) {
  NODE_DEFS.set(type, {
    type,
    title,
    category,
    inputs: options.inputs || [],
    outputs: options.outputs || [],
    flowIn: options.flowIn !== false && !options.event,
    flowOut: options.flowOut || (options.event ? ["then"] : []),
    props: options.props || [],
    exec: options.exec || null,
    evalFn: options.evalFn || null,
    event: !!options.event,
  });
}

const port = (name, kind = NUMBER, label = "") => ({ name, kind, label: label || name });

const prop = (name, fallback) => (node) => {
  const props = node.props || {};
  return props[name] !== undefined && props[name] !== null ? props[name] : fallback;
};

function toNumber(value) {
  if (typeof value === "number") return value;
  if (typeof value === "boolean") return value ? 1 : 0;
  if (value instanceof Vec2) return Math.hypot(value.x, value.y);
  const parsed = parseFloat(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function toBool(value) {
  if (typeof value === "boolean") return value;
  if (typeof value === "number") return Math.abs(value) > 1e-9;
  if (typeof value === "string") return value.length > 0;
  return value !== null && value !== undefined;
}

function toStr(value) {
  if (value === null || value === undefined) return "";
  if (value instanceof Vec2) return `${value.x}, ${value.y}`;
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : String(Math.round(value * 1000) / 1000);
  return String(value);
}

function toVec2(value) {
  if (value instanceof Vec2) return value;
  if (typeof value === "number") return new Vec2(value, value);
  if (Array.isArray(value)) return new Vec2(value[0] || 0, value[1] || 0);
  if (value && typeof value === "object" && "x" in value) return new Vec2(value.x, value.y);
  return new Vec2();
}

function defaultForKind(kind) {
  if (kind === NUMBER) return 0;
  if (kind === VEC2) return new Vec2();
  if (kind === BOOL) return false;
  if (kind === STRING) return "";
  if (kind === COLOR) return Color.white();
  return null;
}

const targetOf = (runner, inputs) => inputs.target || runner.obj;

// -- events -----------------------------------------------------------------

nd("event_start", "On Start", "Events", { event: true });
nd("event_update", "On Update", "Events", { event: true, outputs: [port("delta")] });
nd("event_key_down", "On Key Pressed", "Events", { event: true, props: [{ name: "key", fallback: "space" }] });
nd("event_key", "While Key Held", "Events", { event: true, props: [{ name: "key", fallback: "space" }] });
nd("event_timer", "Every N Seconds", "Events", {
  event: true,
  props: [{ name: "interval", fallback: 1 }, { name: "start_immediately", fallback: false }],
  outputs: [port("tick")],
});
nd("event_collision_enter", "On Collision Enter", "Events", {
  event: true,
  props: [{ name: "filter_tag", fallback: "" }],
  outputs: [port("other", OBJECT), port("normal", VEC2), port("point", VEC2)],
});
nd("event_collision_exit", "On Collision Exit", "Events", {
  event: true,
  props: [{ name: "filter_tag", fallback: "" }],
  outputs: [port("other", OBJECT)],
});
nd("event_trigger_enter", "On Trigger Enter", "Events", {
  event: true,
  props: [{ name: "filter_tag", fallback: "" }],
  outputs: [port("other", OBJECT)],
});
nd("event_trigger_exit", "On Trigger Exit", "Events", {
  event: true,
  props: [{ name: "filter_tag", fallback: "" }],
  outputs: [port("other", OBJECT)],
});
nd("event_ui_click", "On UI Click", "Events", { event: true });

// -- flow -------------------------------------------------------------------

nd("flow_branch", "Branch", "Flow", {
  inputs: [port("condition", BOOL)],
  flowOut: ["true", "false"],
  exec: (runner, node, inputs) => (toBool(inputs.condition) ? "true" : "false"),
});

nd("flow_sequence", "Sequence", "Flow", {
  flowOut: ["a", "b"],
  exec: (runner, node) => {
    runner.runPort(node.id, "a");
    runner.runPort(node.id, "b");
    return null;
  },
});

nd("flow_do_once", "Do Once", "Flow", {
  flowOut: ["then"],
  exec: (runner, node) => {
    if (runner.doOnce.has(node.id)) return null;
    runner.doOnce.add(node.id);
    return "then";
  },
});

nd("flow_delay", "Delay", "Flow", {
  inputs: [port("seconds")],
  flowOut: ["then"],
  exec: (runner, node, inputs) => {
    runner.runtime.schedule(Math.max(0, toNumber(inputs.seconds)), () => {
      if (runner.alive()) runner.runPort(node.id, "then");
    });
    return null;
  },
});

nd("flow_repeat", "Repeat", "Flow", {
  inputs: [port("times")],
  flowOut: ["then"],
  exec: (runner, node, inputs) => {
    const times = Math.min(100, Math.max(0, Math.floor(toNumber(inputs.times))));
    for (let index = 0; index < times && runner.budget > 0; index += 1) runner.runPort(node.id, "then");
    return null;
  },
});

nd("flow_flip_flop", "Flip Flop", "Flow", {
  flowOut: ["a", "b"],
  exec: (runner, node) => {
    const next = !runner.flipFlop.get(node.id);
    runner.flipFlop.set(node.id, next);
    return next ? "a" : "b";
  },
});

nd("flow_stop", "Stop", "Flow", {
  flowOut: [],
  exec: (runner) => {
    runner.stopRequested = true;
    return null;
  },
});

// -- actions ----------------------------------------------------------------

nd("action_print", "Print", "Actions", {
  inputs: [port("message", ANY)],
  exec: (runner, node, inputs) => {
    runner.runtime.log(toStr(inputs.message));
    return "then";
  },
});

nd("action_set_position", "Set Position", "Actions", {
  inputs: [port("target", OBJECT), port("position", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.worldPosition = toVec2(inputs.position);
    return "then";
  },
});

nd("action_translate", "Move By", "Actions", {
  inputs: [port("target", OBJECT), port("delta", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.worldPosition = target.transform.worldPosition.add(toVec2(inputs.delta));
    return "then";
  },
});

nd("action_set_rotation", "Set Rotation", "Actions", {
  inputs: [port("target", OBJECT), port("degrees")],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.worldRotation = toNumber(inputs.degrees);
    return "then";
  },
});

nd("action_rotate", "Rotate By", "Actions", {
  inputs: [port("target", OBJECT), port("degrees")],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.worldRotation += toNumber(inputs.degrees);
    return "then";
  },
});

nd("action_set_scale", "Set Scale", "Actions", {
  inputs: [port("target", OBJECT), port("scale", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.scale = toVec2(inputs.scale);
    return "then";
  },
});

nd("action_set_velocity", "Set Velocity", "Actions", {
  inputs: [port("target", OBJECT), port("velocity", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    const body = target ? target.getComponent("RigidBody") : null;
    if (body) {
      body.velocity = toVec2(inputs.velocity);
      body.sleeping = false;
    }
    return "then";
  },
});

nd("action_add_impulse", "Add Impulse", "Actions", {
  inputs: [port("target", OBJECT), port("impulse", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    const body = target ? target.getComponent("RigidBody") : null;
    if (body) body.applyImpulse(toVec2(inputs.impulse));
    return "then";
  },
});

nd("action_spawn", "Spawn Prefab", "Actions", {
  inputs: [port("position", VEC2)],
  outputs: [port("spawned", OBJECT)],
  props: [{ name: "prefab", fallback: "" }],
  exec: (runner, node, inputs) => {
    const prefab = prop("prefab", "")(node);
    const spawned = prefab ? runner.runtime.spawnPrefab(prefab, toVec2(inputs.position)) : null;
    runner.setOutputs(node, { spawned });
    return "then";
  },
});

nd("action_destroy", "Destroy", "Actions", {
  inputs: [port("target", OBJECT)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.destroy();
    return "then";
  },
});

nd("action_set_active", "Set Active", "Actions", {
  inputs: [port("target", OBJECT), port("active", BOOL)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.active = toBool(inputs.active);
    return "then";
  },
});

nd("action_play_sound", "Play Sound", "Actions", {
  props: [{ name: "clip", fallback: "" }, { name: "volume", fallback: 1 }],
  exec: (runner, node) => {
    const clip = prop("clip", "")(node);
    if (clip) runner.runtime.audio.play(clip, toNumber(prop("volume", 1)(node)));
    return "then";
  },
});

nd("action_play_animation", "Play Animation", "Actions", {
  inputs: [port("target", OBJECT)],
  props: [{ name: "clip", fallback: "Idle" }],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    const animator = target ? target.getComponent("SpriteAnimator") : null;
    if (animator) animator.play(String(prop("clip", "Idle")(node)), true);
    return "then";
  },
});

nd("action_set_text", "Set Text", "Actions", {
  inputs: [port("target", OBJECT), port("text", ANY)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (!target) return "then";
    const text = toStr(inputs.text);
    for (const component of target.components) {
      if (component.typeName === "UIText" || component.typeName === "TextRenderer") component.text = text;
    }
    return "then";
  },
});

nd("action_set_color", "Set Color", "Actions", {
  inputs: [port("target", OBJECT), port("color", COLOR)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    const color = inputs.color;
    if (target && color instanceof Color) {
      for (const component of target.components) {
        if (["SpriteRenderer", "ShapeRenderer", "MeshRenderer", "UIText", "UIPanel", "UIImage"].includes(component.typeName)) {
          component.color = color.copy();
        }
      }
    }
    return "then";
  },
});

nd("action_look_at", "Look At", "Actions", {
  inputs: [port("target", OBJECT), port("point", VEC2)],
  exec: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    if (target) target.transform.lookAt(toVec2(inputs.point));
    return "then";
  },
});

nd("action_load_scene", "Load Scene", "Actions", {
  props: [{ name: "scene", fallback: "" }],
  exec: (runner, node) => {
    const path = prop("scene", "")(node);
    if (path) runner.runtime.requestScene(path);
    return "then";
  },
});

nd("action_shake_camera", "Shake Camera", "Actions", {
  inputs: [port("strength"), port("duration")],
  exec: (runner, node, inputs) => {
    const camera = runner.runtime.scene.camera();
    if (camera) camera.shake(toNumber(inputs.strength) || 0.3, toNumber(inputs.duration) || 0.3);
    return "then";
  },
});

nd("action_quit", "Quit", "Actions", {
  exec: (runner) => {
    runner.runtime.quit();
    return "then";
  },
});

// -- values -----------------------------------------------------------------

nd("value_number", "Number", "Values", {
  flowOut: [],
  props: [{ name: "value", fallback: 0 }],
  evalFn: (runner, node) => ({ value: toNumber(prop("value", 0)(node)) }),
  outputs: [port("value")],
});

nd("value_vec2", "Vector", "Values", {
  flowOut: [],
  props: [{ name: "x", fallback: 0 }, { name: "y", fallback: 0 }],
  evalFn: (runner, node) => ({ value: new Vec2(toNumber(prop("x", 0)(node)), toNumber(prop("y", 0)(node))) }),
  outputs: [port("value", VEC2)],
});

nd("value_string", "Text", "Values", {
  flowOut: [],
  props: [{ name: "value", fallback: "" }],
  evalFn: (runner, node) => ({ value: String(prop("value", "")(node)) }),
  outputs: [port("value", STRING)],
});

nd("value_bool", "Boolean", "Values", {
  flowOut: [],
  props: [{ name: "value", fallback: false }],
  evalFn: (runner, node) => ({ value: toBool(prop("value", false)(node)) }),
  outputs: [port("value", BOOL)],
});

nd("value_color", "Color", "Values", {
  flowOut: [],
  props: [{ name: "value", fallback: "#ffffff" }],
  evalFn: (runner, node) => {
    const raw = prop("value", "#ffffff")(node);
    return { value: raw instanceof Color ? raw : Color.fromHex(String(raw)) };
  },
  outputs: [port("value", COLOR)],
});

// -- math -------------------------------------------------------------------

const binary = (fn) => (runner, node, inputs) => ({ result: fn(toNumber(inputs.a), toNumber(inputs.b)) });
for (const [type, title, fn] of [
  ["math_add", "Add", (a, b) => a + b],
  ["math_subtract", "Subtract", (a, b) => a - b],
  ["math_multiply", "Multiply", (a, b) => a * b],
  ["math_divide", "Divide", (a, b) => (Math.abs(b) < 1e-12 ? 0 : a / b)],
  ["math_min", "Min", (a, b) => Math.min(a, b)],
  ["math_max", "Max", (a, b) => Math.max(a, b)],
]) {
  nd(type, title, "Math", {
    inputs: [port("a"), port("b")],
    outputs: [port("result")],
    flowOut: [],
    evalFn: binary(fn),
  });
}

nd("math_random", "Random", "Math", {
  inputs: [port("min"), port("max")],
  outputs: [port("result")],
  flowOut: [],
  evalFn: (runner, node, inputs) => {
    const low = toNumber(inputs.min);
    const high = toNumber(inputs.max);
    return { result: low + Math.random() * (high - low) };
  },
});

nd("math_clamp", "Clamp", "Math", {
  inputs: [port("value"), port("min"), port("max")],
  outputs: [port("result")],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({
    result: clamp(toNumber(inputs.value), toNumber(inputs.min), toNumber(inputs.max)),
  }),
});

nd("math_lerp", "Lerp", "Math", {
  inputs: [port("a"), port("b"), port("t")],
  outputs: [port("result")],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({
    result: lerp(toNumber(inputs.a), toNumber(inputs.b), toNumber(inputs.t)),
  }),
});

for (const [type, title, fn] of [
  ["math_abs", "Absolute", Math.abs],
  ["math_sin", "Sine (deg)", (value) => Math.sin(degToRad(value))],
  ["math_cos", "Cosine (deg)", (value) => Math.cos(degToRad(value))],
]) {
  nd(type, title, "Math", {
    inputs: [port("value")],
    outputs: [port("result")],
    flowOut: [],
    evalFn: (runner, node, inputs) => ({ result: fn(toNumber(inputs.value)) }),
  });
}

nd("math_distance", "Distance", "Math", {
  inputs: [port("a", VEC2), port("b", VEC2)],
  outputs: [port("result")],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: toVec2(inputs.a).distanceTo(toVec2(inputs.b)) }),
});

nd("vector_add", "Add Vectors", "Math", {
  inputs: [port("a", VEC2), port("b", VEC2)],
  outputs: [port("result", VEC2)],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: toVec2(inputs.a).add(toVec2(inputs.b)) }),
});

nd("vector_scale", "Scale Vector", "Math", {
  inputs: [port("vector", VEC2), port("factor")],
  outputs: [port("result", VEC2)],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: toVec2(inputs.vector).scale(toNumber(inputs.factor)) }),
});

nd("vector_length", "Vector Length", "Math", {
  inputs: [port("vector", VEC2)],
  outputs: [port("result")],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: toVec2(inputs.vector).length() }),
});

nd("vector_normalize", "Normalize Vector", "Math", {
  inputs: [port("vector", VEC2)],
  outputs: [port("result", VEC2)],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: toVec2(inputs.vector).normalized() }),
});

// -- logic ------------------------------------------------------------------

nd("logic_compare", "Compare", "Logic", {
  inputs: [port("a", ANY), port("b", ANY)],
  outputs: [port("result", BOOL)],
  flowOut: [],
  props: [{ name: "operator", fallback: "==" }],
  evalFn: (runner, node, inputs) => {
    const operator = String(prop("operator", "==")(node));
    const a = inputs.a;
    const b = inputs.b;
    const left = a instanceof Vec2 ? toNumber(a) : a;
    const right = b instanceof Vec2 ? toNumber(b) : b;
    switch (operator) {
      case "!=": return { result: left !== right };
      case ">": return { result: toNumber(left) > toNumber(right) };
      case "<": return { result: toNumber(left) < toNumber(right) };
      case ">=": return { result: toNumber(left) >= toNumber(right) };
      case "<=": return { result: toNumber(left) <= toNumber(right) };
      default: return { result: left === right };
    }
  },
});

for (const [type, title, fn] of [
  ["logic_and", "And", (a, b) => a && b],
  ["logic_or", "Or", (a, b) => a || b],
]) {
  nd(type, title, "Logic", {
    inputs: [port("a", BOOL), port("b", BOOL)],
    outputs: [port("result", BOOL)],
    flowOut: [],
    evalFn: (runner, node, inputs) => ({ result: fn(toBool(inputs.a), toBool(inputs.b)) }),
  });
}

nd("logic_not", "Not", "Logic", {
  inputs: [port("value", BOOL)],
  outputs: [port("result", BOOL)],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: !toBool(inputs.value) }),
});

// -- objects ----------------------------------------------------------------

nd("get_self", "Self", "Objects", {
  outputs: [port("value", OBJECT)],
  flowOut: [],
  evalFn: (runner) => ({ value: runner.obj }),
});

nd("get_object_by_name", "Find By Name", "Objects", {
  outputs: [port("value", OBJECT)],
  flowOut: [],
  props: [{ name: "name", fallback: "" }],
  evalFn: (runner, node) => ({ value: runner.runtime.find(toStr(prop("name", "")(node))) }),
});

nd("get_object_by_tag", "Find By Tag", "Objects", {
  outputs: [port("value", OBJECT)],
  flowOut: [],
  props: [{ name: "tag", fallback: "" }],
  evalFn: (runner, node) => ({ value: runner.runtime.findWithTag(toStr(prop("tag", "")(node))) }),
});

nd("get_position", "Get Position", "Objects", {
  inputs: [port("target", OBJECT)],
  outputs: [port("value", VEC2)],
  flowOut: [],
  evalFn: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    return { value: target ? target.transform.worldPosition : new Vec2() };
  },
});

nd("get_rotation", "Get Rotation", "Objects", {
  inputs: [port("target", OBJECT)],
  outputs: [port("value")],
  flowOut: [],
  evalFn: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    return { value: target ? target.transform.worldRotation : 0 };
  },
});

nd("get_velocity", "Get Velocity", "Objects", {
  inputs: [port("target", OBJECT)],
  outputs: [port("value", VEC2)],
  flowOut: [],
  evalFn: (runner, node, inputs) => {
    const target = targetOf(runner, inputs);
    const body = target ? target.getComponent("RigidBody") : null;
    return { value: body ? body.velocity.copy() : new Vec2() };
  },
});

// -- input, time, physics ---------------------------------------------------

nd("input_key_held", "Key Held", "Input", {
  outputs: [port("value", BOOL)],
  flowOut: [],
  props: [{ name: "key", fallback: "space" }],
  evalFn: (runner, node) => ({ value: runner.runtime.input.key(toStr(prop("key", "space")(node))) }),
});

nd("get_mouse_position", "Mouse Position", "Input", {
  outputs: [port("screen", VEC2), port("world", VEC2)],
  flowOut: [],
  evalFn: (runner) => ({
    screen: runner.runtime.input.mousePosition.copy(),
    world: runner.runtime.input.mouseWorldPosition.copy(),
  }),
});

nd("time_time", "Time", "Time", {
  outputs: [port("value")],
  flowOut: [],
  evalFn: (runner) => ({ value: runner.runtime.time.time }),
});

nd("time_delta", "Delta Time", "Time", {
  outputs: [port("value")],
  flowOut: [],
  evalFn: (runner) => ({ value: runner.runtime.time.deltaTime }),
});

nd("physics_raycast", "Raycast", "Physics", {
  inputs: [port("origin", VEC2), port("direction", VEC2), port("distance")],
  outputs: [port("hit", BOOL), port("object", OBJECT), port("point", VEC2), port("distance")],
  flowOut: [],
  evalFn: (runner, node, inputs) => {
    const distance = toNumber(inputs.distance) || 1000;
    const hit = runner.runtime.physics.raycast(toVec2(inputs.origin), toVec2(inputs.direction), distance);
    return hit
      ? { hit: true, object: hit.gameObject, point: hit.point, distance: hit.distance }
      : { hit: false, object: null, point: new Vec2(), distance: 0 };
  },
});

// -- variables --------------------------------------------------------------

function varStore(runner, node) {
  return String(prop("scope", "self")(node)) === "global" ? runner.runtime.variables : runner.vars;
}

nd("var_get", "Get Variable", "Variables", {
  outputs: [port("value", ANY)],
  flowOut: [],
  props: [{ name: "name", fallback: "score" }, { name: "scope", fallback: "self" }],
  evalFn: (runner, node) => {
    const store = varStore(runner, node);
    const name = toStr(prop("name", "score")(node));
    return { value: store[name] !== undefined ? store[name] : 0 };
  },
});

nd("var_set", "Set Variable", "Variables", {
  inputs: [port("value", ANY)],
  props: [{ name: "name", fallback: "score" }, { name: "scope", fallback: "self" }],
  exec: (runner, node, inputs) => {
    varStore(runner, node)[toStr(prop("name", "score")(node))] = inputs.value;
    return "then";
  },
});

nd("var_change", "Change Variable", "Variables", {
  inputs: [port("amount")],
  props: [{ name: "name", fallback: "score" }, { name: "scope", fallback: "self" }],
  exec: (runner, node, inputs) => {
    const store = varStore(runner, node);
    const name = toStr(prop("name", "score")(node));
    const amount = toNumber(inputs.amount);
    const current = store[name] === undefined ? 0 : store[name];
    store[name] = toNumber(current) + (amount === 0 ? 1 : amount);
    return "then";
  },
});

nd("var_toggle", "Toggle Variable", "Variables", {
  props: [{ name: "name", fallback: "flag" }, { name: "scope", fallback: "self" }],
  exec: (runner, node) => {
    const store = varStore(runner, node);
    const name = toStr(prop("name", "flag")(node));
    store[name] = !toBool(store[name]);
    return "then";
  },
});

nd("text_join", "Join Text", "Values", {
  inputs: [port("a", ANY), port("b", ANY)],
  outputs: [port("result", STRING)],
  flowOut: [],
  evalFn: (runner, node, inputs) => ({ result: `${toStr(inputs.a)}${toStr(inputs.b)}` }),
});

// -- runner -----------------------------------------------------------------

export class GraphRunner {
  static MAX_BUDGET = 5000;
  static MAX_DEPTH = 160;

  constructor(component, runtime) {
    this.component = component;
    this.obj = component.gameObject;
    this.runtime = runtime;
    this.graph = component.graph && typeof component.graph === "object"
      ? component.graph
      : { nodes: [], edges: [], variables: {} };
    this.nodes = new Map();
    for (const node of this.graph.nodes || []) {
      if (node && node.id) this.nodes.set(String(node.id), node);
    }
    this.edges = (this.graph.edges || []).filter((edge) => edge && this.nodes.has(String(edge.from)));
    this.vars = JSON.parse(JSON.stringify(this.graph.variables || {}));
    this.doOnce = new Set();
    this.flipFlop = new Map();
    this.timers = new Map();
    this.timerTicks = new Map();
    this.eventPayload = {};
    this.budget = GraphRunner.MAX_BUDGET;
    this.depth = 0;
    this.stopRequested = false;
    this.lastError = null;
    this._cache = new Map();
    this._execOutputs = new Map();
    this._visiting = new Set();
    this._inEdges = new Map();
    this._outEdges = new Map();
    this._eventNodes = new Map();
    this._indexEdges();
  }

  _indexEdges() {
    for (const edge of this.edges) {
      const from = String(edge.from);
      const to = String(edge.to);
      if (!this.nodes.has(to)) continue;
      const fromPort = String(edge.from_port || "then");
      const toPort = String(edge.to_port || "in");
      const key = `${from}|${fromPort}`;
      if (!this._outEdges.has(key)) this._outEdges.set(key, []);
      this._outEdges.get(key).push(edge);
      this._inEdges.set(`${to}|${toPort}`, edge);
    }
    for (const node of this.nodes.values()) {
      const type = String(node.type);
      if (!this._eventNodes.has(type)) this._eventNodes.set(type, []);
      this._eventNodes.get(type).push(node);
    }
  }

  alive() {
    return !!(this.obj && this.obj.alive && this.obj.scene === this.runtime.scene && this.runtime.running);
  }

  _beginEvent() {
    this._cache.clear();
    this._execOutputs.clear();
    this._visiting.clear();
    this.budget = GraphRunner.MAX_BUDGET;
    this.depth = 0;
    this.stopRequested = false;
  }

  _definition(node) {
    return NODE_DEFS.get(String(node.type)) || null;
  }

  _evalInput(node, def) {
    const edge = this._inEdges.get(`${node.id}|${def.name}`);
    if (edge) return this._evalOutput(String(edge.from), String(edge.from_port));
    return defaultForKind(def.kind);
  }

  _evalOutput(nodeId, portName) {
    if (this._cache.has(nodeId)) {
      const cached = this._cache.get(nodeId);
      return cached[portName] !== undefined ? cached[portName] : defaultForKind(ANY);
    }
    const node = this.nodes.get(nodeId);
    if (!node) return null;
    if (this._visiting.has(nodeId)) return 0;
    const definition = this._definition(node);
    if (!definition) return null;
    if (!definition.evalFn) {
      const outputs = this._execOutputs.get(nodeId) || {};
      return outputs[portName];
    }
    this._visiting.add(nodeId);
    let outputs = {};
    try {
      const inputs = {};
      for (const def of definition.inputs) inputs[def.name] = this._evalInput(node, def);
      outputs = definition.evalFn(this, node, inputs) || {};
    } catch (error) {
      this.lastError = `${definition.title}: ${error.message}`;
      this.runtime.error(`Visual script error in ${definition.title}: ${error.message}`);
      outputs = {};
    } finally {
      this._visiting.delete(nodeId);
    }
    this._cache.set(nodeId, outputs);
    return outputs[portName];
  }

  setOutputs(node, outputs) {
    this._execOutputs.set(String(node.id), { ...outputs });
  }

  runPort(nodeId, portName) {
    for (const edge of this._outEdges.get(`${nodeId}|${portName}`) || []) {
      this._execute(String(edge.to));
    }
  }

  _execute(nodeId) {
    if (this.budget <= 0 || this.stopRequested) return;
    if (this.depth > GraphRunner.MAX_DEPTH) return;
    const node = this.nodes.get(nodeId);
    if (!node) return;
    const definition = this._definition(node);
    if (!definition || !definition.exec) return;
    this.budget -= 1;
    const inputs = {};
    try {
      for (const def of definition.inputs) inputs[def.name] = this._evalInput(node, def);
    } catch (error) {
      this.runtime.error(`Visual script input error: ${error.message}`);
      return;
    }
    this.depth += 1;
    let nextPort = null;
    try {
      nextPort = definition.exec(this, node, inputs);
    } catch (error) {
      this.lastError = error.message;
      this.runtime.error(`Visual script error in ${definition.title}: ${error.message}`);
    } finally {
      this.depth -= 1;
    }
    if (typeof nextPort === "string") this.runPort(nodeId, nextPort);
  }

  _fire(node, payload = {}) {
    if (!this.alive()) return;
    const definition = this._definition(node);
    if (!definition) return;
    const filterTag = String((node.props || {}).filter_tag || "").trim();
    if (filterTag) {
      const other = payload.other;
      if (!other || other.tag !== filterTag) return;
    }
    this.eventPayload = payload;
    this._beginEvent();
    this.runPort(String(node.id), "then");
  }

  start() {
    if (!this.alive()) return;
    for (const node of this._eventNodes.get("event_start") || []) this._fire(node);
    for (const node of this._eventNodes.get("event_timer") || []) {
      this.timers.set(String(node.id), 0);
      this.timerTicks.set(String(node.id), 0);
      if (toBool(prop("start_immediately", false)(node))) this._fireTimer(node);
    }
  }

  _fireTimer(node) {
    this._fire(node, { tick: this.timerTicks.get(String(node.id)) || 0 });
  }

  updateEvent() {
    if (!this.alive()) return;
    const input = this.runtime.input;
    const delta = this.runtime.time.deltaTime;
    for (const node of this._eventNodes.get("event_update") || []) this._fire(node, { delta });
    for (const node of this._eventNodes.get("event_key_down") || []) {
      if (input.keyDown(toStr(prop("key", "space")(node)))) this._fire(node);
    }
    for (const node of this._eventNodes.get("event_key") || []) {
      if (input.key(toStr(prop("key", "space")(node)))) this._fire(node);
    }
    for (const node of this._eventNodes.get("event_timer") || []) {
      const id = String(node.id);
      const interval = Math.max(0.02, toNumber(prop("interval", 1)(node)));
      let elapsed = (this.timers.get(id) || 0) + delta;
      if (elapsed >= interval) {
        elapsed %= interval;
        this.timerTicks.set(id, (this.timerTicks.get(id) || 0) + 1);
        this.timers.set(id, elapsed);
        this._fireTimer(node);
      } else {
        this.timers.set(id, elapsed);
      }
    }
  }

  dispatchCollision(kind, other, normal, point) {
    const eventType = {
      collision_enter: "event_collision_enter",
      collision_exit: "event_collision_exit",
      trigger_enter: "event_trigger_enter",
      trigger_exit: "event_trigger_exit",
    }[kind];
    if (!eventType) return;
    const payload = { other, normal, point };
    for (const node of this._eventNodes.get(eventType) || []) this._fire(node, payload);
  }

  dispatch(eventType, payload = {}) {
    for (const node of this._eventNodes.get(eventType) || []) this._fire(node, payload);
  }
}
