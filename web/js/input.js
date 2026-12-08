// Keyboard / mouse / pointer-capture state, mirroring pebble/input.py.

import { Vec2 } from "./math.js";

const KEY_ALIASES = {
  return: "enter",
  escape: "esc",
  control: "ctrl",
  meta: "super",
  os: "super",
  del: "delete",
  pgup: "pageup",
  pgdown: "pagedown",
};

const CODE_KEYS = {
  Space: "space",
  Enter: "enter",
  NumpadEnter: "enter",
  Escape: "esc",
  Tab: "tab",
  Backspace: "backspace",
  Delete: "delete",
  Insert: "insert",
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "up",
  ArrowDown: "down",
  Home: "home",
  End: "end",
  PageUp: "pageup",
  PageDown: "pagedown",
  ShiftLeft: "shift",
  ShiftRight: "shift",
  ControlLeft: "ctrl",
  ControlRight: "ctrl",
  AltLeft: "alt",
  AltRight: "alt",
  MetaLeft: "super",
  MetaRight: "super",
  CapsLock: "capslock",
  Minus: "minus",
  Equal: "equals",
  BracketLeft: "leftbracket",
  BracketRight: "rightbracket",
  Semicolon: "semicolon",
  Quote: "quote",
  Comma: "comma",
  Period: "period",
  Slash: "slash",
  Backslash: "backslash",
  Backquote: "grave",
};

export function normalizeKey(name) {
  let text = String(name || "").trim().toLowerCase();
  if (text.startsWith("key_")) text = text.slice(4);
  if (text.length === 1) return text;
  return KEY_ALIASES[text] || text;
}

export function keyNameFromEvent(event) {
  const code = event.code || "";
  if (CODE_KEYS[code]) return CODE_KEYS[code];
  if (/^Key[A-Z]$/.test(code)) return code.slice(3).toLowerCase();
  if (/^Digit[0-9]$/.test(code)) return code.slice(5);
  if (/^Numpad[0-9]$/.test(code)) return `num${code.slice(6)}`;
  if (/^F([1-9]|1[0-9]|2[0-4])$/.test(code)) return code.toLowerCase();
  const key = event.key || "";
  if (key === " ") return "space";
  if (key.length === 1) return key.toLowerCase();
  return normalizeKey(key);
}

export class Input {
  constructor() {
    this.keysDown = new Set();
    this.keysPressed = new Set();
    this.keysReleased = new Set();
    this.mousePosition = new Vec2();
    this.mouseWorldPosition = new Vec2();
    this.mouseDelta = new Vec2();
    this.mouseButtons = new Set();
    this.mousePressed = new Set();
    this.mouseReleased = new Set();
    this.scrollDelta = 0;
    this.viewportSize = new Vec2(1280, 720);
    this.mouseLocked = false;
    this.mouseLockWanted = false;
    this.mouseConsumed = false;
    this.textInput = "";
    this._lastMouse = new Vec2();
    this._lockListeners = [];
  }

  clear() {
    this.keysDown.clear();
    this.keysPressed.clear();
    this.keysReleased.clear();
    this.mouseButtons.clear();
    this.mousePressed.clear();
    this.mouseReleased.clear();
    this.scrollDelta = 0;
  }

  endFrame() {
    this.keysPressed.clear();
    this.keysReleased.clear();
    this.mousePressed.clear();
    this.mouseReleased.clear();
    this.mouseDelta = new Vec2();
    this.scrollDelta = 0;
    this.textInput = "";
    this.mouseConsumed = false;
  }

  feedKeyDown(name, repeat = false) {
    const key = normalizeKey(name);
    if (!key) return;
    if (!this.keysDown.has(key)) {
      this.keysDown.add(key);
      this.keysPressed.add(key);
    } else if (!repeat) {
      this.keysPressed.add(key);
    }
  }

  feedKeyUp(name) {
    const key = normalizeKey(name);
    if (!key) return;
    if (this.keysDown.has(key)) {
      this.keysDown.delete(key);
      this.keysReleased.add(key);
    }
    this.keysPressed.delete(key);
  }

  feedMouseMove(x, y) {
    this.mouseDelta = new Vec2(x - this._lastMouse.x, y - this._lastMouse.y);
    this.mousePosition = new Vec2(x, y);
    this._lastMouse = new Vec2(x, y);
  }

  feedMouseDelta(dx, dy) {
    this.mouseDelta = this.mouseDelta.add(new Vec2(dx, dy));
  }

  feedMouseDown(button = 0) {
    if (!this.mouseButtons.has(button)) {
      this.mouseButtons.add(button);
      this.mousePressed.add(button);
    }
  }

  feedMouseUp(button = 0) {
    if (this.mouseButtons.has(button)) {
      this.mouseButtons.delete(button);
      this.mouseReleased.add(button);
    }
  }

  feedWheel(delta) {
    this.scrollDelta += delta;
  }

  addMouseLockListener(listener) {
    if (!this._lockListeners.includes(listener)) this._lockListeners.push(listener);
  }

  removeMouseLockListener(listener) {
    this._lockListeners = this._lockListeners.filter((item) => item !== listener);
  }

  lockMouse(locked = true) {
    this.mouseLockWanted = !!locked;
    if (!locked) {
      this.mouseLocked = false;
      this.mouseDelta = new Vec2();
    }
    this._notifyLock();
  }

  unlockMouse() {
    if (this.mouseLocked) {
      this.mouseLocked = false;
      this.mouseDelta = new Vec2();
    }
    this._notifyLock();
  }

  setMouseLocked(locked) {
    locked = !!locked;
    if (this.mouseLocked === locked) return;
    this.mouseLocked = locked;
    this.mouseDelta = new Vec2();
    this._lastMouse = this.mousePosition.copy();
  }

  _notifyLock() {
    for (const listener of this._lockListeners.slice()) {
      try { listener(); } catch (error) { /* view errors are not game errors */ }
    }
  }

  key(name) {
    return this.keysDown.has(normalizeKey(name));
  }

  keyDown(name) {
    return this.keysPressed.has(normalizeKey(name));
  }

  keyUp(name) {
    return this.keysReleased.has(normalizeKey(name));
  }

  axis(negative = "a", positive = "d") {
    let value = 0;
    if (this.key(negative)) value -= 1;
    if (this.key(positive)) value += 1;
    return value;
  }

  axis2d(left = "a", right = "d", up = "w", down = "s") {
    return new Vec2(this.axis(left, right), this.axis(up, down));
  }

  mouseButton(button = 0) {
    return this.mouseButtons.has(button);
  }

  mouseButtonDown(button = 0) {
    return this.mousePressed.has(button);
  }

  mouseButtonUp(button = 0) {
    return this.mouseReleased.has(button);
  }
}
