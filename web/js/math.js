// Pebble math: the browser port of pebble/math2d.py.
//
// Conventions match the desktop engine exactly: +X is right, +Y is down, and
// a positive rotation turns clockwise on screen.  100 pixels = 1 world unit.

export const PIXELS_PER_UNIT = 100;
export const TAU = Math.PI * 2;

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
export const lerp = (a, b, t) => a + (b - a) * t;
export const degToRad = (degrees) => (degrees * Math.PI) / 180;
export const radToDeg = (radians) => (radians * 180) / Math.PI;
export const randRange = (low, high) => low + Math.random() * (high - low);
export const randInt = (low, high) => Math.floor(randRange(low, high + 1));

export class Vec2 {
  constructor(x = 0, y = 0) {
    this.x = Number(x) || 0;
    this.y = Number(y) || 0;
  }

  static zero() {
    return new Vec2(0, 0);
  }

  static fromAngle(degrees, length = 1) {
    const radians = degToRad(degrees);
    return new Vec2(Math.cos(radians) * length, Math.sin(radians) * length);
  }

  copy() {
    return new Vec2(this.x, this.y);
  }

  set(x, y) {
    this.x = Number(x) || 0;
    this.y = Number(y) || 0;
    return this;
  }

  add(other) {
    return new Vec2(this.x + other.x, this.y + other.y);
  }

  sub(other) {
    return new Vec2(this.x - other.x, this.y - other.y);
  }

  mul(other) {
    return new Vec2(this.x * other.x, this.y * other.y);
  }

  scale(factor) {
    return new Vec2(this.x * factor, this.y * factor);
  }

  div(factor) {
    return Math.abs(factor) < 1e-12 ? new Vec2() : new Vec2(this.x / factor, this.y / factor);
  }

  negated() {
    return new Vec2(-this.x, -this.y);
  }

  dot(other) {
    return this.x * other.x + this.y * other.y;
  }

  cross(other) {
    return this.x * other.y - this.y * other.x;
  }

  length() {
    return Math.hypot(this.x, this.y);
  }

  lengthSquared() {
    return this.x * this.x + this.y * this.y;
  }

  normalized() {
    const length = this.length();
    return length < 1e-9 ? new Vec2() : new Vec2(this.x / length, this.y / length);
  }

  rotated(degrees) {
    const radians = degToRad(degrees);
    const cos = Math.cos(radians);
    const sin = Math.sin(radians);
    return new Vec2(this.x * cos - this.y * sin, this.x * sin + this.y * cos);
  }

  angleDeg() {
    return radToDeg(Math.atan2(this.y, this.x));
  }

  distanceTo(other) {
    return Math.hypot(other.x - this.x, other.y - this.y);
  }

  lerp(other, factor) {
    return new Vec2(lerp(this.x, other.x, factor), lerp(this.y, other.y, factor));
  }

  clampedLength(maximum) {
    const length = this.length();
    if (length > maximum && length > 1e-9) {
      return this.scale(maximum / length);
    }
    return this.copy();
  }

  toArray() {
    return [this.x, this.y];
  }

  *[Symbol.iterator]() {
    yield this.x;
    yield this.y;
  }
}

export class Vec3 {
  constructor(x = 0, y = 0, z = 0) {
    this.x = Number(x) || 0;
    this.y = Number(y) || 0;
    this.z = Number(z) || 0;
  }

  copy() {
    return new Vec3(this.x, this.y, this.z);
  }

  add(other) {
    return new Vec3(this.x + other.x, this.y + other.y, this.z + other.z);
  }

  sub(other) {
    return new Vec3(this.x - other.x, this.y - other.y, this.z - other.z);
  }

  scale(factor) {
    return new Vec3(this.x * factor, this.y * factor, this.z * factor);
  }

  dot(other) {
    return this.x * other.x + this.y * other.y + this.z * other.z;
  }

  cross(other) {
    return new Vec3(
      this.y * other.z - this.z * other.y,
      this.z * other.x - this.x * other.z,
      this.x * other.y - this.y * other.x,
    );
  }

  length() {
    return Math.hypot(this.x, this.y, this.z);
  }

  normalized() {
    const length = this.length();
    return length < 1e-9 ? new Vec3() : new Vec3(this.x / length, this.y / length, this.z / length);
  }

  lerp(other, factor) {
    return new Vec3(lerp(this.x, other.x, factor), lerp(this.y, other.y, factor), lerp(this.z, other.z, factor));
  }

  *[Symbol.iterator]() {
    yield this.x;
    yield this.y;
    yield this.z;
  }
}

export class Color {
  constructor(r = 1, g = 1, b = 1, a = 1) {
    this.r = Number(r) || 0;
    this.g = Number(g) || 0;
    this.b = Number(b) || 0;
    this.a = Number.isFinite(Number(a)) ? Number(a) : 1;
  }

  static white() {
    return new Color(1, 1, 1, 1);
  }

  static fromHex(value, alpha = 1) {
    let text = String(value || "#ffffff").trim().replace("#", "");
    if (text.length === 3) {
      text = text.split("").map((ch) => ch + ch).join("");
    }
    const r = parseInt(text.slice(0, 2), 16) / 255 || 0;
    const g = parseInt(text.slice(2, 4), 16) / 255 || 0;
    const b = parseInt(text.slice(4, 6), 16) / 255 || 0;
    const a = text.length >= 8 ? (parseInt(text.slice(6, 8), 16) / 255) : alpha;
    return new Color(r, g, b, a);
  }

  copy() {
    return new Color(this.r, this.g, this.b, this.a);
  }

  withAlpha(alpha) {
    return new Color(this.r, this.g, this.b, alpha);
  }

  lerp(other, factor) {
    return new Color(
      lerp(this.r, other.r, factor),
      lerp(this.g, other.g, factor),
      lerp(this.b, other.b, factor),
      lerp(this.a, other.a, factor),
    );
  }

  css(opacity = 1) {
    const r = Math.round(clamp(this.r, 0, 1) * 255);
    const g = Math.round(clamp(this.g, 0, 1) * 255);
    const b = Math.round(clamp(this.b, 0, 1) * 255);
    const a = clamp(this.a * opacity, 0, 1);
    return `rgba(${r}, ${g}, ${b}, ${a})`;
  }
}

export class Rect {
  constructor(x = 0, y = 0, w = 0, h = 0) {
    this.x = x;
    this.y = y;
    this.w = w;
    this.h = h;
  }

  static fromCenter(center, size) {
    return new Rect(center.x - size.x / 2, center.y - size.y / 2, size.x, size.y);
  }

  static fromPoints(points) {
    const xs = points.map((point) => point.x);
    const ys = points.map((point) => point.y);
    const minX = Math.min(...xs);
    const minY = Math.min(...ys);
    return new Rect(minX, minY, Math.max(...xs) - minX, Math.max(...ys) - minY);
  }

  get left() { return this.x; }
  get top() { return this.y; }
  get right() { return this.x + this.w; }
  get bottom() { return this.y + this.h; }
  get center() { return new Vec2(this.x + this.w / 2, this.y + this.h / 2); }

  expanded(amount) {
    return new Rect(this.x - amount, this.y - amount, this.w + amount * 2, this.h + amount * 2);
  }

  overlaps(other) {
    return this.left < other.right && this.right > other.left
      && this.top < other.bottom && this.bottom > other.top;
  }

  contains(point) {
    return point.x >= this.left && point.x <= this.right
      && point.y >= this.top && point.y <= this.bottom;
  }
}

// -- 2D matrices ------------------------------------------------------------
// Stored exactly like math2d.py: (a, b, c, d, tx, ty), applied as
// x' = a*x + b*y + tx, y' = c*x + d*y + ty.

export function matIdentity() {
  return [1, 0, 0, 1, 0, 0];
}

export function matFromTrs(position, rotationDegrees, scale) {
  const radians = degToRad(rotationDegrees);
  const cos = Math.cos(radians);
  const sin = Math.sin(radians);
  return [
    cos * scale.x,
    -sin * scale.y,
    sin * scale.x,
    cos * scale.y,
    position.x,
    position.y,
  ];
}

export function matMult(parent, local) {
  const [pa, pb, pc, pd, ptx, pty] = parent;
  const [la, lb, lc, ld, ltx, lty] = local;
  return [
    pa * la + pb * lc,
    pa * lb + pb * ld,
    pc * la + pd * lc,
    pc * lb + pd * ld,
    pa * ltx + pb * lty + ptx,
    pc * ltx + pd * lty + pty,
  ];
}

export function matApply(matrix, point) {
  const [a, b, c, d, tx, ty] = matrix;
  return new Vec2(a * point.x + b * point.y + tx, c * point.x + d * point.y + ty);
}

export function matInverse(matrix) {
  const [a, b, c, d, tx, ty] = matrix;
  const det = a * d - b * c;
  if (Math.abs(det) < 1e-12) {
    return matIdentity();
  }
  const inv = 1 / det;
  const ia = d * inv;
  const ib = -b * inv;
  const ic = -c * inv;
  const id = a * inv;
  return [ia, ib, ic, id, -(ia * tx + ib * ty), -(ic * tx + id * ty)];
}
