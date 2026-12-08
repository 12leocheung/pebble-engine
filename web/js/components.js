// Pebble components: the browser port of pebble/components.py.
//
// Defaults match the desktop Inspector, so a scene saved by the editor plays
// exactly the same values here.

import { Vec2, Color, clamp } from "./math.js";
import { Component, registerComponent } from "./scene.js";
import { Camera3D, Light3D } from "./render3d.js";
import { GraphRunner } from "./vscript.js";

// -- script behaviours ------------------------------------------------------

const BEHAVIOURS = new Map();

export function registerBehaviour(path, cls) {
  BEHAVIOURS.set(path, cls);
}

export function behaviourClass(path) {
  return BEHAVIOURS.get(path) || null;
}

// -- camera -----------------------------------------------------------------

export class Camera extends Component {
  static typeName = "Camera";
  static PROPS = [
    { name: "primary", kind: "bool", label: "Primary" },
    { name: "background", kind: "color", label: "Background" },
    { name: "ortho_height", kind: "float", label: "Orthographic Size", min: 0.5, max: 200, step: 0.1 },
    { name: "zoom", kind: "float", label: "Zoom", min: 0.05, max: 20, step: 0.05 },
    { name: "projection", kind: "enum", label: "Projection", options: ["perspective", "orthographic"] },
    { name: "field_of_view", kind: "float", label: "Field of View", min: 15, max: 110, step: 1, suffix: "°" },
    { name: "distance", kind: "float", label: "3D Distance", min: 0.5, max: 500, step: 0.5 },
    { name: "yaw", kind: "float", label: "Yaw", step: 1, suffix: "°" },
    { name: "pitch", kind: "float", label: "Pitch", min: -89, max: 89, step: 1, suffix: "°" },
    { name: "first_person", kind: "bool", label: "First Person" },
    { name: "target", kind: "object", label: "Follow Target" },
    { name: "target_offset", kind: "vec2", label: "Follow Offset" },
    { name: "follow_smoothing", kind: "float", label: "Follow Smoothing", min: 0, max: 60, step: 0.5 },
    { name: "follow_x", kind: "bool", label: "Follow X" },
    { name: "follow_y", kind: "bool", label: "Follow Y" },
    { name: "follow_z", kind: "bool", label: "Follow Z" },
    { name: "fog_start", kind: "float", label: "Fog Start", min: 0, max: 1000, step: 1 },
    { name: "fog_end", kind: "float", label: "Fog End", min: 0, max: 4000, step: 1 },
  ];

  constructor() {
    super();
    this.primary = true;
    this.background = Color.fromHex("#151a22");
    this.ortho_height = 10;
    this.zoom = 1;
    this.projection = "perspective";
    this.field_of_view = 60;
    this.distance = 12;
    this.yaw = 0;
    this.pitch = 18;
    this.first_person = false;
    this.target = null;
    this.target_offset = new Vec2();
    this.follow_smoothing = 8;
    this.follow_x = true;
    this.follow_y = true;
    this.follow_z = true;
    this.fog_start = 0;
    this.fog_end = 0;
    this._shakeTime = 0;
    this._shakeStrength = 0;
    this._shakeOffset = new Vec2();
  }

  shake(strength = 0.3, duration = 0.3) {
    this._shakeStrength = Math.max(this._shakeStrength, strength);
    this._shakeTime = Math.max(this._shakeTime, duration);
  }

  update(dt) {
    if (this._shakeTime > 0) {
      this._shakeTime = Math.max(0, this._shakeTime - dt);
      const fade = clamp(this._shakeTime / 0.3, 0, 1);
      this._shakeOffset = new Vec2(
        (Math.random() * 2 - 1) * this._shakeStrength * fade,
        (Math.random() * 2 - 1) * this._shakeStrength * fade,
      );
      if (this._shakeTime <= 0) this._shakeOffset = new Vec2();
    }
  }

  cameraPosition() {
    return this.transform.worldPosition.add(this._shakeOffset);
  }

  effectiveHeight() {
    return Math.max(0.01, this.ortho_height / Math.max(0.01, this.zoom));
  }

  camera3d(viewport) {
    const position = this.cameraPosition();
    return new Camera3D({
      focus: { x: position.x, y: position.y, z: this.transform.worldZ },
      yaw: this.yaw,
      pitch: this.pitch,
      distance: this.distance,
      fov: this.field_of_view,
      projection: this.projection,
      orthoHeight: this.effectiveHeight(),
      viewport,
      background: this.background,
      firstPerson: this.first_person,
      fogStart: this.fog_start,
      fogEnd: this.fog_end,
    });
  }
}

// -- sprites ----------------------------------------------------------------

export class SpriteRenderer extends Component {
  static typeName = "SpriteRenderer";
  static PROPS = [
    { name: "sprite", kind: "asset", label: "Sprite" },
    { name: "color", kind: "color", label: "Tint" },
    { name: "size", kind: "vec2", label: "Size (px)", step: 1 },
    { name: "pivot", kind: "vec2", label: "Pivot" },
    { name: "flip_x", kind: "bool", label: "Flip X" },
    { name: "flip_y", kind: "bool", label: "Flip Y" },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
    { name: "pixel_art", kind: "bool", label: "Pixel Art" },
    { name: "draw_mode", kind: "enum", label: "Draw Mode", options: ["simple", "sliced", "tiled"] },
    { name: "slice_border", kind: "int", label: "9-Slice Border", min: 0, max: 512 },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.sprite = "";
    this.color = Color.white();
    this.size = new Vec2();
    this.pivot = new Vec2(0.5, 0.5);
    this.flip_x = false;
    this.flip_y = false;
    this.sorting_layer = 0;
    this.order = 0;
    this.pixel_art = true;
    this.draw_mode = "simple";
    this.slice_border = 8;
    this.visible = true;
  }

  textureSize(assets) {
    if (!this.sprite || !assets) return new Vec2(1, 1);
    const [width, height] = assets.textureSize(this.sprite);
    return new Vec2(Math.max(1, width), Math.max(1, height));
  }

  worldSize(assets) {
    const native = this.textureSize(assets);
    return new Vec2(
      (this.size.x > 0 ? this.size.x : native.x) / 100,
      (this.size.y > 0 ? this.size.y : native.y) / 100,
    );
  }
}

export class SpriteAnimator extends Component {
  static typeName = "SpriteAnimator";
  static PROPS = [
    { name: "autoplay", kind: "bool", label: "Autoplay" },
    { name: "clip", kind: "str", label: "Clip" },
    { name: "speed", kind: "float", label: "Speed", min: 0.05, max: 8, step: 0.05 },
    { name: "playing", kind: "bool", label: "Playing" },
  ];

  constructor() {
    super();
    this.autoplay = true;
    this.clip = "Idle";
    this.speed = 1;
    this.playing = true;
    this.clips = [];
    this._time = 0;
    this._frame = 0;
    this._current = null;
  }

  serializedExtras() {
    return { clips: this.clips };
  }

  getClip(name) {
    return this.clips.find((clip) => String(clip.name) === name) || null;
  }

  play(name, restart = false) {
    if (!restart && this._current && this._current.name === name) {
      this.playing = true;
      return;
    }
    this.clip = name;
    this._current = this.getClip(name);
    if (!this._current) {
      this._current = { name, fps: 10, loop: true, frames: [] };
      this.clips.push(this._current);
    }
    this._time = 0;
    this._frame = 0;
    this.playing = true;
    this._applyFrame();
  }

  onStart() {
    if (this.clips.length) {
      this.play(this.getClip(this.clip) ? this.clip : this.clips[0].name, true);
    }
  }

  update(dt) {
    if (!this._current && this.clips.length) {
      this._current = this.getClip(this.clip) || this.clips[0];
      this._applyFrame();
    }
    const clip = this._current;
    if (!clip || !this.playing) return;
    const frames = clip.frames || [];
    if (!frames.length) return;
    const fps = Math.max(0.1, Number(clip.fps) || 10) * Math.max(0.01, this.speed);
    this._time += dt;
    const duration = 1 / fps;
    let advanced = 0;
    while (this._time >= duration && advanced < 8) {
      this._time -= duration;
      this._frame += 1;
      advanced += 1;
      if (this._frame >= frames.length) {
        if (clip.loop !== false) {
          this._frame = 0;
        } else {
          this._frame = frames.length - 1;
          this.playing = false;
          break;
        }
      }
    }
    this._applyFrame();
  }

  _applyFrame() {
    const clip = this._current;
    if (!clip || !clip.frames || !clip.frames.length || !this.gameObject) return;
    const renderer = this.gameObject.getComponent("SpriteRenderer");
    if (renderer) {
      renderer.sprite = String(clip.frames[Math.min(Math.max(this._frame, 0), clip.frames.length - 1)]);
    }
  }
}

// -- text and shapes --------------------------------------------------------

export class TextRenderer extends Component {
  static typeName = "TextRenderer";
  static PROPS = [
    { name: "text", kind: "text", label: "Text" },
    { name: "font", kind: "str", label: "Font" },
    { name: "size", kind: "int", label: "Font Size", min: 4, max: 400 },
    { name: "color", kind: "color", label: "Color" },
    { name: "bold", kind: "bool", label: "Bold" },
    { name: "italic", kind: "bool", label: "Italic" },
    { name: "align", kind: "enum", label: "Alignment", options: ["left", "center", "right"] },
    { name: "width", kind: "float", label: "Wrap Width (px)", min: 0, max: 5000, step: 10 },
    { name: "line_spacing", kind: "float", label: "Line Spacing", min: 0.6, max: 3, step: 0.05 },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.text = "Hello, Pebble!";
    this.font = "";
    this.size = 32;
    this.color = Color.white();
    this.bold = false;
    this.italic = false;
    this.align = "center";
    this.width = 0;
    this.line_spacing = 1.15;
    this.sorting_layer = 0;
    this.order = 0;
    this.visible = true;
  }
}

export class ShapeRenderer extends Component {
  static typeName = "ShapeRenderer";
  static PROPS = [
    { name: "shape", kind: "enum", label: "Shape", options: ["rectangle", "circle", "line", "polygon"] },
    { name: "color", kind: "color", label: "Color" },
    { name: "size", kind: "vec2", label: "Size (world)", step: 0.05 },
    { name: "radius", kind: "float", label: "Radius", min: 0.001, step: 0.05 },
    { name: "filled", kind: "bool", label: "Filled" },
    { name: "line_width", kind: "float", label: "Line Width (px)", min: 0.5, max: 64, step: 0.5 },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.shape = "rectangle";
    this.color = Color.fromHex("#7fc6ff");
    this.size = new Vec2(1, 1);
    this.radius = 0.5;
    this.filled = true;
    this.line_width = 2;
    this.sorting_layer = 0;
    this.order = 0;
    this.visible = true;
    this.points = [new Vec2(-0.5, -0.5), new Vec2(0.5, -0.5), new Vec2(0, 0.5)];
  }

  serializedExtras() {
    return { points: this.points };
  }
}

// -- 3D meshes and lights ---------------------------------------------------

export class MeshRenderer extends Component {
  static typeName = "MeshRenderer";
  static PROPS = [
    { name: "mesh", kind: "enum", label: "Mesh", options: ["box", "floor", "cylinder", "wedge", "pyramid"] },
    { name: "color", kind: "color", label: "Color" },
    { name: "size", kind: "vec2", label: "Size (world)", step: 0.05 },
    { name: "depth", kind: "float", label: "Depth (Z)", min: 0.02, max: 400, step: 0.05 },
    { name: "segments", kind: "int", label: "Segments", min: 3, max: 48 },
    { name: "yaw", kind: "float", label: "Yaw", step: 1, suffix: "°" },
    { name: "pitch", kind: "float", label: "Pitch", step: 1, suffix: "°" },
    { name: "roll", kind: "float", label: "Roll", step: 1, suffix: "°" },
    { name: "shaded", kind: "bool", label: "Shaded" },
    { name: "outline", kind: "bool", label: "Outline" },
    { name: "shadow", kind: "bool", label: "Shadow" },
    { name: "shadow_strength", kind: "float", label: "Shadow Strength", min: 0, max: 1, step: 0.05 },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.mesh = "box";
    this.color = Color.fromHex("#8aa6c4");
    this.size = new Vec2(1, 1);
    this.depth = 1;
    this.segments = 16;
    this.yaw = 0;
    this.pitch = 0;
    this.roll = 0;
    this.shaded = true;
    this.outline = true;
    this.shadow = true;
    this.shadow_strength = 0.45;
    this.sorting_layer = 0;
    this.order = 0;
    this.visible = true;
  }

  worldSize() {
    const scale = this.transform.worldScale;
    return new Vec2(Math.abs(this.size.x * scale.x), Math.abs(this.size.y * scale.y));
  }
}

export class DirectionalLight extends Component {
  static typeName = "DirectionalLight";
  static PROPS = [
    { name: "yaw", kind: "float", label: "Light Yaw", step: 1, suffix: "°" },
    { name: "elevation", kind: "float", label: "Elevation", min: -89, max: 89, step: 1, suffix: "°" },
    { name: "color", kind: "color", label: "Color" },
    { name: "intensity", kind: "float", label: "Intensity", min: 0, max: 3, step: 0.05 },
    { name: "ambient", kind: "float", label: "Ambient", min: 0, max: 1, step: 0.02 },
  ];

  constructor() {
    super();
    this.yaw = -35;
    this.elevation = 52;
    this.color = Color.fromHex("#fff2dd");
    this.intensity = 1;
    this.ambient = 0.42;
  }

  toLight() {
    return new Light3D({
      yaw: this.yaw,
      elevation: this.elevation,
      color: this.color,
      intensity: this.intensity,
      ambient: this.ambient,
    });
  }
}

// -- particles --------------------------------------------------------------

export class ParticleEmitter extends Component {
  static typeName = "ParticleEmitter";
  static PROPS = [
    { name: "texture", kind: "asset", label: "Texture" },
    { name: "emitting", kind: "bool", label: "Emitting" },
    { name: "rate", kind: "float", label: "Rate (/s)", min: 0, max: 2000, step: 1 },
    { name: "burst", kind: "int", label: "Burst on Start", min: 0, max: 5000 },
    { name: "lifetime", kind: "float", label: "Lifetime", min: 0.05, max: 30, step: 0.05 },
    { name: "lifetime_variance", kind: "float", label: "Lifetime Variance", min: 0, max: 1, step: 0.05 },
    { name: "speed", kind: "float", label: "Speed", min: 0, max: 100, step: 0.1 },
    { name: "speed_variance", kind: "float", label: "Speed Variance", min: 0, max: 20, step: 0.1 },
    { name: "angle", kind: "float", label: "Angle", step: 5, suffix: "°" },
    { name: "spread", kind: "float", label: "Spread", min: 0, max: 360, step: 5, suffix: "°" },
    { name: "gravity", kind: "vec2", label: "Gravity", step: 0.5 },
    { name: "start_size", kind: "float", label: "Start Size (px)", min: 0.5, max: 400, step: 1 },
    { name: "end_size", kind: "float", label: "End Size (px)", min: 0, max: 400, step: 1 },
    { name: "start_color", kind: "color", label: "Start Color" },
    { name: "end_color", kind: "color", label: "End Color" },
    { name: "max_particles", kind: "int", label: "Max Particles", min: 1, max: 10000 },
    { name: "local_space", kind: "bool", label: "Local Space" },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
  ];

  constructor() {
    super();
    this.texture = "";
    this.emitting = true;
    this.rate = 24;
    this.burst = 0;
    this.lifetime = 1;
    this.lifetime_variance = 0.3;
    this.speed = 3;
    this.speed_variance = 1;
    this.angle = -90;
    this.spread = 30;
    this.gravity = new Vec2(0, 6);
    this.start_size = 12;
    this.end_size = 0;
    this.start_color = Color.fromHex("#ffd479");
    this.end_color = new Color(1, 0.4, 0.2, 0);
    this.max_particles = 500;
    this.local_space = false;
    this.sorting_layer = 5;
    this.order = 0;
    this.particles = [];
    this._accumulator = 0;
  }

  onStart() {
    this.particles = [];
    this._accumulator = 0;
    if (this.burst > 0) this.emit(this.burst);
  }

  emit(count) {
    if (!this.gameObject) return;
    const origin = this.local_space ? new Vec2() : this.transform.worldPosition.copy();
    for (let index = 0; index < Math.max(0, Math.floor(count)); index += 1) {
      if (this.particles.length >= this.max_particles) break;
      const angle = this.angle + (Math.random() - 0.5) * this.spread;
      const speed = Math.max(0, this.speed + (Math.random() * 2 - 1) * this.speed_variance);
      const life = Math.max(0.02, this.lifetime * (1 + (Math.random() * 2 - 1) * this.lifetime_variance));
      this.particles.push({
        position: origin.copy(),
        velocity: Vec2.fromAngle(angle, speed),
        life,
        maxLife: Math.max(life, 0.0001),
        size: Math.max(1, this.start_size),
        rotation: Math.random() * 360,
        angularVelocity: Math.random() * 360 - 180,
      });
    }
  }

  update(dt) {
    if (this.emitting && this.rate > 0) {
      this._accumulator += this.rate * dt;
      const count = Math.floor(this._accumulator);
      if (count > 0) {
        this._accumulator -= count;
        this.emit(count);
      }
    }
    const alive = [];
    for (const particle of this.particles) {
      particle.life -= dt;
      if (particle.life <= 0) continue;
      particle.velocity = particle.velocity.add(this.gravity.scale(dt));
      particle.position = particle.position.add(particle.velocity.scale(dt));
      particle.rotation += particle.angularVelocity * dt;
      alive.push(particle);
    }
    this.particles = alive;
  }

  particleColor(particle) {
    const t = 1 - clamp(particle.life / particle.maxLife, 0, 1);
    return this.start_color.lerp(this.end_color, t);
  }

  particleSize(particle) {
    const t = 1 - clamp(particle.life / particle.maxLife, 0, 1);
    return this.start_size + (this.end_size - this.start_size) * t;
  }
}

// -- tilemaps ---------------------------------------------------------------

export class Tilemap extends Component {
  static typeName = "Tilemap";
  static PROPS = [
    { name: "tileset", kind: "asset", label: "Tileset" },
    { name: "tile_width", kind: "int", label: "Tile Width", min: 1, max: 512 },
    { name: "tile_height", kind: "int", label: "Tile Height", min: 1, max: 512 },
    { name: "color", kind: "color", label: "Tint" },
    { name: "sorting_layer", kind: "int", label: "Sorting Layer" },
    { name: "order", kind: "int", label: "Order in Layer" },
    { name: "pixel_art", kind: "bool", label: "Pixel Art" },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.tileset = "";
    this.tile_width = 32;
    this.tile_height = 32;
    this.color = Color.white();
    this.sorting_layer = -5;
    this.order = 0;
    this.pixel_art = true;
    this.visible = true;
    this.data = [];
  }

  serializedExtras() {
    return { data: this.data };
  }

  tileAt(column, row) {
    if (row >= 0 && row < this.data.length && column >= 0 && column < this.data[row].length) {
      return Number(this.data[row][column]) || 0;
    }
    return 0;
  }
}

// -- audio ------------------------------------------------------------------

export class AudioSource extends Component {
  static typeName = "AudioSource";
  static PROPS = [
    { name: "clip", kind: "asset", label: "Clip" },
    { name: "volume", kind: "float", label: "Volume", min: 0, max: 1, step: 0.05 },
    { name: "loop", kind: "bool", label: "Loop" },
    { name: "play_on_start", kind: "bool", label: "Play On Start" },
    { name: "mute", kind: "bool", label: "Mute" },
  ];

  constructor() {
    super();
    this.clip = "";
    this.volume = 1;
    this.loop = false;
    this.play_on_start = true;
    this.mute = false;
    this._handle = null;
  }

  onStart() {
    if (this.play_on_start) this.play();
  }

  play() {
    if (!this.runtime || !this.clip || this.mute) return;
    this._handle = this.runtime.audio.play(this.clip, this.volume, this.loop);
  }

  stop() {
    if (this._handle) {
      this._handle.stop();
      this._handle = null;
    }
  }
}

// -- gameplay ---------------------------------------------------------------

export class Bobbing extends Component {
  static typeName = "Bobbing";
  static PROPS = [
    { name: "amplitude", kind: "float", label: "Amplitude", min: 0, max: 10, step: 0.01 },
    { name: "speed", kind: "float", label: "Speed", min: 0, max: 30, step: 0.1 },
    { name: "phase", kind: "float", label: "Phase", step: 0.1 },
    { name: "horizontal", kind: "bool", label: "Horizontal" },
  ];

  constructor() {
    super();
    this.amplitude = 0.1;
    this.speed = 2.5;
    this.phase = 0;
    this.horizontal = false;
    this._base = null;
    this._time = 0;
  }

  onStart() {
    this._base = this.transform.position.copy();
    this._time = 0;
  }

  update(dt) {
    if (!this._base) this._base = this.transform.position.copy();
    this._time += dt;
    const offset = Math.sin(this._time * this.speed + this.phase) * this.amplitude;
    this.transform.position = this.horizontal
      ? new Vec2(this._base.x + offset, this._base.y)
      : new Vec2(this._base.x, this._base.y + offset);
  }
}

// -- scripting --------------------------------------------------------------

export class VisualScript extends Component {
  static typeName = "VisualScript";
  static PROPS = [];

  constructor() {
    super();
    this.graph = { format: "pebble.graph/1", nodes: [], edges: [], variables: {} };
    this.runner = null;
  }

  serializedExtras() {
    return { graph: this.graph };
  }

  onStart() {
    if (!this.runtime) return;
    this.runner = new GraphRunner(this, this.runtime);
    this.runner.start();
  }

  update() {
    if (this.runner) this.runner.updateEvent();
  }

  onCollisionEnter(other, normal, point) {
    if (this.runner) this.runner.dispatchCollision("collision_enter", other, normal, point);
  }

  onCollisionExit(other) {
    if (this.runner) this.runner.dispatchCollision("collision_exit", other, new Vec2(), new Vec2());
  }

  onTriggerEnter(other) {
    if (this.runner) this.runner.dispatchCollision("trigger_enter", other, new Vec2(), new Vec2());
  }

  onTriggerExit(other) {
    if (this.runner) this.runner.dispatchCollision("trigger_exit", other, new Vec2(), new Vec2());
  }
}

/** A desktop Python script, mapped to a JavaScript behaviour. */
export class ScriptComponent extends Component {
  static typeName = "Script";
  static PROPS = [{ name: "script", kind: "asset", label: "Script" }];

  constructor() {
    super();
    this.script = "";
    this.values = {};
    this.behaviour = null;
  }

  serializedExtras() {
    return { values: this.values };
  }

  onStart() {
    if (!this.script) return;
    const cls = behaviourClass(this.script);
    if (!cls) {
      if (this.runtime) {
        this.runtime.warn(`No web behaviour for ${this.script} (Python scripts run on the desktop only)`);
      }
      return;
    }
    try {
      const behaviour = new cls();
      behaviour.game_object = this.gameObject;
      behaviour.component = this;
      behaviour.runtime = this.runtime;
      behaviour.scene = this.scene;
      behaviour.values = this.values;
      behaviour.start();
      this.behaviour = behaviour;
    } catch (error) {
      if (this.runtime) this.runtime.error(`Script error in ${this.script}: ${error.message}`);
    }
  }

  update(dt) {
    if (this.behaviour) this.behaviour.update(dt);
  }

  fixedUpdate(dt) {
    if (this.behaviour) this.behaviour.fixedUpdate(dt);
  }

  lateUpdate(dt) {
    if (this.behaviour) this.behaviour.lateUpdate(dt);
  }

  onCollisionEnter(other, normal, point) {
    if (this.behaviour && typeof this.behaviour.on_collision_enter === "function") {
      this.behaviour.on_collision_enter(other, normal, point);
    }
  }

  onCollisionExit(other) {
    if (this.behaviour && typeof this.behaviour.on_collision_exit === "function") {
      this.behaviour.on_collision_exit(other);
    }
  }

  onTriggerEnter(other) {
    if (this.behaviour && typeof this.behaviour.on_trigger_enter === "function") {
      this.behaviour.on_trigger_enter(other);
    }
  }

  onTriggerExit(other) {
    if (this.behaviour && typeof this.behaviour.on_trigger_exit === "function") {
      this.behaviour.on_trigger_exit(other);
    }
  }
}

for (const cls of [
  Camera, SpriteRenderer, SpriteAnimator, TextRenderer, ShapeRenderer,
  MeshRenderer, DirectionalLight, ParticleEmitter, Tilemap, AudioSource,
  Bobbing, VisualScript, ScriptComponent,
]) {
  registerComponent(cls.typeName, cls);
}
