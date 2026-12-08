// Impulse-based 2D physics, ported from pebble/physics.py.
//
// Boxes and circles, static/kinematic/dynamic bodies, triggers, enter/stay/exit
// events, raycasts and sleeping - the same solver the desktop engine runs.

import { Vec2, Rect, matApply, matInverse } from "./math.js";
import { Component, registerComponent } from "./scene.js";

export class Collider extends Component {
  static typeName = "Collider";
  static shape = "box";
  static PROPS = [
    { name: "offset", kind: "vec2", label: "Offset", step: 0.05 },
    { name: "is_trigger", kind: "bool", label: "Is Trigger" },
    {
      name: "depth", kind: "float", label: "Depth (Z)", min: 0, step: 0.1, default: 0,
      tooltip: "Triggers also need to overlap in depth, so you can walk around them in 3D. 0 ignores depth.",
    },
  ];

  constructor() {
    super();
    this.offset = new Vec2();
    this.is_trigger = false;
    this.depth = 0;
  }

  worldCenter() {
    return matApply(this.transform.worldMatrix(), this.offset);
  }

  worldRotation() {
    return this.transform.worldRotation;
  }

  worldScale() {
    return this.transform.worldScale;
  }

  halfExtents() {
    return new Vec2(0.5, 0.5);
  }

  worldRadius() {
    return 0.5;
  }

  get shape() {
    return this.constructor.shape;
  }

  bounds() {
    const center = this.worldCenter();
    if (this.shape === "circle") {
      const radius = this.worldRadius();
      return new Rect(center.x - radius, center.y - radius, radius * 2, radius * 2);
    }
    const half = this.halfExtents();
    return Rect.fromCenter(center, new Vec2(half.x * 2, half.y * 2)).expanded(0.02);
  }

  points() {
    const center = this.worldCenter();
    const half = this.halfExtents();
    const angle = this.worldRotation();
    return [
      center.add(new Vec2(-half.x, -half.y).rotated(angle)),
      center.add(new Vec2(half.x, -half.y).rotated(angle)),
      center.add(new Vec2(half.x, half.y).rotated(angle)),
      center.add(new Vec2(-half.x, half.y).rotated(angle)),
    ];
  }

  containsPoint(point) {
    if (this.shape === "circle") return point.distanceTo(this.worldCenter()) <= this.worldRadius();
    const local = point.sub(this.worldCenter()).rotated(-this.worldRotation());
    const half = this.halfExtents();
    return Math.abs(local.x) <= half.x && Math.abs(local.y) <= half.y;
  }

  sizeVec() {
    if (this.shape === "circle") {
      const radius = this.worldRadius() * 2;
      return new Vec2(radius, radius);
    }
    const half = this.halfExtents();
    return new Vec2(half.x * 2, half.y * 2);
  }
}

export class BoxCollider extends Collider {
  static typeName = "BoxCollider";
  static shape = "box";
  static PROPS = [
    ...Collider.PROPS,
    { name: "size", kind: "vec2", label: "Size", min: 0.001, step: 0.05, default: new Vec2(1, 1) },
  ];

  constructor() {
    super();
    this.size = new Vec2(1, 1);
  }

  halfExtents() {
    const scale = this.worldScale();
    return new Vec2(Math.abs(this.size.x * scale.x) * 0.5, Math.abs(this.size.y * scale.y) * 0.5);
  }
}

export class CircleCollider extends Collider {
  static typeName = "CircleCollider";
  static shape = "circle";
  static PROPS = [
    ...Collider.PROPS,
    { name: "radius", kind: "float", label: "Radius", min: 0.001, step: 0.05, default: 0.5 },
  ];

  constructor() {
    super();
    this.radius = 0.5;
  }

  worldRadius() {
    const scale = this.worldScale();
    return Math.abs(this.radius) * Math.max(Math.abs(scale.x), Math.abs(scale.y));
  }
}

export class RigidBody extends Component {
  static typeName = "RigidBody";
  static PROPS = [
    { name: "body_type", kind: "enum", label: "Body Type", options: ["dynamic", "kinematic", "static"] },
    { name: "mass", kind: "float", label: "Mass", min: 0.001, step: 0.1 },
    { name: "gravity_scale", kind: "float", label: "Gravity Scale", step: 0.1 },
    { name: "velocity", kind: "vec2", label: "Velocity", step: 0.1 },
    { name: "angular_velocity", kind: "float", label: "Angular Velocity", step: 1, suffix: "°/s" },
    { name: "friction", kind: "float", label: "Friction", min: 0, max: 1, step: 0.05 },
    { name: "restitution", kind: "float", label: "Bounciness", min: 0, max: 1, step: 0.05 },
    { name: "linear_damping", kind: "float", label: "Linear Damping", min: 0, max: 20, step: 0.1 },
    { name: "angular_damping", kind: "float", label: "Angular Damping", min: 0, max: 20, step: 0.1 },
    { name: "freeze_rotation", kind: "bool", label: "Freeze Rotation" },
  ];

  constructor() {
    super();
    this.body_type = "dynamic";
    this.mass = 1;
    this.gravity_scale = 1;
    this.velocity = new Vec2();
    this.angular_velocity = 0;
    this.friction = 0.4;
    this.restitution = 0;
    this.linear_damping = 0;
    this.angular_damping = 2;
    this.freeze_rotation = false;
    this.grounded = false;
    this.max_speed = 0;
    this.sleeping = false;
    this._sleep_time = 0;
  }

  get isDynamic() { return this.body_type === "dynamic"; }
  get isKinematic() { return this.body_type === "kinematic"; }

  addForce(force) {
    if (!this.isDynamic) return;
    this.velocity = this.velocity.add(force.scale((1 / Math.max(this.mass, 1e-6)) * 0.016));
  }

  applyImpulse(impulse) {
    if (!this.isDynamic) return;
    this.velocity = this.velocity.add(impulse.scale(1 / Math.max(this.mass, 1e-6)));
  }

  moveBy(delta) {
    this.transform.worldPosition = this.transform.worldPosition.add(delta);
  }
}

// -- collision math ---------------------------------------------------------

const EPSILON = 1e-6;

class BodyProxy {
  constructor(collider, rigidbody) {
    this.obj = collider.gameObject;
    this.collider = collider;
    this.shape = collider.shape;
    this.center = collider.worldCenter();
    this.radius = collider.worldRadius();
    this.half = collider.halfExtents();
    this.angle = collider.worldRotation();
    this.trigger = !!collider.is_trigger;
    this.rigidbody = rigidbody;
    this.is_dynamic = !!(rigidbody && rigidbody.body_type === "dynamic");
    this.is_kinematic = !!(rigidbody && rigidbody.body_type === "kinematic");
    this.sleeping = !!(rigidbody && rigidbody.sleeping);
    const mass = rigidbody ? Math.max(rigidbody.mass, 0.0001) : 0;
    this.mass = mass;
    if (this.is_dynamic) {
      this.inv_mass = 1 / mass;
      const inertia = this._inertia(mass);
      this.inv_inertia = inertia > EPSILON ? 1 / inertia : 0;
      this.velocity = rigidbody.velocity.copy();
      this.angular_velocity = Number(rigidbody.angular_velocity) || 0;
      this.friction = Number(rigidbody.friction) || 0;
      this.restitution = Number(rigidbody.restitution) || 0;
    } else {
      this.inv_mass = 0;
      this.inv_inertia = 0;
      this.velocity = rigidbody && this.is_kinematic ? rigidbody.velocity.copy() : new Vec2();
      this.angular_velocity = 0;
      this.friction = rigidbody ? Number(rigidbody.friction) || 0 : 0.4;
      this.restitution = rigidbody ? Number(rigidbody.restitution) || 0 : 0;
    }
  }

  _inertia(mass) {
    if (this.shape === "circle") return 0.5 * mass * this.radius * this.radius;
    const width = Math.max(this.half.x * 2, 0.001);
    const height = Math.max(this.half.y * 2, 0.001);
    return (mass * (width * width + height * height)) / 12;
  }

  bounds() {
    if (this.shape === "circle") {
      return new Rect(this.center.x - this.radius, this.center.y - this.radius, this.radius * 2, this.radius * 2);
    }
    return Rect.fromPoints(this.points());
  }

  points() {
    return [
      this.center.add(new Vec2(-this.half.x, -this.half.y).rotated(this.angle)),
      this.center.add(new Vec2(this.half.x, -this.half.y).rotated(this.angle)),
      this.center.add(new Vec2(this.half.x, this.half.y).rotated(this.angle)),
      this.center.add(new Vec2(-this.half.x, this.half.y).rotated(this.angle)),
    ];
  }

  axes() {
    return [Vec2.fromAngle(this.angle).normalized(), Vec2.fromAngle(this.angle + 90).normalized()];
  }

  support(direction) {
    if (this.shape === "circle") return this.center.add(direction.normalized().scale(this.radius));
    let best = this.center;
    let bestDot = -Infinity;
    for (const point of this.points()) {
      const value = point.dot(direction);
      if (value > bestDot) {
        bestDot = value;
        best = point;
      }
    }
    return best;
  }

  velocityAt(point) {
    const r = point.sub(this.center);
    return this.velocity.add(new Vec2(-r.y, r.x).scale(this.angular_velocity));
  }
}

class Manifold {
  constructor(a, b, normal, depth, point) {
    this.a = a;
    this.b = b;
    this.normal = normal;
    this.depth = depth;
    this.point = point;
  }

  get isTrigger() {
    return this.a.trigger || this.b.trigger;
  }
}

function projectRange(points, axis) {
  let min = Infinity;
  let max = -Infinity;
  for (const point of points) {
    const value = point.dot(axis);
    if (value < min) min = value;
    if (value > max) max = value;
  }
  return [min, max];
}

function collideCircleCircle(a, b) {
  const delta = b.center.sub(a.center);
  const distance = delta.length();
  const minimum = a.radius + b.radius;
  if (distance >= minimum) return null;
  if (distance <= EPSILON) {
    return new Manifold(a, b, new Vec2(0, -1), minimum, a.center.copy());
  }
  const normal = delta.scale(1 / distance);
  return new Manifold(a, b, normal, minimum - distance, a.center.add(normal.scale(a.radius)));
}

function collideCircleBox(circle, box) {
  const local = circle.center.sub(box.center).rotated(-box.angle);
  const half = box.half;
  const closest = new Vec2(
    Math.max(-half.x, Math.min(local.x, half.x)),
    Math.max(-half.y, Math.min(local.y, half.y)),
  );
  const delta = local.sub(closest);
  const distanceSq = delta.lengthSquared();
  if (distanceSq <= EPSILON) {
    const dx = half.x - Math.abs(local.x);
    const dy = half.y - Math.abs(local.y);
    let localNormal;
    let depth;
    if (dx < dy) {
      localNormal = new Vec2(local.x >= 0 ? 1 : -1, 0);
      depth = dx + circle.radius;
    } else {
      localNormal = new Vec2(0, local.y >= 0 ? 1 : -1);
      depth = dy + circle.radius;
    }
    const normal = localNormal.rotated(box.angle);
    const contact = local.sub(localNormal.scale(Math.abs(dx < dy ? dx : dy)));
    return new Manifold(box, circle, normal, depth, box.center.add(contact.rotated(box.angle)));
  }
  const distance = Math.sqrt(distanceSq);
  if (distance >= circle.radius) return null;
  const localNormal = delta.scale(1 / distance);
  return new Manifold(
    box, circle, localNormal.rotated(box.angle), circle.radius - distance,
    box.center.add(closest.rotated(box.angle)),
  );
}

function boxBoxContactPoint(a, b, normal) {
  const tangent = new Vec2(-normal.y, normal.x);
  const pointsA = a.points();
  const pointsB = b.points();
  const [minA, maxA] = projectRange(pointsA, tangent);
  const [minB, maxB] = projectRange(pointsB, tangent);
  const mid = (Math.max(minA, minB) + Math.min(maxA, maxB)) * 0.5;
  const base = a.support(normal);
  return base.add(tangent.scale(mid - base.dot(tangent)));
}

function collideBoxBox(a, b) {
  const pointsA = a.points();
  const pointsB = b.points();
  let depth = Infinity;
  let axisBest = new Vec2(0, -1);
  for (const rawAxis of a.axes().concat(b.axes())) {
    const axis = rawAxis.normalized();
    const [minA, maxA] = projectRange(pointsA, axis);
    const [minB, maxB] = projectRange(pointsB, axis);
    const overlap = Math.min(maxA, maxB) - Math.max(minA, minB);
    if (overlap <= 0) return null;
    if (overlap < depth) {
      depth = overlap;
      axisBest = axis;
    }
  }
  if (b.center.sub(a.center).dot(axisBest) < 0) axisBest = axisBest.negated();
  return new Manifold(a, b, axisBest, depth, boxBoxContactPoint(a, b, axisBest));
}

function collide(a, b) {
  if (a.shape === "circle" && b.shape === "circle") return collideCircleCircle(a, b);
  if (a.shape === "box" && b.shape === "circle") return collideCircleBox(b, a);
  if (a.shape === "circle" && b.shape === "box") {
    const manifold = collideCircleBox(a, b);
    return manifold ? new Manifold(a, b, manifold.normal.negated(), manifold.depth, manifold.point) : null;
  }
  return collideBoxBox(a, b);
}

function resolveManifold(manifold, applyImpulse = true, applyPosition = true) {
  const { a, b } = manifold;
  if (a.inv_mass + b.inv_mass <= 0) return;
  const normal = manifold.normal;
  const depth = Math.max(manifold.depth, 0);
  if (depth <= 0) return;

  const invSum = a.inv_mass + b.inv_mass;
  if (applyPosition) {
    const correction = (Math.max(depth - 0.003, 0) * 0.8) / invSum;
    if (correction > 0) {
      a.center = a.center.sub(normal.scale(correction * a.inv_mass));
      b.center = b.center.add(normal.scale(correction * b.inv_mass));
    }
  }
  if (!applyImpulse) return;

  const contact = manifold.point;
  const ra = contact.sub(a.center);
  const rb = contact.sub(b.center);
  const relative = b.velocityAt(contact).sub(a.velocityAt(contact));
  const along = relative.dot(normal);
  if (along > 0) return;

  const raCrossN = ra.cross(normal);
  const rbCrossN = rb.cross(normal);
  const denominator = a.inv_mass + b.inv_mass
    + raCrossN * raCrossN * a.inv_inertia + rbCrossN * rbCrossN * b.inv_inertia;
  if (denominator <= EPSILON) return;

  let restitution = Math.max(a.restitution, b.restitution);
  if (Math.abs(along) < 1.2) restitution = 0;
  const magnitude = (-(1 + restitution) * along) / denominator;
  const impulse = normal.scale(magnitude);
  a.velocity = a.velocity.sub(impulse.scale(a.inv_mass));
  b.velocity = b.velocity.add(impulse.scale(b.inv_mass));
  a.angular_velocity -= ra.cross(impulse) * a.inv_inertia;
  b.angular_velocity += rb.cross(impulse) * b.inv_inertia;

  const tangentRelative = b.velocityAt(contact).sub(a.velocityAt(contact));
  let tangent = tangentRelative.sub(normal.scale(tangentRelative.dot(normal)));
  if (tangent.lengthSquared() > EPSILON * EPSILON) {
    tangent = tangent.normalized();
    const raCrossT = ra.cross(tangent);
    const rbCrossT = rb.cross(tangent);
    const tangentDenominator = a.inv_mass + b.inv_mass
      + raCrossT * raCrossT * a.inv_inertia + rbCrossT * rbCrossT * b.inv_inertia;
    if (tangentDenominator > EPSILON) {
      let frictionImpulse = -tangentRelative.dot(tangent) / tangentDenominator;
      const mu = Math.sqrt(Math.max(a.friction, 0) * Math.max(b.friction, 0));
      const maxFriction = Math.abs(magnitude) * mu;
      frictionImpulse = Math.max(-maxFriction, Math.min(frictionImpulse, maxFriction));
      const friction = tangent.scale(frictionImpulse);
      a.velocity = a.velocity.sub(friction.scale(a.inv_mass));
      b.velocity = b.velocity.add(friction.scale(b.inv_mass));
      a.angular_velocity -= ra.cross(friction) * a.inv_inertia;
      b.angular_velocity += rb.cross(friction) * b.inv_inertia;
    }
  }

  if (!a.is_dynamic) {
    a.velocity = new Vec2();
    a.angular_velocity = 0;
  }
  if (!b.is_dynamic) {
    b.velocity = new Vec2();
    b.angular_velocity = 0;
  }
}

// -- world ------------------------------------------------------------------

export class PhysicsWorld {
  constructor(scene) {
    this.scene = scene;
    this.gravity = new Vec2(0, 980);
    this.iterations = 8;
    this.positionIterations = 4;
    this.maxSubsteps = 32;
    this.enabled = true;
    this.events = [];
    this._contacts = new Map();
    this.lastStepMs = 0;
  }

  syncFromScene() {
    if (this.scene) this.gravity = this.scene.gravity.copy();
  }

  collect() {
    const proxies = [];
    if (!this.scene) return proxies;
    for (const object of this.scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      const body = object.getComponent("RigidBody");
      for (const component of object.components) {
        if (component instanceof Collider && component.enabled) proxies.push(new BodyProxy(component, body));
      }
    }
    return proxies;
  }

  _integrate(proxies, dt) {
    for (const proxy of proxies) {
      if (!proxy.is_dynamic || proxy.trigger) continue;
      const body = proxy.rigidbody;
      if (body.sleeping) {
        if (body.velocity.length() > 0.01 || Math.abs(body.angular_velocity) > 1) {
          body.sleeping = false;
          body._sleep_time = 0;
        } else {
          continue;
        }
      }
      body.grounded = false;
      proxy.velocity = proxy.velocity.add(this.gravity.scale(body.gravity_scale * dt));
      if (body.linear_damping > 0) {
        proxy.velocity = proxy.velocity.scale(Math.max(0, 1 - body.linear_damping * dt));
      }
      if (body.max_speed && proxy.velocity.length() > body.max_speed) {
        proxy.velocity = proxy.velocity.clampedLength(body.max_speed);
      }
      if (!body.freeze_rotation) {
        proxy.angular_velocity *= Math.max(0, 1 - body.angular_damping * dt);
      } else {
        proxy.angular_velocity = 0;
      }
      const transform = proxy.collider.transform;
      transform.worldPosition = transform.worldPosition.add(proxy.velocity.scale(dt));
      if (!body.freeze_rotation && Math.abs(proxy.angular_velocity) > EPSILON) {
        transform.worldRotation = transform.worldRotation + proxy.angular_velocity * dt;
      }
      proxy.center = proxy.collider.worldCenter();
      proxy.angle = proxy.collider.worldRotation();
      body.velocity = proxy.velocity;
      body.angular_velocity = proxy.angular_velocity;
    }
  }

  _pairs(proxies) {
    if (proxies.length < 2) return [];
    const active = (proxy) => {
      if (proxy.is_dynamic) return !proxy.sleeping;
      if (proxy.is_kinematic) return proxy.velocity.length() > 0.001;
      return false;
    };
    if (!proxies.some((proxy) => active(proxy) || proxy.trigger)) return [];
    const pairs = [];
    for (let i = 0; i < proxies.length; i += 1) {
      const a = proxies[i];
      const boundsA = a.bounds();
      for (let j = i + 1; j < proxies.length; j += 1) {
        const b = proxies[j];
        if (a.obj === b.obj) continue;
        if (!active(a) && !active(b) && !(a.trigger || b.trigger)) continue;
        if (boundsA.overlaps(b.bounds()) && this._depthOverlap(a, b)) pairs.push([a, b]);
      }
    }
    return pairs;
  }

  _pairKey(a, b) {
    return [a.collider.id, b.collider.id].sort().join("|");
  }

  _substeps(proxies, dt) {
    let count = 1;
    for (const proxy of proxies) {
      if (!proxy.is_dynamic) continue;
      const size = proxy.shape === "circle"
        ? proxy.radius * 2
        : Math.max(0.05, Math.min(proxy.half.x, proxy.half.y) * 2);
      const speed = proxy.velocity.length() + Math.abs(proxy.angular_velocity)
        * Math.max(proxy.half.x, proxy.half.y, proxy.radius);
      const travel = speed * dt;
      const limit = Math.max(0.02, size * 0.4);
      if (travel > limit) count = Math.max(count, Math.ceil(travel / limit));
    }
    return Math.max(1, Math.min(count, this.maxSubsteps));
  }

  step(dt) {
    if (!this.enabled || dt <= 0) return [];
    const started = performance.now();
    this.events = [];
    const proxies = this.collect();
    const substeps = this._substeps(proxies, dt);
    const subDt = dt / substeps;
    const touched = new Map();

    for (let stepIndex = 0; stepIndex < substeps; stepIndex += 1) {
      this._integrate(proxies, subDt);
      const contacts = new Map();
      const solved = new Set();
      const candidatePairs = this._pairs(proxies);
      for (let iteration = 0; iteration < Math.max(1, this.iterations); iteration += 1) {
        const manifolds = [];
        for (const [a, b] of candidatePairs) {
          const manifold = collide(a, b);
          if (manifold) {
            manifolds.push(manifold);
            contacts.set(this._pairKey(a, b), manifold);
          }
        }
        if (!manifolds.length) break;
        manifolds.sort((m, n) => -(m.a.center.y + m.b.center.y) + (n.a.center.y + n.b.center.y));
        for (const manifold of manifolds) {
          if (manifold.isTrigger) continue;
          for (const [sleeper, mover] of [[manifold.a, manifold.b], [manifold.b, manifold.a]]) {
            if (sleeper.sleeping && sleeper.rigidbody) {
              if ((mover.is_dynamic && !mover.sleeping) || mover.is_kinematic) {
                sleeper.sleeping = false;
                sleeper.rigidbody.sleeping = false;
                sleeper.rigidbody._sleep_time = 0;
              }
            }
          }
          const key = this._pairKey(manifold.a, manifold.b);
          const applyImpulse = !solved.has(key);
          solved.add(key);
          resolveManifold(manifold, applyImpulse);
        }
      }
      for (let pass = 0; pass < this.positionIterations; pass += 1) {
        let corrected = false;
        for (const [a, b] of candidatePairs) {
          const manifold = collide(a, b);
          if (manifold && !manifold.isTrigger) {
            resolveManifold(manifold, false);
            corrected = true;
          }
        }
        if (!corrected) break;
      }
      this._writeback(proxies);
      for (const [key, manifold] of contacts) touched.set(key, manifold);
    }

    this._emitEvents(Array.from(touched.values()));
    this._updateSleep(proxies, dt);
    this.lastStepMs = performance.now() - started;
    return this.events;
  }

  _writeback(proxies) {
    for (const proxy of proxies) {
      if (!proxy.is_dynamic || proxy.sleeping) continue;
      proxy.collider.transform.worldPosition = proxy.center;
      proxy.collider.transform.worldRotation = proxy.angle;
      if (proxy.rigidbody) {
        proxy.rigidbody.velocity = proxy.velocity;
        proxy.rigidbody.angular_velocity = proxy.angular_velocity;
      }
    }
  }

  _updateSleep(proxies, dt) {
    for (const proxy of proxies) {
      if (!proxy.is_dynamic) continue;
      const body = proxy.rigidbody;
      if (!body || body.sleeping) continue;
      const speed = proxy.velocity.length();
      if (speed < 0.12 && Math.abs(proxy.angular_velocity) < 3 && body.grounded) {
        body._sleep_time += dt;
        if (body._sleep_time > 0.8) {
          body.sleeping = true;
          proxy.velocity = new Vec2();
          proxy.angular_velocity = 0;
          body.velocity = new Vec2();
          body.angular_velocity = 0;
        }
      } else {
        body._sleep_time = 0;
      }
    }
  }

  // Physics is 2D, so a pair that does not overlap in depth is not an overlap
  // at all: it never reaches the solver, for solids or for triggers.
  _depthOverlap(a, b) {
    const depthA = Number(a.collider.depth) || 0;
    const depthB = Number(b.collider.depth) || 0;
    if (depthA <= 0 || depthB <= 0) return true;
    const gap = a.obj.transform.worldZ - b.obj.transform.worldZ;
    return Math.abs(gap) <= (depthA + depthB) * 0.5;
  }

  _emitEvents(manifolds) {
    const current = new Map();
    for (const manifold of manifolds) {
      if (manifold.isTrigger && !this._depthOverlap(manifold.a, manifold.b)) continue;
      current.set(this._pairKey(manifold.a, manifold.b), manifold);
    }
    const previous = this._contacts;
    for (const [key, manifold] of current) {
      const { a, b } = manifold;
      const kind = manifold.isTrigger ? "trigger" : "collision";
      this.events.push([`${kind}_${previous.has(key) ? "stay" : "enter"}`, a.obj, b.obj, manifold.normal, manifold.point]);
      if (!manifold.isTrigger) {
        if (a.is_dynamic && a.rigidbody && manifold.normal.y > 0.55) a.rigidbody.grounded = true;
        if (b.is_dynamic && b.rigidbody && manifold.normal.y < -0.55) b.rigidbody.grounded = true;
      }
    }
    for (const [key, [objA, objB, , isTrigger]] of previous) {
      if (current.has(key)) continue;
      const kind = isTrigger ? "trigger" : "collision";
      this.events.push([`${kind}_exit`, objA, objB, new Vec2(), new Vec2()]);
    }
    this._contacts = new Map();
    for (const [key, manifold] of current) {
      this._contacts.set(key, [manifold.a.obj, manifold.b.obj, manifold.normal, manifold.isTrigger]);
    }
  }

  raycast(origin, direction, maxDistance = 1000, includeTriggers = false, ignore = null) {
    const dir = direction.normalized();
    if (dir.lengthSquared() <= EPSILON) return null;
    let best = null;
    for (const proxy of this.collect()) {
      if (proxy.obj === ignore) continue;
      if (proxy.trigger && !includeTriggers) continue;
      let distance = null;
      if (proxy.shape === "circle") {
        const oc = origin.sub(proxy.center);
        const b = oc.dot(dir);
        const c = oc.lengthSquared() - proxy.radius * proxy.radius;
        const discriminant = b * b - c;
        if (discriminant >= 0) {
          const root = Math.sqrt(discriminant);
          if (-b - root >= 0) distance = -b - root;
          else if (-b + root >= 0) distance = -b + root;
        }
      } else {
        const localOrigin = origin.sub(proxy.center).rotated(-proxy.angle);
        const localDir = dir.rotated(-proxy.angle);
        let tmin = -Infinity;
        let tmax = Infinity;
        for (const [originAxis, dirAxis, halfAxis] of [
          [localOrigin.x, localDir.x, proxy.half.x],
          [localOrigin.y, localDir.y, proxy.half.y],
        ]) {
          if (Math.abs(dirAxis) < 1e-9) {
            if (Math.abs(originAxis) > halfAxis) { tmin = Infinity; break; }
            continue;
          }
          let t1 = (-halfAxis - originAxis) / dirAxis;
          let t2 = (halfAxis - originAxis) / dirAxis;
          if (t1 > t2) [t1, t2] = [t2, t1];
          tmin = Math.max(tmin, t1);
          tmax = Math.min(tmax, t2);
        }
        if (tmax >= 0 && tmin <= tmax) distance = tmin >= 0 ? tmin : tmax;
      }
      if (distance === null || distance < 0 || distance > maxDistance) continue;
      if (!best || distance < best.distance) {
        best = {
          gameObject: proxy.obj,
          collider: proxy.collider,
          point: origin.add(dir.scale(distance)),
          distance,
        };
      }
    }
    return best;
  }

  colliderAt(point) {
    for (const proxy of this.collect()) {
      if (proxy.shape === "circle") {
        if (point.distanceTo(proxy.center) <= proxy.radius) return proxy.obj;
      } else {
        const local = point.sub(proxy.center).rotated(-proxy.angle);
        if (Math.abs(local.x) <= proxy.half.x && Math.abs(local.y) <= proxy.half.y) return proxy.obj;
      }
    }
    return null;
  }
}

registerComponent("BoxCollider", BoxCollider);
registerComponent("CircleCollider", CircleCollider);
registerComponent("RigidBody", RigidBody);
