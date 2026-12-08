// Perspective projection and the 3D renderer, ported from pebble/render3d.py.
//
// Meshes are flat-shaded polygons with near-plane clipping, sprites are cards
// that skew in perspective (or billboards that face the camera), and the
// directional light and soft contact shadow match the desktop look.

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

// -- helpers ----------------------------------------------------------------

function turner(yaw) {
  const radians = degToRad(yaw);
  const cos = Math.cos(radians);
  const sin = Math.sin(radians);
  return (x, y, z) => new Vec3(x * cos + z * sin, y, -x * sin + z * cos);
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
  }

  begin(ctx, viewport, camera, clear = true) {
    this.ctx = ctx;
    this.viewport = [Number(viewport[0]), Number(viewport[1])];
    this.camera = camera;
    this.drawCalls = 0;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    if (clear) {
      ctx.fillStyle = camera.background.css();
      ctx.fillRect(0, 0, this.viewport[0], this.viewport[1]);
    }
  }

  end() {
    if (this.ctx) this.ctx.restore();
    this.ctx = null;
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
    const orthographic = camera.projection === "orthographic";
    return clipped.map(([x, y, depth]) => [
      orthographic ? camera.center.x + x * camera.orthoScale : camera.center.x + (x / depth) * camera.focal,
      orthographic ? camera.center.y - y * camera.orthoScale : camera.center.y - (y / depth) * camera.focal,
    ]);
  }

  _fillPolygon(screen, color, { outline = false, outlineColor = null, alpha = 1 } = {}) {
    const ctx = this.ctx;
    if (!ctx || screen.length < 3) return false;
    ctx.beginPath();
    ctx.moveTo(screen[0][0], screen[0][1]);
    for (let index = 1; index < screen.length; index += 1) ctx.lineTo(screen[index][0], screen[index][1]);
    ctx.closePath();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color.css();
    ctx.fill();
    if (outline) {
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = (outlineColor || color).css();
      ctx.lineWidth = 1.1;
      ctx.lineJoin = "round";
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    this.drawCalls += 1;
    return true;
  }

  // -- meshes ---------------------------------------------------------------
  meshSpace(comp) {
    const transform = comp.transform;
    const scale = transform.worldScale;
    const halfW = Math.max(0.005, Math.abs(comp.size.x * scale.x) * 0.5);
    const halfH = Math.max(0.005, Math.abs(comp.size.y * scale.y) * 0.5);
    const halfD = Math.max(0.005, Math.abs(Number(comp.depth) || 1)) * 0.5;
    const turn = turner(comp.yaw);
    const matrix = transform.worldMatrix();
    const baseZ = transform.worldZ;
    const place = (x, y, z) => {
      const [a, b, c, d, tx, ty] = matrix;
      return new Vec3(a * x + b * y + tx, c * x + d * y + ty, baseZ + z);
    };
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

  meshFaces(comp) {
    const space = this.meshSpace(comp);
    if (comp.mesh === "cylinder") return this.cylinderFaces(comp, space);
    if (comp.mesh === "wedge") return this.wedgeFaces(space);
    const { turn, place, halfW, halfH, halfD } = space;
    if (comp.mesh === "floor") {
      const corners = [
        turn(-halfW, 0, -halfD), turn(halfW, 0, -halfD),
        turn(halfW, 0, halfD), turn(-halfW, 0, halfD),
      ];
      return [[new Vec3(0, -1, 0), corners.map((corner) => place(...corner))]];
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
    const space = this.meshSpace(comp);
    const { turn, place, halfW, halfH, halfD } = space;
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
    const screen = this.projectPolygon(points);
    if (!screen || screen.length < 3) return;
    const strength = clamp(Number(comp.shadow_strength ?? 0.45), 0, 1);
    const alpha = strength * comp.color.a;
    if (alpha <= 0.01) return;
    const xs = screen.map((point) => point[0]);
    const ys = screen.map((point) => point[1]);
    const spanX = Math.max(...xs) - Math.min(...xs);
    const spanY = Math.max(...ys) - Math.min(...ys);
    if (spanX < 1 && spanY < 1) return;
    const ctx = this.ctx;
    const centerX = (Math.min(...xs) + Math.max(...xs)) / 2;
    const centerY = (Math.min(...ys) + Math.max(...ys)) / 2;
    const radius = Math.max(2, Math.hypot(spanX, spanY) * 0.55);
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
  }

  drawMeshComponent(comp) {
    if (!this.ctx || !comp.visible) return;
    const shadow = this.shadowPolygon(comp);
    if (shadow) this.drawShadow(comp, shadow);
    const eye = this.camera.eye;
    const visible = [];
    for (const [normal, corners] of this.meshFaces(comp)) {
      const center = corners.reduce((sum, point) => sum.add(point), new Vec3()).scale(1 / corners.length);
      const toFace = center.sub(eye);
      if (normal.dot(toFace) >= -1e-4) continue;
      visible.push([toFace.length(), normal, corners]);
    }
    visible.sort((a, b) => b[0] - a[0]);
    const edge = new Color(0.04, 0.05, 0.08, comp.color.a);
    for (const [, normal, corners] of visible) {
      const screen = this.projectPolygon(corners);
      if (!screen) continue;
      const color = comp.shaded ? this.light.shade(comp.color, normal) : comp.color;
      this._fillPolygon(screen, color, {
        outline: comp.outline,
        outlineColor: color.lerp(edge, 0.55),
        alpha: comp.color.a,
      });
    }
  }

  // -- cards ----------------------------------------------------------------
  projectedQuad(points) {
    const screen = points.map((point) => this.camera.project(point));
    if (screen.some((point) => point === null)) return null;
    return screen;
  }

  drawQuad(corners, width, height, paint) {
    const screen = this.projectedQuad(corners);
    if (!screen) return false;
    const [tl, tr, , bl] = screen;
    const ctx = this.ctx;
    const edgeX = Math.hypot(tr[0] - tl[0], tr[1] - tl[1]);
    const edgeY = Math.hypot(bl[0] - tl[0], bl[1] - tl[1]);
    if (edgeX < 0.01 || edgeY < 0.01) return false;
    ctx.save();
    ctx.transform(
      (tr[0] - tl[0]) / width, (tr[1] - tl[1]) / width,
      (bl[0] - tl[0]) / height, (bl[1] - tl[1]) / height,
      tl[0], tl[1],
    );
    paint(ctx, width, height);
    ctx.restore();
    this.drawCalls += 1;
    return true;
  }

  drawSpriteComponent(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.sprite);
    if (!image) return;
    const size = comp.worldSize(assets);
    const transform = comp.transform;
    const matrix = transform.worldMatrix();
    const worldZ = transform.worldZ;
    const flipX = comp.flip_x;
    const halfW = size.x / 2;
    const halfH = size.y / 2;
    const localToWorld = (x, y) => {
      const [a, b, c, d, tx, ty] = matrix;
      return new Vec3(a * x + b * y + tx, c * x + d * y + ty, worldZ);
    };

    let corners;
    if (comp.billboard) {
      const right = this.camera.right.scale(halfW);
      const up = this.camera.up.scale(-halfH);
      const center = localToWorld(0, 0);
      corners = [
        center.sub(right).sub(up), center.add(right).sub(up),
        center.add(right).add(up), center.sub(right).add(up),
      ];
    } else {
      const left = -halfW * comp.pivot.x * 2;
      const top = -halfH * comp.pivot.y * 2;
      corners = [
        localToWorld(left, top),
        localToWorld(left + halfW * 2, top),
        localToWorld(left + halfW * 2, top + halfH * 2),
        localToWorld(left, top + halfH * 2),
      ];
    }

    const draw = (ctx, width, height) => {
      ctx.save();
      if (flipX) {
        ctx.translate(width, 0);
        ctx.scale(-1, 1);
      }
      ctx.drawImage(image, 0, 0, image.width, image.height, 0, 0, width, height);
      if (comp.color.r < 0.999 || comp.color.g < 0.999 || comp.color.b < 0.999) {
        ctx.globalCompositeOperation = "multiply";
        ctx.fillStyle = `rgb(${Math.round(comp.color.r * 255)}, ${Math.round(comp.color.g * 255)}, ${Math.round(comp.color.b * 255)})`;
        ctx.fillRect(0, 0, width, height);
        ctx.globalCompositeOperation = "source-over";
      }
      ctx.restore();
    };
    this.drawQuad(corners, size.x || 0.01, size.y || 0.01, draw);
  }

  drawParticles(comp, assets) {
    if (!assets || !comp.particles.length) return;
    const image = assets.texture(comp.texture);
    if (!image) return;
    const matrix = comp.transform.worldMatrix();
    const baseZ = comp.transform.worldZ;
    for (const particle of comp.particles) {
      const color = comp.particleColor(particle);
      const size = comp.particleSize(particle) / 100;
      if (size <= 0.0005) continue;
      let center;
      if (comp.local_space) {
        const [a, b, c, d, tx, ty] = matrix;
        center = new Vec3(
          a * particle.position.x + b * particle.position.y + tx,
          c * particle.position.x + d * particle.position.y + ty,
          baseZ,
        );
      } else {
        const world = particle.position;
        center = new Vec3(world.x, world.y, comp.transform.worldZ);
      }
      const right = this.camera.right.scale(size / 2);
      const up = this.camera.up.scale(-size / 2);
      const corners = [
        center.sub(right).sub(up), center.add(right).sub(up),
        center.add(right).add(up), center.sub(right).add(up),
      ];
      const alpha = color.a;
      if (alpha <= 0.01) continue;
      this.drawQuad(corners, size, size, (ctx, width, height) => {
        ctx.globalAlpha = alpha;
        ctx.drawImage(image, 0, 0, image.width, image.height, 0, 0, width, height);
        ctx.globalAlpha = 1;
      });
    }
  }

  // -- shapes and text ------------------------------------------------------
  drawShapeComponent(comp) {
    if (!comp.visible || !this.ctx) return;
    const transform = comp.transform;
    const matrix = transform.worldMatrix();
    const z = transform.worldZ;
    const point = (x, y) => {
      const [a, b, c, d, tx, ty] = matrix;
      return new Vec3(a * x + b * y + tx, c * x + d * y + ty, z);
    };
    const color = comp.color;
    if (comp.shape === "circle") {
      const segments = 28;
      const corners = [];
      for (let index = 0; index < segments; index += 1) {
        const angle = (Math.PI * 2 * index) / segments;
        corners.push(point(Math.cos(angle) * comp.radius, Math.sin(angle) * comp.radius));
      }
      const screen = this.projectPolygon(corners);
      if (screen) this._fillPolygon(screen, color, { alpha: color.a });
      return;
    }
    if (comp.shape === "rectangle") {
      const half = new Vec2(comp.size.x / 2, comp.size.y / 2);
      const screen = this.projectPolygon([
        point(-half.x, -half.y), point(half.x, -half.y), point(half.x, half.y), point(-half.x, half.y),
      ]);
      if (screen) this._fillPolygon(screen, color, { alpha: color.a });
      return;
    }
    if (comp.shape === "line") {
      const screen = this.projectPolygon([point(-comp.size.x / 2, 0), point(comp.size.x / 2, 0), point(comp.size.x / 2, 0.001)]);
      if (screen) this._fillPolygon(screen, color, { alpha: color.a });
      return;
    }
    const screen = this.projectPolygon((comp.points || []).map((item) => point(item.x, item.y)));
    if (screen) this._fillPolygon(screen, color, { alpha: color.a });
  }

  drawTextComponent(comp) {
    if (!comp.visible || !this.ctx || !comp.text) return;
    const position = comp.transform.worldPosition;
    const z = comp.transform.worldZ;
    const projected = this.camera.project(new Vec3(position.x, position.y, z));
    if (!projected) return;
    const depth = projected[2];
    const ppu = this.camera.pixelsPerUnit(depth);
    const fontSize = Math.max(4, comp.size * (ppu / 100));
    const ctx = this.ctx;
    ctx.save();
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
  }

  drawTilemap(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.tileset);
    if (!image) return;
    const columns = Math.max(1, Math.floor(image.width / comp.tile_width));
    const rows = Math.max(1, Math.floor(image.height / comp.tile_height));
    const transform = comp.transform;
    const matrix = transform.worldMatrix();
    const z = transform.worldZ;
    const tileW = comp.tile_width / 100;
    const tileH = comp.tile_height / 100;
    const point = (x, y) => {
      const [a, b, c, d, tx, ty] = matrix;
      return new Vec3(a * x + b * y + tx, c * x + d * y + ty, z);
    };
    const ctx = this.ctx;
    for (let row = 0; row < comp.data.length; row += 1) {
      for (let column = 0; column < comp.data[row].length; column += 1) {
        const value = Number(comp.data[row][column]) || 0;
        if (value <= 0) continue;
        const index = value - 1;
        const sourceX = (index % columns) * comp.tile_width;
        const sourceY = Math.floor(index / columns) * comp.tile_height;
        if (sourceY >= image.height) continue;
        const corners = [
          point(column * tileW, row * tileH),
          point((column + 1) * tileW, row * tileH),
          point((column + 1) * tileW, (row + 1) * tileH),
          point(column * tileW, (row + 1) * tileH),
        ];
        this.drawQuad(corners, tileW || 0.01, tileH || 0.01, (context, width, height) => {
          context.drawImage(
            image, sourceX, sourceY, comp.tile_width, comp.tile_height,
            0, 0, width, height,
          );
        });
      }
    }
    void rows;
    void ctx;
  }
}
