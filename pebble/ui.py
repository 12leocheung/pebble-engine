"""Screen-space UI: canvases, panels, images, text and buttons.

UI is resolution independent: a Canvas defines a reference resolution and a
scale mode, and all children are laid out in reference pixels.  Elements
anchor to their parent (or the canvas), so menus and HUDs stay correct on any
window size.

This layer is intentionally flat-ish (anchored rects, no flexbox) which is
predictable for beginners and enough for real menus/HUDs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap

from .component_registry import register_component
from .math2d import Color, Rect, Vec2, clamp
from .scene import Component, Property
from .textutil import layout_text

__all__ = [
    "UIElement", "Canvas", "UIPanel", "UIImage", "UIText", "UIButton",
    "UISystem", "ANCHORS",
]

ANCHORS = [
    "top_left", "top_center", "top_right",
    "middle_left", "center", "middle_right",
    "bottom_left", "bottom_center", "bottom_right",
]

_ANCHOR_FACTORS = {
    "top_left": (0.0, 0.0),
    "top_center": (0.5, 0.0),
    "top_right": (1.0, 0.0),
    "middle_left": (0.0, 0.5),
    "center": (0.5, 0.5),
    "middle_right": (1.0, 0.5),
    "bottom_left": (0.0, 1.0),
    "bottom_center": (0.5, 1.0),
    "bottom_right": (1.0, 1.0),
}


class UIElement(Component):
    type_name = "UIElement"
    label = "UI Element"
    category = "UI"
    icon = "ui"
    PROPS = [
        Property("anchor", "enum", "top_left", "Anchor", options=ANCHORS),
        Property("offset", "vec2", Vec2(0, 0), "Offset (px)"),
        Property("size", "vec2", Vec2(200, 80), "Size (px)", min=0),
        Property("visible", "bool", True, "Visible"),
        Property("opacity", "float", 1.0, "Opacity", min=0.0, max=1.0, step=0.05),
    ]

    def __init__(self):
        super().__init__()
        self.anchor = "top_left"
        self.offset = Vec2(0, 0)
        self.size = Vec2(200, 80)
        self.visible = True
        self.opacity = 1.0

    def resolve_rect(self, area: Rect) -> Rect:
        ax, ay = _ANCHOR_FACTORS.get(self.anchor, (0.0, 0.0))
        x = area.x + area.w * ax + self.offset.x - self.size.x * ax
        y = area.y + area.h * ay + self.offset.y - self.size.y * ay
        return Rect(x, y, self.size.x, self.size.y)


@register_component(category="UI")
class Canvas(Component):
    type_name = "Canvas"
    label = "Canvas"
    icon = "canvas"
    category = "UI"
    PROPS = [
        Property("reference", "vec2", Vec2(1920, 1080), "Reference Size", min=100),
        Property("scale_mode", "enum", "fit_height", "Scale Mode",
                 options=["fit_height", "fit_width", "expand", "stretch"]),
        Property("sorting_order", "int", 0, "Sorting Order"),
        Property("visible", "bool", True, "Visible"),
    ]

    def __init__(self):
        super().__init__()
        self.reference = Vec2(1920, 1080)
        self.scale_mode = "fit_height"
        self.sorting_order = 0
        self.visible = True

    def scale(self, viewport: Tuple[float, float]) -> Tuple[float, float]:
        width, height = viewport
        ref_w = max(1.0, self.reference.x)
        ref_h = max(1.0, self.reference.y)
        fit_w = width / ref_w
        fit_h = height / ref_h
        if self.scale_mode == "fit_width":
            return fit_w, fit_w
        if self.scale_mode == "expand":
            value = max(fit_w, fit_h)
            return value, value
        if self.scale_mode == "stretch":
            return fit_w, fit_h
        return fit_h, fit_h

    def transform(self, viewport: Tuple[float, float]) -> Tuple[float, float, float, float]:
        sx, sy = self.scale(viewport)
        offset_x = (viewport[0] - self.reference.x * sx) / 2.0
        offset_y = (viewport[1] - self.reference.y * sy) / 2.0
        return sx, sy, offset_x, offset_y

    def to_canvas_point(self, screen: Vec2, viewport: Tuple[float, float]) -> Vec2:
        sx, sy, ox, oy = self.transform(viewport)
        return Vec2((screen.x - ox) / max(sx, 1e-6), (screen.y - oy) / max(sy, 1e-6))

    def to_screen_rect(self, viewport: Tuple[float, float]) -> Rect:
        sx, sy, ox, oy = self.transform(viewport)
        return Rect(ox, oy, self.reference.x * sx, self.reference.y * sy)


@register_component(category="UI")
class UIPanel(UIElement):
    type_name = "UIPanel"
    label = "UI Panel"
    icon = "panel"
    category = "UI"
    PROPS = UIElement.PROPS + [
        Property("color", "color", Color.from_hex("#1b2230f2"), "Color"),
        Property("border_color", "color", Color.from_hex("#2f3d55"), "Border Color"),
        Property("border_width", "float", 0.0, "Border Width", min=0.0, max=40.0, step=1.0),
        Property("corner_radius", "float", 12.0, "Corner Radius", min=0.0, max=200.0, step=1.0),
        Property("blocks_input", "bool", True, "Blocks Input"),
    ]

    def __init__(self):
        super().__init__()
        self.size = Vec2(400, 260)
        self.color = Color.from_hex("#1b2230f2")
        self.border_color = Color.from_hex("#2f3d55")
        self.border_width = 0.0
        self.corner_radius = 12.0
        self.blocks_input = True


@register_component(category="UI")
class UIImage(UIElement):
    type_name = "UIImage"
    label = "UI Image"
    icon = "image"
    category = "UI"
    PROPS = UIElement.PROPS + [
        Property("sprite", "asset", "", "Sprite", asset_type="texture"),
        Property("color", "color", Color.white(), "Tint"),
        Property("preserve_aspect", "bool", False, "Preserve Aspect"),
        Property("pixel_art", "bool", True, "Pixel Art"),
        Property("round_corners", "float", 0.0, "Round Corners", min=0.0, max=400.0, step=1.0),
    ]

    def __init__(self):
        super().__init__()
        self.size = Vec2(128, 128)
        self.sprite = ""
        self.color = Color.white()
        self.preserve_aspect = False
        self.pixel_art = True
        self.round_corners = 0.0


@register_component(category="UI")
class UIText(UIElement):
    type_name = "UIText"
    label = "UI Text"
    icon = "text"
    category = "UI"
    PROPS = UIElement.PROPS + [
        Property("text", "text", "Text", "Text"),
        Property("font", "str", "", "Font"),
        Property("font_size", "float", 32.0, "Font Size", min=4.0, max=400.0, step=1.0),
        Property("color", "color", Color.from_hex("#e8eef7"), "Color"),
        Property("bold", "bool", False, "Bold"),
        Property("italic", "bool", False, "Italic"),
        Property("align", "enum", "left", "Align", options=["left", "center", "right"]),
        Property("vertical_align", "enum", "top", "Vertical Align", options=["top", "middle", "bottom"]),
        Property("wrap", "bool", True, "Word Wrap"),
        Property("shadow", "bool", False, "Drop Shadow"),
    ]

    def __init__(self):
        super().__init__()
        self.size = Vec2(600, 60)
        self.text = "Text"
        self.font = ""
        self.font_size = 32.0
        self.color = Color.from_hex("#e8eef7")
        self.bold = False
        self.italic = False
        self.align = "left"
        self.vertical_align = "top"
        self.wrap = True
        self.shadow = False


@register_component(category="UI")
class UIButton(UIElement):
    type_name = "UIButton"
    label = "UI Button"
    icon = "button"
    category = "UI"
    PROPS = UIElement.PROPS + [
        Property("label", "str", "Play", "Label"),
        Property("font_size", "float", 30.0, "Font Size", min=4.0, max=200.0, step=1.0),
        Property("normal_color", "color", Color.from_hex("#2b3a55"), "Normal Color"),
        Property("hover_color", "color", Color.from_hex("#3a5175"), "Hover Color"),
        Property("pressed_color", "color", Color.from_hex("#223048"), "Pressed Color"),
        Property("text_color", "color", Color.from_hex("#eef4ff"), "Text Color"),
        Property("corner_radius", "float", 10.0, "Corner Radius", min=0.0, max=200.0, step=1.0),
        Property("border_width", "float", 1.0, "Border Width", min=0.0, max=20.0, step=0.5),
        Property("border_color", "color", Color.from_hex("#5b7196"), "Border Color"),
        Property("interactable", "bool", True, "Interactable"),
    ]

    def __init__(self):
        super().__init__()
        self.size = Vec2(280, 76)
        self.label = "Play"
        self.font_size = 30.0
        self.normal_color = Color.from_hex("#2b3a55")
        self.hover_color = Color.from_hex("#3a5175")
        self.pressed_color = Color.from_hex("#223048")
        self.text_color = Color.from_hex("#eef4ff")
        self.corner_radius = 10.0
        self.border_width = 1.0
        self.border_color = Color.from_hex("#5b7196")
        self.interactable = True
        # Runtime-only UI state
        self.hovered = False
        self.pressed = False


# ---------------------------------------------------------------------------
# UI system
# ---------------------------------------------------------------------------

@dataclass
class _UIItem:
    comp: UIElement
    canvas: Canvas
    rect: Rect
    game_object: object
    screen_rect: Rect


def _qcolor(color: Color, opacity: float = 1.0) -> QColor:
    return QColor.fromRgbF(
        clamp(color.r, 0, 1), clamp(color.g, 0, 1), clamp(color.b, 0, 1),
        clamp(color.a * opacity, 0, 1),
    )


class UISystem:
    def __init__(self, runtime):
        self.runtime = runtime
        self._pressed_button = None
        self._hovered_button = None
        self.enabled = True

    # -- collection -----------------------------------------------------------
    def canvases(self) -> List[tuple]:
        found = []
        scene = self.runtime.scene
        if scene is None:
            return found
        for obj in scene.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            canvas = obj.get_component(Canvas)
            if canvas is not None and canvas.enabled:
                found.append((obj, canvas))
        found.sort(key=lambda item: item[1].sorting_order)
        return found

    def _iter_elements(self, root, parent_rect: Optional[Rect], canvas, output: List[_UIItem]):
        element = None
        for comp in root.components:
            if isinstance(comp, UIElement) and comp.enabled:
                element = comp
                break
        current_parent = parent_rect
        if element is not None:
            rect = element.resolve_rect(parent_rect if parent_rect is not None
                                        else Rect(0, 0, canvas.reference.x, canvas.reference.y))
            output.append(_UIItem(element, canvas, rect, root, Rect()))
            current_parent = rect
        for child in root.children:
            if not child.active_in_hierarchy:
                continue
            self._iter_elements(child, current_parent, canvas, output)

    def layout(self) -> List[_UIItem]:
        items: List[_UIItem] = []
        for obj, canvas in self.canvases():
            if not canvas.visible:
                continue
            self._iter_elements(obj, None, canvas, items)
            # The canvas's own UIElement (if any) is not drawn; canvas is a container.
        return items

    # -- update ---------------------------------------------------------------
    def update(self, dt: float) -> None:
        if not self.enabled:
            return
        runtime = self.runtime
        viewport = runtime.viewport
        mouse = runtime.input.mouse_position
        items = self.layout()
        clip = runtime.input

        # Hit test topmost first.
        target = None
        for item in reversed(items):
            if isinstance(item.comp, UIButton):
                screen_rect = self._screen_rect(item, viewport)
                if not item.comp.visible or not item.game_object.active_in_hierarchy:
                    continue
                if _point_in_rect(mouse, screen_rect):
                    target = item
                    if item.comp.interactable:
                        break
        for item in items:
            if isinstance(item.comp, UIButton):
                item.comp.hovered = False
        if target is not None and target.comp.interactable:
            target.comp.hovered = True
            clip.mouse_consumed = True

        if clip.mouse_button_down(0):
            self._pressed_button = target if (target and target.comp.interactable) else None
            if self._pressed_button is not None:
                self._pressed_button.comp.pressed = True
        if clip.mouse_button_up(0):
            released_on = target if (target and target.comp.interactable) else None
            if self._pressed_button is not None:
                button_item = self._pressed_button
                if button_item.comp is not None:
                    button_item.comp.pressed = False
                if released_on is not None and released_on.comp is button_item.comp:
                    self._trigger_click(button_item)
            self._pressed_button = None

    def _trigger_click(self, item: _UIItem) -> None:
        runtime = self.runtime
        runtime.input.mouse_consumed = True
        for comp in item.game_object.components:
            if comp.enabled and hasattr(comp, "on_ui_click"):
                try:
                    comp.on_ui_click()
                except Exception as exc:
                    runtime.report_error(f"UI click error: {exc}")

    def _screen_rect(self, item: _UIItem, viewport) -> Rect:
        sx, sy, ox, oy = item.canvas.transform(viewport)
        return Rect(
            ox + item.rect.x * sx,
            oy + item.rect.y * sy,
            item.rect.w * sx,
            item.rect.h * sy,
        )

    # -- render ---------------------------------------------------------------
    def render(self, painter: QPainter, viewport) -> None:
        if not self.enabled:
            return
        items = self.layout()
        canvases = {id(item.canvas): item.canvas for item in items}
        for obj, canvas in self.canvases():
            if not canvas.visible:
                continue
            sx, sy, ox, oy = canvas.transform(viewport)
            canvas_items = [i for i in items if i.canvas is canvas]
            if not canvas_items:
                continue
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.translate(ox, oy)
            painter.scale(sx, sy)
            for item in canvas_items:
                if not item.comp.visible or not item.game_object.active_in_hierarchy:
                    continue
                self._draw_element(painter, item)
            painter.restore()

    def _draw_element(self, painter: QPainter, item: _UIItem) -> None:
        comp = item.comp
        rect = QRectF(item.rect.x, item.rect.y, item.rect.w, item.rect.h)
        opacity = clamp(comp.opacity, 0.0, 1.0)
        if isinstance(comp, UIPanel):
            painter.setOpacity(opacity)
            if comp.corner_radius > 0:
                painter.setPen(Qt.NoPen if comp.border_width <= 0 else
                               QPen(_qcolor(comp.border_color, opacity), comp.border_width))
                painter.setBrush(QBrush(_qcolor(comp.color, opacity)))
                painter.drawRoundedRect(rect, comp.corner_radius, comp.corner_radius)
            else:
                painter.fillRect(rect, _qcolor(comp.color, opacity))
                if comp.border_width > 0:
                    painter.setPen(QPen(_qcolor(comp.border_color, opacity), comp.border_width))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawRect(rect)
        elif isinstance(comp, UIImage):
            assets = self.runtime.assets
            if assets is not None and comp.sprite:
                pixmap = assets.texture(comp.sprite)
                if not pixmap.isNull():
                    painter.setOpacity(opacity * clamp(comp.color.a, 0, 1))
                    painter.setRenderHint(QPainter.SmoothPixmapTransform, not comp.pixel_art)
                    target = rect
                    if comp.preserve_aspect and pixmap.width() and pixmap.height():
                        ratio = pixmap.width() / pixmap.height()
                        target_h = rect.height()
                        target_w = target_h * ratio
                        if target_w > rect.width():
                            target_w = rect.width()
                            target_h = target_w / ratio
                        target = QRectF(
                            rect.center().x() - target_w / 2,
                            rect.center().y() - target_h / 2,
                            target_w, target_h,
                        )
                    if comp.round_corners > 0:
                        path = _rounded_path(rect, comp.round_corners)
                        painter.save()
                        painter.setClipPath(path)
                        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
                        painter.restore()
                    else:
                        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
                    if comp.color.r < 1.0 or comp.color.g < 1.0 or comp.color.b < 1.0:
                        painter.save()
                        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
                        painter.fillRect(target, _qcolor(Color(comp.color.r, comp.color.g, comp.color.b, 1.0)))
                        painter.restore()
        elif isinstance(comp, UIText):
            self._draw_text(painter, comp, item.rect, opacity)
        elif isinstance(comp, UIButton):
            color = comp.normal_color
            if comp.pressed:
                color = comp.pressed_color
            elif comp.hovered and comp.interactable:
                color = comp.hover_color
            painter.setOpacity(opacity)
            painter.setPen(QPen(_qcolor(comp.border_color, opacity), max(0.0, comp.border_width))
                           if comp.border_width > 0 else Qt.NoPen)
            painter.setBrush(QBrush(_qcolor(color, opacity)))
            painter.drawRoundedRect(rect, comp.corner_radius, comp.corner_radius)
            layout = layout_text(comp.label, "", comp.font_size, True, False,
                                 None, "center")
            text_y = rect.center().y() - layout.height / 2.0
            painter.save()
            painter.translate(rect.center().x(), text_y)
            painter.setOpacity(opacity)
            painter.fillPath(layout.lines[0] if layout.lines else layout_path_empty(), Qt.NoBrush)
            for path in layout.lines:
                painter.fillPath(path, QBrush(_qcolor(comp.text_color, opacity)))
            painter.restore()

    def _draw_text(self, painter: QPainter, comp: UIText, rect: Rect, opacity: float) -> None:
        wrap = rect.w if comp.wrap else None
        layout = layout_text(comp.text, comp.font, comp.font_size, comp.bold, comp.italic,
                             wrap, comp.align, 1.2)
        x = rect.x
        if comp.align == "center":
            x = rect.x + rect.w / 2.0
        elif comp.align == "right":
            x = rect.x + rect.w
        baseline = layout.ascent
        y = rect.y + baseline
        if comp.vertical_align == "middle":
            y = rect.y + rect.h / 2.0 - layout.height / 2.0 + baseline
        elif comp.vertical_align == "bottom":
            y = rect.y + rect.h - layout.height + baseline
        painter.save()
        painter.translate(x, y)
        painter.setOpacity(opacity)
        if comp.shadow:
            for path in layout.lines:
                painter.save()
                painter.translate(comp.font_size * 0.04, comp.font_size * 0.06)
                painter.fillPath(path, QBrush(_qcolor(Color(0, 0, 0, 0.45 * comp.color.a))))
                painter.restore()
        brush = QBrush(_qcolor(comp.color))
        for path in layout.lines:
            painter.fillPath(path, brush)
        painter.restore()


def layout_path_empty():
    from PySide6.QtGui import QPainterPath

    return QPainterPath()


def _rounded_path(rect: QRectF, radius: float):
    from PySide6.QtGui import QPainterPath

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _point_in_rect(point: Vec2, rect: Rect) -> bool:
    return (rect.left <= point.x <= rect.right) and (rect.top <= point.y <= rect.bottom)
