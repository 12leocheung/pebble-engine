"""Vector text shaping shared by the world renderer and the UI layer.

Text is converted to QPainterPaths so it stays crisp at any camera zoom,
rotates with objects, and can be tinted/outlined.  Layouts are cached by
their inputs because repainting happens every frame.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath, QFontDatabase

__all__ = ["TextLayout", "layout_text", "resolve_font_family", "default_font_family"]

_CACHE: Dict[tuple, "TextLayout"] = {}
_CACHE_LIMIT = 512
_DEFAULT_FAMILY: Optional[str] = None
_FONTS_READY = False


def ensure_fonts() -> None:
    """Register a usable font when Qt has no font directory (portable builds)."""
    global _FONTS_READY
    if _FONTS_READY:
        return
    _FONTS_READY = True
    try:
        if QFontDatabase.families():
            return
        candidates = [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
        for path in candidates:
            if os.path.exists(path):
                QFontDatabase.addApplicationFont(path)
                if QFontDatabase.families():
                    break
    except Exception:
        pass


def default_font_family() -> str:
    global _DEFAULT_FAMILY
    if _DEFAULT_FAMILY is None:
        ensure_fonts()
        available = set(QFontDatabase.families())
        for candidate in ("Segoe UI", "Inter", "Arial", "DejaVu Sans", "Noto Sans"):
            if candidate in available:
                _DEFAULT_FAMILY = candidate
                break
        else:
            _DEFAULT_FAMILY = QFont().family() or "Sans Serif"
    return _DEFAULT_FAMILY


def resolve_font_family(family: str) -> str:
    if not family or family in ("Default", "default"):
        return default_font_family()
    ensure_fonts()
    available = set(QFontDatabase.families())
    if family in available:
        return family
    for candidate in (family, "Segoe UI", "Arial", "DejaVu Sans"):
        if candidate in available:
            return candidate
    return default_font_family()


@dataclass
class TextLayout:
    lines: List[QPainterPath] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0
    line_height: float = 0.0
    font_px: int = 16

    def __repr__(self) -> str:
        return f"<TextLayout {len(self.lines)} lines {self.width:.0f}x{self.height:.0f}>"


def _wrap_lines(text: str, metrics: QFontMetricsF, wrap_width: Optional[float]) -> List[str]:
    raw_lines = str(text).split("\n")
    if not wrap_width or wrap_width <= 1:
        return raw_lines
    wrapped: List[str] = []
    for line in raw_lines:
        if not line:
            wrapped.append("")
            continue
        if metrics.horizontalAdvance(line) <= wrap_width:
            wrapped.append(line)
            continue
        words = line.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if current and metrics.horizontalAdvance(candidate) > wrap_width:
                wrapped.append(current)
                current = word
            else:
                current = candidate
        if current:
            wrapped.append(current)
    return wrapped


def layout_text(
    text: str,
    family: str = "",
    pixel_size: float = 32,
    bold: bool = False,
    italic: bool = False,
    wrap_width: Optional[float] = None,
    align: str = "left",
    line_spacing: float = 1.15,
) -> TextLayout:
    """Shape text into one QPainterPath per line.

    ``align`` is applied by offsetting the paths relative to a shared origin
    so callers can draw at (0, 0) using the layout's left/top box.
    """
    font_px = max(1, int(round(pixel_size)))
    key = (
        str(text), resolve_font_family(family), font_px, bool(bold), bool(italic),
        round(float(wrap_width or 0), 1), align, round(line_spacing, 3),
    )
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    family_name = resolve_font_family(family)
    font = QFont(family_name)
    font.setPixelSize(font_px)
    font.setBold(bool(bold))
    font.setItalic(bool(italic))
    metrics = QFontMetricsF(font)
    line_height = metrics.height() * line_spacing
    lines = _wrap_lines(text, metrics, wrap_width)

    layout = TextLayout(font_px=font_px, line_height=line_height)
    max_width = 0.0
    for index, line in enumerate(lines):
        path = QPainterPath()
        path.addText(0.0, 0.0, font, line)
        width = metrics.horizontalAdvance(line)
        max_width = max(max_width, width)
        if align == "center":
            path.translate(-width / 2.0, index * line_height)
        elif align == "right":
            path.translate(-width, index * line_height)
        else:
            path.translate(0.0, index * line_height)
        layout.lines.append(path)
    layout.width = max_width
    layout.height = max(0.0, (len(lines) - 1) * line_height + metrics.height())
    layout.ascent = metrics.ascent()  # type: ignore[attr-defined]

    if len(_CACHE) > _CACHE_LIMIT:
        _CACHE.clear()
    _CACHE[key] = layout
    return layout
