"""Engine-wide constants."""

from __future__ import annotations

ENGINE_NAME = "Pebble"
ENGINE_VERSION = "1.0.0"
PROJECT_FORMAT = "pebble.project/1"

#: Sprites/text sizes are authored in pixels; 100 px = 1 world unit.
PIXELS_PER_UNIT = 100.0

DEFAULT_SCENE = "scenes/Main.pebblescene"
DEFAULT_VIEWPORT = (1280, 720)
DEFAULT_GRAVITY = (0.0, 980.0)
