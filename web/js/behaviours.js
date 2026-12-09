// JavaScript equivalents of the template Python behaviours.
//
// The browser cannot execute the desktop engine's Python scripts, so the
// templates' controllers are provided here with identical names, properties
// and feel.  Any other `scripts/*.py` is reported in the console instead of
// silently doing nothing (see ScriptComponent).

import { Vec2, degToRad } from "./math.js";
import { registerBehaviour } from "./components.js";

export class Behaviour {
  start() {}
  update() {}
  fixedUpdate() {}
  lateUpdate() {}

  get transform() {
    return this.game_object.transform;
  }

  get position() {
    return this.transform.worldPosition;
  }

  set position(value) {
    this.transform.worldPosition = value;
  }

  get input() {
    return this.runtime.input;
  }

  get values() {
    return this._values || {};
  }

  set values(value) {
    this._values = value || {};
  }

  getComponent(type) {
    return this.game_object.getComponent(type);
  }

  camera() {
    return this.runtime.scene.camera();
  }

  playSound(path, volume = 1) {
    this.runtime.audio.play(path, volume);
  }

  log(message) {
    this.runtime.log(message);
  }
}

// -- platformer -------------------------------------------------------------

export class Player extends Behaviour {
  defaultValues = { speed: 6.5, jump_force: 12, max_fall_speed: 26 };

  start() {
    this.body = this.getComponent("RigidBody");
    this.sprite = this.getComponent("SpriteRenderer");
    this.startPosition = this.position.copy();
    this.coyote = 0;
  }

  update(dt) {
    if (!this.body) return;
    const values = { ...this.defaultValues, ...this.values };
    const move = this.input.axis("a", "d") || this.input.axis("left", "right");
    this.body.velocity.x = move * values.speed;
    if (this.sprite && move !== 0) this.sprite.flip_x = move < 0;

    if (this.body.grounded) this.coyote = 0.12;
    else this.coyote = Math.max(0, this.coyote - dt);

    const jumpPressed = this.input.keyDown("space") || this.input.keyDown("w") || this.input.keyDown("up");
    if (jumpPressed && this.coyote > 0) {
      this.body.velocity.y = -values.jump_force;
      this.body.sleeping = false;
      this.coyote = 0;
      this.playSound("assets/jump.wav", 0.45);
    }

    const jumpHeld = this.input.key("space") || this.input.key("w") || this.input.key("up");
    if (!jumpHeld && this.body.velocity.y < -3) this.body.velocity.y += 32 * dt;
    if (this.body.velocity.y > values.max_fall_speed) this.body.velocity.y = values.max_fall_speed;

    const target = this.body.grounded ? new Vec2(1, 1) : new Vec2(0.9, 1.1);
    this.transform.scale = this.transform.scale.lerp(target, Math.min(1, dt * 12));
    if (this.position.y > 16) this.respawn();
  }

  respawn() {
    this.transform.worldPosition = this.startPosition.copy();
    this.body.velocity = new Vec2();
    this.body.sleeping = false;
    this.playSound("assets/hit.wav", 0.4);
  }
}

export class Parallax extends Behaviour {
  defaultValues = { factor: 0.25, vertical_offset: -0.6, horizontal_offset: 0 };

  start() {
    this.origin = this.position.copy();
  }

  lateUpdate() {
    const camera = this.camera();
    if (!camera) return;
    const values = { ...this.defaultValues, ...this.values };
    const position = camera.transform.worldPosition;
    this.transform.worldPosition = new Vec2(
      position.x * values.factor + values.horizontal_offset,
      position.y * values.factor + values.vertical_offset,
    );
  }
}

export class DepthCamera extends Behaviour {
  defaultValues = { orbit_speed: 55, max_yaw: 38, return_speed: 2 };

  start() {
    this.cameraComponent = this.getComponent("Camera");
    this.homeYaw = this.cameraComponent ? this.cameraComponent.yaw : 0;
  }

  update(dt) {
    if (!this.cameraComponent) return;
    const values = { ...this.defaultValues, ...this.values };
    const orbit = this.input.axis("q", "e");
    const limit = values.max_yaw;
    if (orbit) {
      const yaw = this.cameraComponent.yaw + orbit * values.orbit_speed * dt;
      this.cameraComponent.yaw = Math.max(-limit, Math.min(limit, yaw));
    } else {
      const step = Math.min(1, dt * values.return_speed);
      this.cameraComponent.yaw += (this.homeYaw - this.cameraComponent.yaw) * step;
    }
  }
}

// -- 3D ---------------------------------------------------------------------

export class Player3D extends Behaviour {
  defaultValues = { speed: 6.5, jump_force: 12, max_fall_speed: 26, walk_half_depth: 4, turn_speed: 540 };

  start() {
    this.body = this.getComponent("RigidBody");
    const owner = this.game_object || this.gameObject;
    this.model = (owner && owner.children)
      ? owner.children.find((child) => child.name === "Model") || null
      : null;
    // Remember where each part sits, so the whole body can be spun around the
    // vertical axis to any angle instead of only flipped left or right.
    this.parts = this.model
      ? (this.model.children || []).map((child) => ({
          child,
          restX: child.transform.position.x,
          restZ: child.transform.position_z,
          mesh: child.getComponent("MeshRenderer"),
        }))
      : [];
    this.limbs = new Map();
    for (const part of this.parts) {
      if (!part.mesh) continue;
      this.limbs.set(part.child.name, {
        child: part.child,
        mesh: part.mesh,
        restRoll: Number(part.mesh.roll) || 0,
        restPitch: Number(part.mesh.pitch) || 0,
        restY: part.child.transform.position.y,
      });
    }
    this.modelHeight = this.model ? this.model.transform.position.y : 0;
    this.stride = 0;
    this.swing = 0;
    this.facing = 90;
    this.targetFacing = 90;
    this.startPosition = this.position.copy();
    this.coyote = 0;
  }

  // Swing the arms and legs so walking reads as walking, not sliding. Limbs
  // roll about their own forward axis, which swings them front to back in the
  // plane the body walks in; opposite limbs get opposite phases.
  animate(dt, walking) {
    if (!this.limbs.size) return;
    this.swing += ((walking ? 1 : 0) - this.swing) * Math.min(1, dt * 12);
    if (walking) this.stride += dt * 13;
    const phase = Math.sin(this.stride) * this.swing;
    const swing = { "Arm Left": -34, "Arm Right": 34, "Leg Left": 26, "Leg Right": -26 };
    for (const [name, limb] of this.limbs) {
      const amount = swing[name];
      if (amount === undefined) continue;
      limb.mesh.roll = limb.restRoll + amount * phase;
      // A little sway out to the side and a lift on each swing, so the walk
      // reads from behind the character as well as from the side.
      limb.mesh.pitch = limb.restPitch + amount * 0.55 * phase;
      limb.child.transform.position.y = limb.restY + amount * 0.0016 * phase;
    }
    // A shallow bob on every step, so the body has weight.
    if (this.model) this.model.transform.position.y = this.modelHeight - Math.abs(phase) * 0.045;
  }

  // Ask the modelled body to turn to `angle` (camera yaw degrees).
  face(angle) {
    this.targetFacing = angle;
  }

  // Ease the body round to the heading it is walking towards. Turning at a
  // fixed rate instead of snapping means the character sweeps through every
  // angle in between, so it never jumps between headings.
  turn(dt) {
    if (!this.model) return;
    const delta = ((this.targetFacing - this.facing + 540) % 360) - 180;
    if (Math.abs(delta) < 0.01) return;
    const rate = Number(this.values && this.values.turn_speed) || this.defaultValues.turn_speed;
    const step = Math.min(Math.abs(delta), rate * dt);
    this.facing = (this.facing + Math.sign(delta) * step + 360) % 360;
    this.applyFacing();
  }

  // Place every part for the current heading, keeping the body rigid.
  applyFacing() {
    const turn = degToRad(this.facing - 90);
    const cosTurn = Math.cos(turn);
    const sinTurn = Math.sin(turn);
    for (const part of this.parts) {
      // Rotate the part's whole offset around the body and turn the part itself
      // by the same angle, so the model stays a rigid object.
      part.child.transform.position.x = part.restX * cosTurn + part.restZ * sinTurn;
      part.child.transform.position_z = -part.restX * sinTurn + part.restZ * cosTurn;
      if (part.mesh) part.mesh.yaw = this.facing - 90;
    }
  }

  update(dt) {
    if (!this.body) return;
    const values = { ...this.defaultValues, ...this.values };
    let forward = this.input.axis("s", "w") + this.input.axis("down", "up");
    let strafe = this.input.axis("a", "d") + this.input.axis("left", "right");
    forward = Math.max(-1, Math.min(1, forward));
    strafe = Math.max(-1, Math.min(1, strafe));

    const camera = this.camera();
    const yaw = degToRad(camera ? camera.yaw : 0);
    let wishX = Math.sin(yaw) * forward + Math.cos(yaw) * strafe;
    let wishZ = Math.cos(yaw) * forward - Math.sin(yaw) * strafe;
    const length = Math.hypot(wishX, wishZ);
    if (length > 1) {
      wishX /= length;
      wishZ /= length;
    }

    this.body.velocity.x = wishX * values.speed;
    if (this.body.velocity.x) this.body.sleeping = false;
    // Face the way the body is travelling, not the way the camera looks:
    // orbiting the view leaves the character standing as it was, and walking
    // turns it to the direction it actually moves in.
    if (length > 0.001) this.face((Math.atan2(-wishZ, wishX) * 180) / Math.PI + 90);
    this.turn(dt);
    this.animate(dt, length > 0.001 && this.body.grounded);

    if (wishZ) {
      const limit = Math.max(0, values.walk_half_depth);
      const depth = this.transform.position_z + wishZ * values.speed * dt;
      this.transform.position_z = Math.max(-limit, Math.min(limit, depth));
    }

    if (this.body.grounded) this.coyote = 0.12;
    else this.coyote = Math.max(0, this.coyote - dt);

    if (this.input.keyDown("space") && this.coyote > 0) {
      this.body.velocity.y = -values.jump_force;
      this.body.sleeping = false;
      this.coyote = 0;
      this.playSound("assets/jump.wav", 0.45);
    }
    if (!this.input.key("space") && this.body.velocity.y < -3) this.body.velocity.y += 32 * dt;
    if (this.body.velocity.y > values.max_fall_speed) this.body.velocity.y = values.max_fall_speed;

    const target = this.body.grounded ? new Vec2(1, 1) : new Vec2(0.9, 1.1);
    this.transform.scale = this.transform.scale.lerp(target, Math.min(1, dt * 12));
    if (this.position.y > 16) this.respawn();
  }

  respawn() {
    this.transform.worldPosition = this.startPosition.copy();
    this.transform.position_z = 0;
    this.body.velocity = new Vec2();
    this.body.sleeping = false;
    this.playSound("assets/hit.wav", 0.4);
  }
}

export class CameraLook extends Behaviour {
  defaultValues = {
    sensitivity: 0.16,
    turn_speed: 110,
    min_pitch: -34,
    max_pitch: 34,
    hide_body: true,
    capture_mouse: true,
  };

  start() {
    this.cameraComponent = this.getComponent("Camera");
    if (!this.cameraComponent) return;
    this.yaw = this.cameraComponent.yaw;
    this.pitch = this.cameraComponent.pitch;
    const values = { ...this.defaultValues, ...this.values };
    if (values.capture_mouse) this.input.lockMouse(true);
    if (!values.hide_body) return;
    const body = this.cameraComponent.target;
    if (!body) return;
    for (const child of body.children || []) {
      if (child.name === "Model") child.active = false;
    }
    const sprite = body.getComponent("SpriteRenderer");
    if (sprite) sprite.visible = false;
  }

  update(dt) {
    const camera = this.cameraComponent;
    if (!camera) return;
    const values = { ...this.defaultValues, ...this.values };
    const mouse = this.input.mouseDelta;
    this.yaw += mouse.x * values.sensitivity;
    this.pitch += mouse.y * values.sensitivity;
    this.yaw += this.input.axis("q", "e") * values.turn_speed * dt;
    this.pitch = Math.max(values.min_pitch, Math.min(values.max_pitch, this.pitch));
    camera.yaw = this.yaw;
    camera.pitch = this.pitch;
  }
}

registerBehaviour("scripts/player.py", Player);
registerBehaviour("scripts/parallax.py", Parallax);
registerBehaviour("scripts/depth_camera.py", DepthCamera);
registerBehaviour("scripts/player3d.py", Player3D);
registerBehaviour("scripts/camera_look.py", CameraLook);
