// Perspective projection and the 3D renderer, ported from pebble/render3d.py.
//
// Every primitive is projected, tagged with its distance from the camera and
// queued; the queue is sorted far-to-near (inside each sorting layer) and
// painted at the end of the frame, so meshes and sprites occlude each other
// correctly.  Meshes are flat-shaded and back-face culled, sprites and shapes
// are camera-facing billboards, and the sky gradient, directional light and
// soft contact shadows match the desktop engine.

import { Vec2, Vec3, Color, clamp, degToRad, lerp } from "./math.js";

export class Camera3D {
  constructor({
    focus = { x: 0, y: 0, z: 0 },
    yaw = 0,
    pitch = 18,
    distance = 12,
    fov = 60,
    projection = "perspective",
    orthoHeight = 10,
    viewport = [1280, 720],
    background = Color.fromHex("#151a22"),
    near = 0.08,
    firstPerson = false,
    fogStart = 0,
    fogEnd = 0,
  } = {}) {
    this.focus = new Vec3(focus.x, focus.y, focus.z);
    this.yaw = Number(yaw) || 0;
    this.pitch = clamp(Number(pitch) || 0, -89, 89);
    this.distance = Math.max(0.05, Number(distance) || 12);
    this.fov = clamp(Number(fov) || 60, 5, 170);
    this.projection = projection === "orthographic" ? "orthographic" : "perspective";
    this.orthoHeight = Math.max(0.01, Number(orthoHeight) || 10);
    this.background = background;
    this.near = Math.max(1e-3, near);
    this.firstPerson = !!firstPerson;
    this.fogStart = Math.max(0, Number(fogStart) || 0);
    this.fogEnd = Math.max(0, Number(fogEnd) || 0);
    this.eye = new Vec3();
    this.forward = new Vec3(0, 0, 1);
    this.right = new Vec3(1, 0, 0);
    this.up = new Vec3(0, -1, 0);
    this.setViewport(viewport);
  }

  setViewport(viewport) {
    this.viewport = [Math.max(1, Number(viewport[0]) || 1), Math.max(1, Number(viewport[1]) || 1)];
    this.center = new Vec2(this.viewport[0] / 2, this.viewport[1] / 2);
    this._updateLens();
    this._rebuild();
  }

  _updateLens() {
    this.focal = (this.viewport[1] / 2) / Math.tan(degToRad(this.fov) / 2);
    this.orthoScale = this.viewport[1] / this.orthoHeight;
  }

  _rebuild() {
    const yaw = degToRad(this.yaw);
    const pitch = degToRad(this.pitch);
    const back = new Vec3(
      -Math.sin(yaw) * Math.cos(pitch),
      -Math.sin(pitch),
      -Math.cos(yaw) * Math.cos(pitch),
    );
    if (this.firstPerson) {
      this.eye = this.focus.copy();
      this.forward = back.scale(-1).normalized();
    } else {
      this.eye = this.focus.add(back.scale(this.distance));
      this.forward = this.focus.sub(this.eye).normalized();
    }
    let right = this.forward.cross(new Vec3(0, -1, 0));
    if (right.length() < 1e-6) right = new Vec3(1, 0, 0);
    this.right = right.normalized();
    this.up = this.right.cross(this.forward).normalized();
  }

  withViewport(viewport, background = null) {
    return new Camera3D({
      focus: this.focus,
      yaw: this.yaw,
      pitch: this.pitch,
      distance: this.distance,
      fov: this.fov,
      projection: this.projection,
      orthoHeight: this.orthoHeight,
      viewport,
      background: background || this.background,
      near: this.near,
      firstPerson: this.firstPerson,
      fogStart: this.fogStart,
      fogEnd: this.fogEnd,
    });
  }

  project(point) {
    const delta = new Vec3(point.x, point.y, point.z).sub(this.eye);
    const depth = delta.dot(this.forward);
    if (depth <= this.near) return null;
    const x = delta.dot(this.right);
    const y = delta.dot(this.up);
    if (this.projection === "orthographic") {
      return [this.center.x + x * this.orthoScale, this.center.y - y * this.orthoScale, depth];
    }
    return [this.center.x + (x / depth) * this.focal, this.center.y - (y / depth) * this.focal, depth];
  }

  depthOf(point) {
    const result = this.project(point);
    return result ? result[2] : null;
  }

  pixelsPerUnit(depth) {
    if (this.projection === "orthographic") return this.orthoScale;
    return this.focal / Math.max(this.near, depth);
  }

  fogFactor(depth) {
    if (this.fogEnd <= this.fogStart) return 0;
    return clamp((depth - this.fogStart) / (this.fogEnd - this.fogStart), 0, 1) * 0.9;
  }

  screenToPlane(screen, planeZ = 0) {
    const dx = screen.x - this.center.x;
    const dy = screen.y - this.center.y;
    let direction;
    if (this.projection === "orthographic") {
      direction = this.forward;
    } else {
      direction = this.forward.scale(this.focal).add(this.right.scale(dx)).sub(this.up.scale(dy));
    }
    direction = direction.normalized();
    if (Math.abs(direction.z) < 1e-6) return null;
    const t = (planeZ - this.eye.z) / direction.z;
    if (t <= 0) return null;
    return this.eye.add(direction.scale(t));
  }
}

export class Light3D {
  constructor({
    yaw = -35,
    elevation = 52,
    color = Color.white(),
    intensity = 1,
    ambient = 0.42,
  } = {}) {
    this.yaw = Number(yaw) || 0;
    this.elevation = clamp(Number(elevation) || 0, -89, 89);
    this.color = color instanceof Color ? color : Color.fromHex(color);
    this.intensity = Math.max(0, Number(intensity) || 0);
    this.ambient = clamp(Number(ambient) || 0, 0, 1);
    this.direction = new Vec3(0, -1, 0);
    this.update();
  }

  update() {
    const yaw = degToRad(this.yaw);
    const lift = degToRad(this.elevation);
    this.direction = new Vec3(
      Math.cos(lift) * Math.sin(yaw),
      -Math.sin(lift),
      -Math.cos(lift) * Math.cos(yaw),
    ).normalized();
    return this;
  }

  factor(normal) {
    const lambert = Math.max(0, normal.normalized().dot(this.direction));
    return clamp(this.ambient + (1 - this.ambient) * lambert * this.intensity, 0, 1);
  }

  shade(color, normal) {
    const factor = this.factor(normal);
    return new Color(
      clamp(color.r * this.color.r * factor, 0, 1),
      clamp(color.g * this.color.g * factor, 0, 1),
      clamp(color.b * this.color.b * factor, 0, 1),
      color.a,
    );
  }
}

// Depth-sorted 3D pipeline: helpers plus the Renderer3D class.
// Replaces the old "draw each component as it comes" renderer.

function rotator(comp) {
  const yaw = (Number(comp.yaw) || 0) * (Math.PI / 180);
  const pitch = (Number(comp.pitch) || 0) * (Math.PI / 180);
  const roll = (Number(comp.roll) || 0) * (Math.PI / 180);
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const cr = Math.cos(roll);
  const sr = Math.sin(roll);
  return (x, y, z) => {
    if (roll) [x, y] = [x * cr - y * sr, x * sr + y * cr];
    if (pitch) [y, z] = [y * cp - z * sp, y * sp + z * cp];
    if (yaw) [x, z] = [x * cy + z * sy, -x * sy + z * cy];
    return new Vec3(x, y, z);
  };
}

function convexHull(points) {
  if (points.length <= 2) return points.slice();
  const sorted = points.slice().sort((a, b) => (a[0] === b[0] ? a[1] - b[1] : a[0] - b[0]));
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [];
  for (const point of sorted) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], point) <= 0) lower.pop();
    lower.push(point);
  }
  const upper = [];
  for (let index = sorted.length - 1; index >= 0; index -= 1) {
    const point = sorted[index];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], point) <= 0) upper.pop();
    upper.push(point);
  }
  lower.pop();
  upper.pop();
  return lower.concat(upper);
}

// -- renderer ---------------------------------------------------------------

export class Renderer3D {
  constructor(assets = null) {
    this.assets = assets;
    this.ctx = null;
    this.camera = new Camera3D();
    this.light = new Light3D();
    this.viewport = [1280, 720];
    this.drawCalls = 0;
    this._queue = [];
    this._sequence = 0;
  }

  begin(ctx, viewport, camera, clear = true) {
    this.ctx = ctx;
    this.viewport = [Math.max(1, Number(viewport[0]) || 1), Math.max(1, Number(viewport[1]) || 1)];
    this.camera = camera;
    this.drawCalls = 0;
    this._queue = [];
    this._sequence = 0;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    if (clear) this._paintSky();
  }

  end() {
    if (!this.ctx) return;
    this._queue.sort((a, b) => a.layer - b.layer || a.depth - b.depth || a.seq - b.seq);
    for (const item of this._queue) {
      try {
        item.draw(this.ctx);
      } catch (error) {
        // A single bad primitive must not take the whole frame down.
      }
    }
    this._queue = [];
    this.ctx.restore();
    this.ctx = null;
  }

  _paintSky() {
    const ctx = this.ctx;
    const base = this.camera.background;
    const width = this.viewport[0];
    const height = this.viewport[1];
    const top = `rgb(${Math.round(Math.min(1, base.r * 0.35) * 255)}, ${Math.round(Math.min(1, base.g * 0.42) * 255)}, ${Math.round(Math.min(1, base.b * 0.58) * 255)})`;
    const middle = base.css();
    const horizon = `rgb(${Math.round(Math.min(1, base.r * 1.45 + 0.03) * 255)}, ${Math.round(Math.min(1, base.g * 1.45 + 0.03) * 255)}, ${Math.round(Math.min(1, base.b * 1.35 + 0.04) * 255)})`;
    const gradient = ctx.createLinearGradient(0, 0, 0, height);
    gradient.addColorStop(0, top);
    gradient.addColorStop(0.62, middle);
    gradient.addColorStop(1, horizon);
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
  }

  _submit(depth, layer, draw) {
    // Sorting layers lead and distance breaks ties inside a layer.  Depth-first
    // ordering looks tempting, but a huge floor plane would then paint over
    // whatever stands further along it.
    this._queue.push({ layer: Math.round(layer) || 0, depth: -Number(depth || 0), seq: this._sequence, draw });
    this._sequence += 1;
  }

  depthOf(position) {
    return this.camera.depthOf(position);
  }

  // Project a world polygon, clipping it against the near plane.
  projectPolygon(points) {
    if (points.length < 3) return null;
    const camera = this.camera;
    const cameraSpace = points.map((point) => {
      const delta = new Vec3(point.x, point.y, point.z).sub(camera.eye);
      return [delta.dot(camera.right), delta.dot(camera.up), delta.dot(camera.forward)];
    });
    const clipped = [];
    for (let index = 0; index < cameraSpace.length; index += 1) {
      const current = cameraSpace[index];
      const previous = cameraSpace[(index + cameraSpace.length - 1) % cameraSpace.length];
      const currentIn = current[2] >= camera.near;
      const previousIn = previous[2] >= camera.near;
      if (currentIn !== previousIn) {
        const span = current[2] - previous[2];
        const t = Math.abs(span) < 1e-9 ? 0 : (camera.near - previous[2]) / span;
        clipped.push([
          previous[0] + (current[0] - previous[0]) * t,
          previous[1] + (current[1] - previous[1]) * t,
          camera.near,
        ]);
      }
      if (currentIn) clipped.push(current);
    }
    if (clipped.length < 3) return null;
    const depth = clipped.reduce((sum, point) => sum + point[2], 0) / clipped.length;
    const orthographic = camera.projection === "orthographic";
    const screen = clipped.map(([x, y, z]) => [
      orthographic ? camera.center.x + x * camera.orthoScale : camera.center.x + (x / z) * camera.focal,
      orthographic ? camera.center.y - y * camera.orthoScale : camera.center.y - (y / z) * camera.focal,
    ]);
    return { screen, depth };
  }

  _fogged(color, depth) {
    const amount = this.camera.fogFactor(depth);
    if (amount <= 0.001) return color;
    const base = this.camera.background;
    return color.lerp(new Color(base.r, base.g, base.b, color.a), amount);
  }

  _paintPolygon(screen, color, outline = null) {
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.moveTo(screen[0][0], screen[0][1]);
    for (let index = 1; index < screen.length; index += 1) ctx.lineTo(screen[index][0], screen[index][1]);
    ctx.closePath();
    ctx.fillStyle = color.css();
    ctx.strokeStyle = color.css();
    ctx.lineWidth = 0.9;
    ctx.lineJoin = "round";
    ctx.fill();
    ctx.stroke();
    if (outline) {
      ctx.strokeStyle = outline.css();
      ctx.lineWidth = 1.1;
      ctx.stroke();
    }
    this.drawCalls += 1;
  }

  // -- meshes ---------------------------------------------------------------
  meshSpace(comp) {
    const transform = comp.transform;
    const halfW = Math.max(0.005, Math.abs(comp.size.x) * 0.5);
    const halfH = Math.max(0.005, Math.abs(comp.size.y) * 0.5);
    const halfD = Math.max(0.005, Math.abs(Number(comp.depth) || 1)) * 0.5;
    const turn = rotator(comp);
    const matrix = transform.worldMatrix();
    const baseZ = transform.worldZ;
    const [a, b, c, d, tx, ty] = matrix;
    // A yawed mesh has to scale along all three of its own axes, or the width a
    // part scales up swaps places with a depth that never does and the model
    // changes shape as it turns.
    const scaleZ = 0.5 * (Math.hypot(a, c) + Math.hypot(b, d)) || 1;
    const place = (x, y, z) => new Vec3(a * x + b * y + tx, c * x + d * y + ty, baseZ + z * scaleZ);
    return { turn, place, halfW, halfH, halfD };
  }

  cylinderFaces(comp, space) {
    const { turn, place, halfW, halfH, halfD } = space;
    const segments = Math.max(3, Math.min(48, Number(comp.segments) || 16));
    const ring = [];
    for (let index = 0; index < segments; index += 1) {
      const angle = (Math.PI * 2 * index) / segments;
      ring.push([halfW * Math.cos(angle), halfD * Math.sin(angle)]);
    }
    const faces = [];
    for (let index = 0; index < segments; index += 1) {
      const [x0, z0] = ring[index];
      const [x1, z1] = ring[(index + 1) % segments];
      const angle = (Math.PI * 2 * (index + 0.5)) / segments;
      const normal = turn(Math.cos(angle) / halfW, 0, Math.sin(angle) / halfD).normalized();
      faces.push([normal, [
        place(...turn(x0, -halfH, z0)), place(...turn(x1, -halfH, z1)),
        place(...turn(x1, halfH, z1)), place(...turn(x0, halfH, z0)),
      ]]);
    }
    faces.push([turn(0, -1, 0), ring.map(([x, z]) => place(...turn(x, -halfH, z)))]);
    faces.push([turn(0, 1, 0), ring.slice().reverse().map(([x, z]) => place(...turn(x, halfH, z)))]);
    return faces;
  }

  wedgeFaces(space) {
    const { turn, place, halfW, halfH, halfD } = space;
    const length = Math.hypot(halfW, halfH) || 1;
    const slopeX = halfH / length;
    const slopeY = -halfW / length;
    return [
      [turn(0, 1, 0), [
        place(...turn(-halfW, halfH, -halfD)), place(...turn(halfW, halfH, -halfD)),
        place(...turn(halfW, halfH, halfD)), place(...turn(-halfW, halfH, halfD)),
      ]],
      [turn(-1, 0, 0), [
        place(...turn(-halfW, -halfH, halfD)), place(...turn(-halfW, -halfH, -halfD)),
        place(...turn(-halfW, halfH, -halfD)), place(...turn(-halfW, halfH, halfD)),
      ]],
      [turn(slopeX, slopeY, 0).normalized(), [
        place(...turn(-halfW, -halfH, -halfD)), place(...turn(-halfW, -halfH, halfD)),
        place(...turn(halfW, halfH, halfD)), place(...turn(halfW, halfH, -halfD)),
      ]],
      [turn(0, 0, -1), [
        place(...turn(-halfW, -halfH, -halfD)), place(...turn(-halfW, halfH, -halfD)),
        place(...turn(halfW, halfH, -halfD)),
      ]],
      [turn(0, 0, 1), [
        place(...turn(-halfW, -halfH, halfD)), place(...turn(halfW, halfH, halfD)),
        place(...turn(-halfW, halfH, halfD)),
      ]],
    ];
  }

  pyramidFaces(space) {
    const { turn, place, halfW, halfH, halfD } = space;
    const apex = place(...turn(0, -halfH, 0));
    const origin = place(...turn(0, 0, 0));
    const ring = [[-halfW, -halfD], [halfW, -halfD], [halfW, halfD], [-halfW, halfD]];
    const faces = [];
    for (let index = 0; index < 4; index += 1) {
      const [x0, z0] = ring[index];
      const [x1, z1] = ring[(index + 1) % 4];
      const p0 = place(...turn(x0, halfH, z0));
      const p1 = place(...turn(x1, halfH, z1));
      let normal = p1.sub(p0).cross(apex.sub(p0)).normalized();
      const center = new Vec3((p0.x + p1.x + apex.x) / 3, (p0.y + p1.y + apex.y) / 3, (p0.z + p1.z + apex.z) / 3);
      if (normal.dot(center.sub(origin)) < 0) normal = normal.scale(-1);
      faces.push([normal, [p0, p1, apex]]);
    }
    faces.push([turn(0, 1, 0).normalized(), ring.slice().reverse().map(([x, z]) => place(...turn(x, halfH, z)))]);
    return faces;
  }

  meshFaces(comp) {
    const space = this.meshSpace(comp);
    if (comp.mesh === "cylinder") return this.cylinderFaces(comp, space);
    if (comp.mesh === "wedge") return this.wedgeFaces(space);
    if (comp.mesh === "pyramid") return this.pyramidFaces(space);
    const { turn, place, halfW, halfH, halfD } = space;
    if (comp.mesh === "floor") {
      const corners = [
        turn(-halfW, 0, -halfD), turn(halfW, 0, -halfD),
        turn(halfW, 0, halfD), turn(-halfW, 0, halfD),
      ];
      return [[turn(0, -1, 0), corners.map((corner) => place(...corner))]];
    }
    const specs = [
      [[0, 0, -1], [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1]]],
      [[0, 0, 1], [[1, -1, 1], [-1, -1, 1], [-1, 1, 1], [1, 1, 1]]],
      [[-1, 0, 0], [[-1, -1, 1], [-1, -1, -1], [-1, 1, -1], [-1, 1, 1]]],
      [[1, 0, 0], [[1, -1, -1], [1, -1, 1], [1, 1, 1], [1, 1, -1]]],
      [[0, -1, 0], [[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1]]],
      [[0, 1, 0], [[-1, 1, 1], [1, 1, 1], [1, 1, -1], [-1, 1, -1]]],
    ];
    return specs.map(([normal, corners]) => [
      turn(...normal).normalized(),
      corners.map(([sx, sy, sz]) => place(...turn(sx * halfW, sy * halfH, sz * halfD))),
    ]);
  }

  shadowPolygon(comp) {
    if (comp.mesh === "floor" || !comp.shadow) return null;
    const { turn, place, halfW, halfH, halfD } = this.meshSpace(comp);
    const corners = [];
    for (const sx of [-1, 1]) {
      for (const sy of [-1, 1]) {
        for (const sz of [-1, 1]) corners.push(place(...turn(sx * halfW, sy * halfH, sz * halfD)));
      }
    }
    const baseY = Math.max(...corners.map((point) => point.y));
    const lift = this.light.direction;
    const flat = corners.map((point) => {
      const height = baseY - point.y;
      const scale = Math.min(height / Math.max(1e-3, Math.abs(lift.y)), height * 4);
      return [point.x - scale * lift.x, point.z - scale * lift.z];
    });
    const hull = convexHull(flat);
    if (hull.length < 3) return null;
    return hull.map(([x, z]) => new Vec3(x, baseY, z));
  }

  drawShadow(comp, points) {
    const projected = this.projectPolygon(points);
    if (!projected) return;
    const { screen, depth } = projected;
    const strength = clamp(Number(comp.shadow_strength ?? 0.45), 0, 1);
    const alpha = strength * comp.color.a;
    if (alpha <= 0.01) return;
    const xs = screen.map((point) => point[0]);
    const ys = screen.map((point) => point[1]);
    const spanX = Math.max(...xs) - Math.min(...xs);
    const spanY = Math.max(...ys) - Math.min(...ys);
    if (spanX < 1 && spanY < 1) return;
    const centerX = (Math.min(...xs) + Math.max(...xs)) / 2;
    const centerY = (Math.min(...ys) + Math.max(...ys)) / 2;
    const radius = Math.max(2, Math.hypot(spanX, spanY) * 0.55);
    this._submit(depth * 0.999, comp.sorting_layer || 0, (ctx) => {
      const gradient = ctx.createRadialGradient(centerX, centerY, 0, centerX, centerY, radius);
      gradient.addColorStop(0, `rgba(5, 8, 15, ${alpha})`);
      gradient.addColorStop(0.6, `rgba(5, 8, 15, ${alpha * 0.55})`);
      gradient.addColorStop(1, "rgba(5, 8, 15, 0)");
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(screen[0][0], screen[0][1]);
      for (let index = 1; index < screen.length; index += 1) ctx.lineTo(screen[index][0], screen[index][1]);
      ctx.closePath();
      ctx.fillStyle = gradient;
      ctx.fill();
      ctx.restore();
      this.drawCalls += 1;
    });
  }

  drawMeshComponent(comp) {
    if (!comp.visible) return;
    const shadow = this.shadowPolygon(comp);
    if (shadow) this.drawShadow(comp, shadow);
    const eye = this.camera.eye;
    const layer = comp.sorting_layer || 0;
    const edge = new Color(0.04, 0.05, 0.08, comp.color.a);
    for (const [normal, corners] of this.meshFaces(comp)) {
      const center = corners.reduce((sum, point) => sum.add(point), new Vec3()).scale(1 / corners.length);
      const toFace = center.sub(eye);
      if (normal.dot(toFace) >= -1e-4) continue;
      const chunks = comp.mesh === "floor" ? this.splitQuad(corners) : [corners];
      for (const chunk of chunks) {
        const projected = this.projectPolygon(chunk);
        if (!projected) continue;
        const shaded = comp.shaded ? this.light.shade(comp.color, normal) : comp.color;
        const color = this._fogged(shaded, projected.depth);
        const outline = comp.outline ? color.lerp(edge, 0.55) : null;
        this._submit(projected.depth, layer, () => this._paintPolygon(projected.screen, color, outline));
      }
    }
  }

  // Slice a floor quad into a grid of smaller quads, in world space, so each
  // cell sorts by its own distance instead of the whole plane's centre.
  splitQuad(corners, cell = 6) {
    const [p0, p1, p2, p3] = corners;
    let across = Math.ceil(Math.hypot(p1.x - p0.x, p1.y - p0.y, p1.z - p0.z) / cell);
    let along = Math.ceil(Math.hypot(p3.x - p0.x, p3.y - p0.y, p3.z - p0.z) / cell);
    if (across <= 1 && along <= 1) return [corners];
    across = Math.max(1, Math.min(16, across));
    along = Math.max(1, Math.min(16, along));
    const at = (u, v) => {
      const near = p0.add(p1.sub(p0).scale(u));
      const far = p3.add(p2.sub(p3).scale(u));
      return near.add(far.sub(near).scale(v));
    };
    const cells = [];
    for (let i = 0; i < across; i += 1) {
      const u0 = i / across;
      const u1 = (i + 1) / across;
      for (let j = 0; j < along; j += 1) {
        const v0 = j / along;
        const v1 = (j + 1) / along;
        cells.push([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)]);
      }
    }
    return cells;
  }

  // -- billboards ----------------------------------------------------------
  billboardAxes(rotation) {
    const camera = this.camera;
    const radians = (Number(rotation) || 0) * (Math.PI / 180);
    const cos = Math.cos(radians);
    const sin = Math.sin(radians);
    return [
      camera.right.scale(cos).sub(camera.up.scale(sin)),
      camera.right.scale(-sin).sub(camera.up.scale(cos)),
    ];
  }

  billboardQuad(position, size, rotation, pivot) {
    const [axisX, axisY] = this.billboardAxes(rotation);
    const left = -size.x * pivot.x;
    const top = -size.y * pivot.y;
    const local = [[left, top], [left + size.x, top], [left + size.x, top + size.y], [left, top + size.y]];
    const corners = [];
    for (const [x, y] of local) {
      const world = position.add(axisX.scale(x)).add(axisY.scale(y));
      const projected = this.camera.project(world);
      if (!projected) return null;
      corners.push([projected[0], projected[1]]);
    }
    return corners;
  }

  _queueTexture(depth, layer, image, corners, color, opacity, flipX, flipY, smoothing, fog = 0) {
    const width = Math.max(1, image.width);
    const height = Math.max(1, image.height);
    const [tl, tr, , bl] = corners;
    const edgeX = Math.hypot(tr[0] - tl[0], tr[1] - tl[1]);
    const edgeY = Math.hypot(bl[0] - tl[0], bl[1] - tl[1]);
    if (edgeX < 0.01 || edgeY < 0.01) return;
    this._submit(depth, layer, (ctx) => {
      ctx.save();
      ctx.imageSmoothingEnabled = !!smoothing;
      ctx.transform(
        (tr[0] - tl[0]) / width, (tr[1] - tl[1]) / width,
        (bl[0] - tl[0]) / height, (bl[1] - tl[1]) / height,
        tl[0], tl[1],
      );
      ctx.globalAlpha = clamp((color ? color.a : 1) * opacity, 0, 1);
      if (flipX || flipY) {
        ctx.translate(flipX ? width : 0, flipY ? height : 0);
        ctx.scale(flipX ? -1 : 1, flipY ? -1 : 1);
      }
      ctx.drawImage(image, 0, 0, width, height);
      ctx.globalAlpha = 1;
      if (color && (color.r < 0.999 || color.g < 0.999 || color.b < 0.999)) {
        ctx.globalCompositeOperation = "multiply";
        ctx.fillStyle = `rgb(${Math.round(color.r * 255)}, ${Math.round(color.g * 255)}, ${Math.round(color.b * 255)})`;
        ctx.fillRect(0, 0, width, height);
        ctx.globalCompositeOperation = "source-over";
      }
      if (fog > 0.01) {
        const base = this.camera.background;
        ctx.fillStyle = `rgba(${Math.round(base.r * 255)}, ${Math.round(base.g * 255)}, ${Math.round(base.b * 255)}, ${fog})`;
        ctx.fillRect(0, 0, width, height);
      }
      ctx.restore();
      this.drawCalls += 1;
    });
  }

  drawSpriteComponent(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.sprite);
    if (!image) return;
    const size = comp.worldSize(assets);
    const transform = comp.transform;
    const world = transform.worldPosition;
    const scale = transform.worldScale;
    const position = new Vec3(world.x, world.y, transform.worldZ);
    const corners = this.billboardQuad(
      position,
      new Vec2(size.x * Math.abs(scale.x), size.y * Math.abs(scale.y)),
      transform.worldRotation,
      comp.pivot,
    );
    if (!corners) return;
    const projected = this.camera.project(position);
    const depth = projected ? projected[2] : 1;
    this._queueTexture(
      depth, comp.sorting_layer || 0, image, corners,
      comp.color, 1, comp.flip_x, comp.flip_y, !comp.pixel_art,
      this.camera.fogFactor(depth),
    );
  }

  drawParticles(comp, assets) {
    if (!assets || !comp.particles.length) return;
    const image = assets.texture(comp.texture);
    const matrix = comp.transform.worldMatrix();
    const baseZ = comp.transform.worldZ;
    const layer = comp.sorting_layer || 0;
    for (const particle of comp.particles) {
      const color = comp.particleColor(particle);
      const size = comp.particleSize(particle) / 100;
      if (size <= 0.0005 || color.a <= 0.01) continue;
      let center;
      if (comp.local_space) {
        const [a, b, c, d, tx, ty] = matrix;
        center = new Vec3(
          a * particle.position.x + b * particle.position.y + tx,
          c * particle.position.x + d * particle.position.y + ty,
          baseZ,
        );
      } else {
        center = new Vec3(particle.position.x, particle.position.y, baseZ);
      }
      const projected = this.camera.project(center);
      if (!projected) continue;
      const corners = this.billboardQuad(center, new Vec2(size, size), particle.rotation, new Vec2(0.5, 0.5));
      if (!corners) continue;
      if (image) {
        this._queueTexture(projected[2], layer, image, corners, color, 1, false, false, false,
          this.camera.fogFactor(projected[2]));
      } else {
        const radius = (size * 0.5 * this.camera.pixelsPerUnit(projected[2]));
        if (radius < 0.4) continue;
        this._submit(projected[2], layer, (ctx) => {
          ctx.save();
          ctx.globalAlpha = color.a;
          ctx.fillStyle = color.css();
          ctx.beginPath();
          ctx.arc(projected[0], projected[1], radius, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
          this.drawCalls += 1;
        });
      }
    }
  }

  // -- shapes and text ------------------------------------------------------
  drawShapeComponent(comp) {
    if (!comp.visible || !this.ctx) return;
    const transform = comp.transform;
    const world = transform.worldPosition;
    const scale = transform.worldScale;
    const center = new Vec3(world.x, world.y, transform.worldZ);
    const projected = this.camera.project(center);
    if (!projected) return;
    const depth = projected[2];
    const [axisX, axisY] = this.billboardAxes(transform.worldRotation);
    const point = (x, y) => center.add(axisX.scale(x * Math.abs(scale.x))).add(axisY.scale(y * Math.abs(scale.y)));
    const layer = comp.sorting_layer || 0;
    const color = comp.color;

    if (comp.shape === "circle") {
      const radius = Math.abs(comp.radius);
      const segments = 30;
      const corners = [];
      for (let index = 0; index < segments; index += 1) {
        const angle = (Math.PI * 2 * index) / segments;
        corners.push(point(Math.cos(angle) * radius, Math.sin(angle) * radius));
      }
      const poly = this.projectPolygon(corners);
      if (poly) this._submit(poly.depth, layer, () => this._paintPolygon(poly.screen, color));
      return;
    }
    if (comp.shape === "line") {
      const start = this.camera.project(point(-comp.size.x / 2, 0));
      const end = this.camera.project(point(comp.size.x / 2, 0));
      if (!start || !end) return;
      this._submit(depth, layer, (ctx) => {
        ctx.save();
        ctx.strokeStyle = color.css();
        ctx.lineWidth = Math.max(1, comp.line_width * 0.5);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(start[0], start[1]);
        ctx.lineTo(end[0], end[1]);
        ctx.stroke();
        ctx.restore();
        this.drawCalls += 1;
      });
      return;
    }
    const corners = comp.shape === "rectangle"
      ? [
        point(-comp.size.x / 2, -comp.size.y / 2), point(comp.size.x / 2, -comp.size.y / 2),
        point(comp.size.x / 2, comp.size.y / 2), point(-comp.size.x / 2, comp.size.y / 2),
      ]
      : (comp.points || []).map((item) => point(item.x, item.y));
    const poly = this.projectPolygon(corners);
    if (!poly) return;
    this._submit(poly.depth, layer, (ctx) => {
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(poly.screen[0][0], poly.screen[0][1]);
      for (let index = 1; index < poly.screen.length; index += 1) ctx.lineTo(poly.screen[index][0], poly.screen[index][1]);
      ctx.closePath();
      if (comp.filled) {
        ctx.fillStyle = color.css();
        ctx.fill();
      } else {
        ctx.strokeStyle = color.css();
        ctx.lineWidth = Math.max(1, comp.line_width * 0.5);
        ctx.lineJoin = "round";
        ctx.stroke();
      }
      ctx.restore();
      this.drawCalls += 1;
    });
  }

  drawTextComponent(comp) {
    if (!comp.visible || !comp.text) return;
    const position = comp.transform.worldPosition;
    const z = comp.transform.worldZ;
    const projected = this.camera.project(new Vec3(position.x, position.y, z));
    if (!projected) return;
    const depth = projected[2];
    const ppu = this.camera.pixelsPerUnit(depth);
    this._submit(depth, comp.sorting_layer || 0, (ctx) => {
      ctx.save();
      const fontSize = Math.max(4, comp.size * (ppu / 100));
      ctx.font = `${comp.italic ? "italic " : ""}${comp.bold ? "bold " : ""}${fontSize}px ${comp.font || '"Segoe UI", system-ui, sans-serif'}`;
      ctx.fillStyle = comp.color.css();
      ctx.textAlign = comp.align === "center" ? "center" : comp.align === "right" ? "right" : "left";
      ctx.textBaseline = "middle";
      const lines = String(comp.text).split("\n");
      lines.forEach((line, index) => {
        ctx.fillText(line, projected[0], projected[1] + (index - (lines.length - 1) / 2) * fontSize * comp.line_spacing);
      });
      ctx.restore();
      this.drawCalls += 1;
    });
  }

  drawTilemap(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.tileset);
    if (!image) return;
    const columns = Math.max(1, Math.floor(image.width / comp.tile_width));
    const transform = comp.transform;
    const matrix = transform.worldMatrix();
    const z = transform.worldZ;
    const point = (x, y) => {
      const [a, b, c, d, tx, ty] = matrix;
      return new Vec3(a * x + b * y + tx, c * x + d * y + ty, z);
    };
    const widthUnits = comp.data[0].length * comp.tile_width / 100;
    const heightUnits = comp.data.length * comp.tile_height / 100;
    const corners = [
      point(0, 0), point(widthUnits, 0),
      point(widthUnits, heightUnits), point(0, heightUnits),
    ];
    const screen = [];
    let depth = 0;
    for (const corner of corners) {
      const projected = this.camera.project(corner);
      if (!projected) return;
      screen.push([projected[0], projected[1]]);
      depth += projected[2];
    }
    depth /= corners.length;
    const [tl, tr, , bl] = screen;
    const scaleX = Math.abs(tr[0] - tl[0]) + Math.abs(bl[0] - tl[0]) > 0.01;
    const scaleY = Math.abs(tr[1] - tl[1]) + Math.abs(bl[1] - tl[1]) > 0.01;
    if (!scaleX || !scaleY) return;
    this._submit(depth, comp.sorting_layer || 0, (ctx) => {
      ctx.save();
      const gridW = widthUnits * 100;
      const gridH = heightUnits * 100;
      ctx.transform(
        (tr[0] - tl[0]) / gridW, (tr[1] - tl[1]) / gridW,
        (bl[0] - tl[0]) / gridH, (bl[1] - tl[1]) / gridH,
        tl[0], tl[1],
      );
      ctx.imageSmoothingEnabled = !comp.pixel_art;
      ctx.globalAlpha = clamp(comp.color.a, 0, 1);
      for (let row = 0; row < comp.data.length; row += 1) {
        for (let column = 0; column < comp.data[row].length; column += 1) {
          const value = Number(comp.data[row][column]) || 0;
          if (value <= 0) continue;
          const index = value - 1;
          const sourceX = (index % columns) * comp.tile_width;
          const sourceY = Math.floor(index / columns) * comp.tile_height;
          if (sourceY >= image.height) continue;
          ctx.drawImage(
            image, sourceX, sourceY, comp.tile_width, comp.tile_height,
            column * comp.tile_width, row * comp.tile_height,
            comp.tile_width, comp.tile_height,
          );
          this.drawCalls += 1;
        }
      }
      ctx.restore();
    });
  }
}
