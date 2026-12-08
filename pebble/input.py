"""Keyboard / mouse input state shared by the runtime and the editor.

The runtime owns one ``Input`` instance.  The editor feeds Qt events into it
while play mode is active; the standalone player does the same.  Game code
reads it through ``input`` (Python) or the visual-script input nodes.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Set, Tuple

from .math2d import Vec2

__all__ = ["Input", "key_name_from_qt"]

_KEY_ALIASES = {
    "return": "enter",
    "escape": "esc",
    "del": "delete",
    "ins": "insert",
    "pgup": "pageup",
    "pgdown": "pagedown",
    "control": "ctrl",
    "meta": "super",
    "win": "super",
}

_SPECIAL_KEYS = {
    " ", "space", "left", "right", "up", "down", "enter", "esc", "tab",
    "backspace", "delete", "shift", "ctrl", "alt", "home", "end",
    "pageup", "pagedown", "insert", "capslock", "pause", "print",
    "numlock", "scrolllock", "super", "menu",
}


def normalize_key(name: str) -> str:
    text = str(name).strip().lower()
    if text.startswith("key_"):
        text = text[4:]
    if len(text) == 1:
        return text
    return _KEY_ALIASES.get(text, text)


def key_name_from_qt(event) -> str:
    """Best-effort mapping from a QKeyEvent to a stable lowercase key name."""
    from PySide6.QtCore import Qt

    key = event.key()
    if Qt.Key_A <= key <= Qt.Key_Z:
        return chr(ord("a") + (key - Qt.Key_A))
    if Qt.Key_0 <= key <= Qt.Key_9:
        return chr(ord("0") + (key - Qt.Key_0))
    if Qt.Key_F1 <= key <= Qt.Key_F35:
        return f"f{key - Qt.Key_F1 + 1}"
    mapping = {
        Qt.Key_Space: "space",
        Qt.Key_Return: "enter",
        Qt.Key_Enter: "enter",
        Qt.Key_Escape: "esc",
        Qt.Key_Tab: "tab",
        Qt.Key_Backspace: "backspace",
        Qt.Key_Delete: "delete",
        Qt.Key_Insert: "insert",
        Qt.Key_Left: "left",
        Qt.Key_Right: "right",
        Qt.Key_Up: "up",
        Qt.Key_Down: "down",
        Qt.Key_Home: "home",
        Qt.Key_End: "end",
        Qt.Key_PageUp: "pageup",
        Qt.Key_PageDown: "pagedown",
        Qt.Key_Shift: "shift",
        Qt.Key_Control: "ctrl",
        Qt.Key_Alt: "alt",
        Qt.Key_Meta: "super",
        Qt.Key_CapsLock: "capslock",
        Qt.Key_Minus: "minus",
        Qt.Key_Plus: "plus",
        Qt.Key_Equal: "equals",
        Qt.Key_BracketLeft: "leftbracket",
        Qt.Key_BracketRight: "rightbracket",
        Qt.Key_Semicolon: "semicolon",
        Qt.Key_Apostrophe: "quote",
        Qt.Key_Comma: "comma",
        Qt.Key_Period: "period",
        Qt.Key_Slash: "slash",
        Qt.Key_Backslash: "backslash",
        Qt.Key_QuoteLeft: "grave",
    }
    if key in mapping:
        return mapping[key]
    text = event.text().strip().lower()
    if len(text) == 1:
        return text
    return ""


class Input:
    """Frame-based input state (poll-style, Unity-like)."""

    def __init__(self):
        self.keys_down: Set[str] = set()
        self.keys_pressed: Set[str] = set()
        self.keys_released: Set[str] = set()
        self.mouse_position = Vec2(0, 0)
        self.mouse_world_position = Vec2(0, 0)
        self.mouse_delta = Vec2(0, 0)
        self.mouse_buttons: Set[int] = set()
        self.mouse_pressed: Set[int] = set()
        self.mouse_released: Set[int] = set()
        self.scroll_delta: float = 0.0
        self.text_input: str = ""
        self.viewport_size = Vec2(1280, 720)
        # Pointer capture: the game view hides and pins the OS cursor while
        # ``mouse_locked`` is on, and feeds relative motion through
        # ``mouse_delta`` so looking around never stops at a screen edge.
        self.mouse_locked = False
        self.mouse_lock_wanted = False
        self._mouse_lock_listeners = []
        self._last_mouse = Vec2(0, 0)
        self._enabled = True

    # -- lifecycle ------------------------------------------------------------
    def clear(self) -> None:
        self.keys_down.clear()
        self.keys_pressed.clear()
        self.keys_released.clear()
        self.mouse_buttons.clear()
        self.mouse_pressed.clear()
        self.mouse_released.clear()
        self.scroll_delta = 0.0
        self.text_input = ""

    def end_frame(self) -> None:
        """Clear one-shot state; call after the game has simulated a frame."""
        self.keys_pressed.clear()
        self.keys_released.clear()
        self.mouse_pressed.clear()
        self.mouse_released.clear()
        self.scroll_delta = 0.0
        self.text_input = ""
        self.mouse_delta = Vec2(0, 0)

    # -- feeding events -------------------------------------------------------
    def feed_key_down(self, name: str, repeat: bool = False) -> None:
        key = normalize_key(name)
        if not key:
            return
        if key not in self.keys_down:
            self.keys_pressed.add(key)
            self.keys_down.add(key)
        elif not repeat:
            self.keys_pressed.add(key)

    def feed_key_up(self, name: str) -> None:
        key = normalize_key(name)
        if not key:
            return
        if key in self.keys_down:
            self.keys_down.discard(key)
            self.keys_released.add(key)
        self.keys_pressed.discard(key)

    def feed_mouse_move(self, x: float, y: float) -> None:
        self.mouse_position = Vec2(x, y)
        self.mouse_delta = Vec2(x - self._last_mouse.x, y - self._last_mouse.y)
        self._last_mouse = Vec2(x, y)

    def feed_mouse_down(self, button: int = 0) -> None:
        if button not in self.mouse_buttons:
            self.mouse_buttons.add(button)
            self.mouse_pressed.add(button)

    def feed_mouse_up(self, button: int = 0) -> None:
        if button in self.mouse_buttons:
            self.mouse_buttons.discard(button)
            self.mouse_released.add(button)

    def feed_wheel(self, delta: float) -> None:
        self.scroll_delta += delta

    def feed_mouse_delta(self, dx: float, dy: float) -> None:
        """Relative motion while the pointer is captured."""
        self.mouse_delta = self.mouse_delta + Vec2(dx, dy)

    # -- pointer capture ------------------------------------------------------
    def add_mouse_lock_listener(self, listener) -> None:
        """The view registers here so it can grab the pointer when asked."""
        if listener not in self._mouse_lock_listeners:
            self._mouse_lock_listeners.append(listener)

    def remove_mouse_lock_listener(self, listener) -> None:
        if listener in self._mouse_lock_listeners:
            self._mouse_lock_listeners.remove(listener)

    def lock_mouse(self, locked: bool = True) -> None:
        """Ask for (or give up) pointer capture.  Game code calls this."""
        self.mouse_lock_wanted = bool(locked)
        if not locked:
            self.mouse_locked = False
            self.mouse_delta = Vec2(0, 0)
        self._notify_mouse_lock()

    def unlock_mouse(self) -> None:
        """Release the cursor but remember the game still wants it."""
        if self.mouse_locked:
            self.mouse_locked = False
            self.mouse_delta = Vec2(0, 0)
        self._notify_mouse_lock()

    def set_mouse_locked(self, locked: bool) -> None:
        """Called by the view once it has actually grabbed or freed the cursor."""
        locked = bool(locked)
        if self.mouse_locked == locked:
            return
        self.mouse_locked = locked
        self.mouse_delta = Vec2(0, 0)
        self._last_mouse = self.mouse_position.copy()

    def _notify_mouse_lock(self) -> None:
        for listener in list(self._mouse_lock_listeners):
            try:
                listener()
            except Exception:
                pass

    # -- queries --------------------------------------------------------------
    def key(self, name: str) -> bool:
        return normalize_key(name) in self.keys_down

    get_key = key

    def key_down(self, name: str) -> bool:
        return normalize_key(name) in self.keys_pressed

    get_key_down = key_down

    def key_up(self, name: str) -> bool:
        return normalize_key(name) in self.keys_released

    get_key_up = key_up

    def axis(self, negative: str = "a", positive: str = "d") -> float:
        value = 0.0
        if self.key(negative):
            value -= 1.0
        if self.key(positive):
            value += 1.0
        return value

    def axis2d(self, left="a", right="d", up="w", down="s") -> Vec2:
        return Vec2(self.axis(left, right), self.axis(up, down))

    def any_key(self) -> bool:
        return bool(self.keys_down)

    def mouse_button(self, button: int = 0) -> bool:
        return button in self.mouse_buttons

    get_mouse_button = mouse_button

    def mouse_button_down(self, button: int = 0) -> bool:
        return button in self.mouse_pressed

    def mouse_button_up(self, button: int = 0) -> bool:
        return button in self.mouse_released

    @property
    def mouse_x(self) -> float:
        return self.mouse_position.x

    @property
    def mouse_y(self) -> float:
        return self.mouse_position.y

    def key_list(self) -> List[str]:
        return sorted(self.keys_down)

    def __repr__(self) -> str:
        return f"<Input keys={sorted(self.keys_down)} mouse={self.mouse_position}>"
