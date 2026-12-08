// Screen-space UI: canvases, panels, images, text and buttons.
// Ported from pebble/ui.py with the same anchor rules and scale modes.

import { Vec2, Color, Rect, clamp } from "./math.js";
import { Component, registerComponent } from "./scene.js";

const ANCHOR_FACTORS = {
  top_left: [0, 0],
  top_center: [0.5, 0],
  top_right: [1, 0],
  middle_left: [0, 0.5],
  center: [0.5, 0.5],
  middle_right: [1, 0.5],
  bottom_left: [0, 1],
  bottom_center: [0.5, 1],
  bottom_right: [1, 1],
};

export class UIElement extends Component {
  static typeName = "UIElement";
  static PROPS = [
    { name: "anchor", kind: "enum", label: "Anchor", options: Object.keys(ANCHOR_FACTORS) },
    { name: "offset", kind: "vec2", label: "Offset (px)" },
    { name: "size", kind: "vec2", label: "Size (px)", min: 0 },
    { name: "visible", kind: "bool", label: "Visible" },
    { name: "opacity", kind: "float", label: "Opacity", min: 0, max: 1, step: 0.05 },
  ];

  constructor() {
    super();
    this.anchor = "top_left";
    this.offset = new Vec2();
    this.size = new Vec2(200, 80);
    this.visible = true;
    this.opacity = 1;
  }

  resolveRect(area) {
    const [ax, ay] = ANCHOR_FACTORS[this.anchor] || [0, 0];
    return new Rect(
      area.x + area.w * ax + this.offset.x - this.size.x * ax,
      area.y + area.h * ay + this.offset.y - this.size.y * ay,
      this.size.x,
      this.size.y,
    );
  }
}

export class Canvas extends Component {
  static typeName = "Canvas";
  static PROPS = [
    { name: "reference", kind: "vec2", label: "Reference Size", min: 100 },
    { name: "scale_mode", kind: "enum", label: "Scale Mode", options: ["fit_height", "fit_width", "expand", "stretch"] },
    { name: "sorting_order", kind: "int", label: "Sorting Order" },
    { name: "visible", kind: "bool", label: "Visible" },
  ];

  constructor() {
    super();
    this.reference = new Vec2(1920, 1080);
    this.scale_mode = "fit_height";
    this.sorting_order = 0;
    this.visible = true;
  }

  scale(viewport) {
    const refW = Math.max(1, this.reference.x);
    const refH = Math.max(1, this.reference.y);
    const fitW = viewport[0] / refW;
    const fitH = viewport[1] / refH;
    if (this.scale_mode === "fit_width") return [fitW, fitW];
    if (this.scale_mode === "expand") {
      const value = Math.max(fitW, fitH);
      return [value, value];
    }
    if (this.scale_mode === "stretch") return [fitW, fitH];
    return [fitH, fitH];
  }

  transform(viewport) {
    const [sx, sy] = this.scale(viewport);
    return [sx, sy, (viewport[0] - this.reference.x * sx) / 2, (viewport[1] - this.reference.y * sy) / 2];
  }

  toScreenRect(viewport) {
    const [sx, sy, ox, oy] = this.transform(viewport);
    return new Rect(ox, oy, this.reference.x * sx, this.reference.y * sy);
  }
}

export class UIPanel extends UIElement {
  static typeName = "UIPanel";
  static PROPS = [
    ...UIElement.PROPS,
    { name: "color", kind: "color", label: "Color" },
    { name: "border_color", kind: "color", label: "Border Color" },
    { name: "border_width", kind: "float", label: "Border Width", min: 0, max: 40, step: 1 },
    { name: "corner_radius", kind: "float", label: "Corner Radius", min: 0, max: 200, step: 1 },
    { name: "blocks_input", kind: "bool", label: "Blocks Input" },
  ];

  constructor() {
    super();
    this.size = new Vec2(400, 260);
    this.color = Color.fromHex("#1b2230f2");
    this.border_color = Color.fromHex("#2f3d55");
    this.border_width = 0;
    this.corner_radius = 12;
    this.blocks_input = true;
  }
}

export class UIImage extends UIElement {
  static typeName = "UIImage";
  static PROPS = [
    ...UIElement.PROPS,
    { name: "sprite", kind: "asset", label: "Sprite" },
    { name: "color", kind: "color", label: "Tint" },
    { name: "preserve_aspect", kind: "bool", label: "Preserve Aspect" },
    { name: "pixel_art", kind: "bool", label: "Pixel Art" },
    { name: "round_corners", kind: "float", label: "Round Corners", min: 0, max: 400, step: 1 },
  ];

  constructor() {
    super();
    this.size = new Vec2(128, 128);
    this.sprite = "";
    this.color = Color.white();
    this.preserve_aspect = false;
    this.pixel_art = true;
    this.round_corners = 0;
  }
}

export class UIText extends UIElement {
  static typeName = "UIText";
  static PROPS = [
    ...UIElement.PROPS,
    { name: "text", kind: "text", label: "Text" },
    { name: "font", kind: "str", label: "Font" },
    { name: "font_size", kind: "float", label: "Font Size", min: 4, max: 400, step: 1 },
    { name: "color", kind: "color", label: "Color" },
    { name: "bold", kind: "bool", label: "Bold" },
    { name: "italic", kind: "bool", label: "Italic" },
    { name: "align", kind: "enum", label: "Align", options: ["left", "center", "right"] },
    { name: "vertical_align", kind: "enum", label: "Vertical Align", options: ["top", "middle", "bottom"] },
    { name: "wrap", kind: "bool", label: "Word Wrap" },
    { name: "shadow", kind: "bool", label: "Drop Shadow" },
  ];

  constructor() {
    super();
    this.size = new Vec2(600, 60);
    this.text = "Text";
    this.font = "";
    this.font_size = 32;
    this.color = Color.fromHex("#e8eef7");
    this.bold = false;
    this.italic = false;
    this.align = "left";
    this.vertical_align = "top";
    this.wrap = true;
    this.shadow = false;
  }
}

export class UIButton extends UIElement {
  static typeName = "UIButton";
  static PROPS = [
    ...UIElement.PROPS,
    { name: "label", kind: "str", label: "Label" },
    { name: "font_size", kind: "float", label: "Font Size", min: 4, max: 200, step: 1 },
    { name: "normal_color", kind: "color", label: "Normal Color" },
    { name: "hover_color", kind: "color", label: "Hover Color" },
    { name: "pressed_color", kind: "color", label: "Pressed Color" },
    { name: "text_color", kind: "color", label: "Text Color" },
    { name: "corner_radius", kind: "float", label: "Corner Radius", min: 0, max: 200, step: 1 },
    { name: "border_width", kind: "float", label: "Border Width", min: 0, max: 20, step: 0.5 },
    { name: "border_color", kind: "color", label: "Border Color" },
    { name: "interactable", kind: "bool", label: "Interactable" },
  ];

  constructor() {
    super();
    this.size = new Vec2(280, 76);
    this.label = "Play";
    this.font_size = 30;
    this.normal_color = Color.fromHex("#2b3a55");
    this.hover_color = Color.fromHex("#3a5175");
    this.pressed_color = Color.fromHex("#223048");
    this.text_color = Color.fromHex("#eef4ff");
    this.corner_radius = 10;
    this.border_width = 1;
    this.border_color = Color.fromHex("#5b7196");
    this.interactable = true;
    this.hovered = false;
    this.pressed = false;
  }
}

// -- UI system --------------------------------------------------------------

export class UISystem {
  constructor(runtime) {
    this.runtime = runtime;
    this._pressed = null;
    this.enabled = true;
  }

  canvases() {
    const found = [];
    for (const object of this.runtime.scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      const canvas = object.getComponent("Canvas");
      if (canvas && canvas.enabled) found.push([object, canvas]);
    }
    return found.sort((a, b) => a[1].sorting_order - b[1].sorting_order);
  }

  _iterElements(root, parentRect, canvas, output) {
    let element = null;
    for (const component of root.components) {
      if (component instanceof UIElement && component.enabled) {
        element = component;
        break;
      }
    }
    let currentParent = parentRect;
    if (element) {
      const rect = element.resolveRect(parentRect || new Rect(0, 0, canvas.reference.x, canvas.reference.y));
      output.push({ comp: element, canvas, rect, object: root });
      currentParent = rect;
    }
    for (const child of root.children) {
      if (!child.activeInHierarchy) continue;
      this._iterElements(child, currentParent, canvas, output);
    }
  }

  layout() {
    const items = [];
    for (const [object, canvas] of this.canvases()) {
      if (!canvas.visible) continue;
      this._iterElements(object, null, canvas, items);
    }
    return items;
  }

  screenRect(item, viewport) {
    const [sx, sy, ox, oy] = item.canvas.transform(viewport);
    return new Rect(ox + item.rect.x * sx, oy + item.rect.y * sy, item.rect.w * sx, item.rect.h * sy);
  }

  update(dt) {
    if (!this.enabled) return;
    const input = this.runtime.input;
    const viewport = this.runtime.viewport;
    const mouse = input.mousePosition;
    const items = this.layout();
    let target = null;
    for (let index = items.length - 1; index >= 0; index -= 1) {
      const item = items[index];
      if (!(item.comp instanceof UIButton)) continue;
      if (!item.comp.visible || !item.object.activeInHierarchy) continue;
      if (this.screenRect(item, viewport).contains(mouse)) {
        target = item;
        if (item.comp.interactable) break;
      }
    }
    for (const item of items) {
      if (item.comp instanceof UIButton) item.comp.hovered = false;
    }
    if (target && target.comp.interactable) {
      target.comp.hovered = true;
    }
    if (input.mouseButtonDown(0)) {
      this._pressed = target && target.comp.interactable ? target : null;
      if (this._pressed) this._pressed.comp.pressed = true;
    }
    if (input.mouseButtonUp(0)) {
      const released = target && target.comp.interactable ? target : null;
      if (this._pressed) {
        const pressed = this._pressed;
        pressed.comp.pressed = false;
        if (released && released.comp === pressed.comp) this._triggerClick(pressed);
      }
      this._pressed = null;
    }
  }

  _triggerClick(item) {
    for (const component of item.object.components) {
      if (!component.enabled) continue;
      if (component.typeName === "VisualScript" && component.runner) {
        component.runner.dispatch("event_ui_click");
      }
      if (typeof component.onUiClick === "function") component.onUiClick();
    }
  }

  render(ctx, viewport) {
    if (!this.enabled) return;
    const items = this.layout();
    for (const [object, canvas] of this.canvases()) {
      if (!canvas.visible) continue;
      const canvasItems = items.filter((item) => item.canvas === canvas);
      if (!canvasItems.length) continue;
      const [sx, sy, ox, oy] = canvas.transform(viewport);
      ctx.save();
      ctx.translate(ox, oy);
      ctx.scale(sx, sy);
      for (const item of canvasItems) {
        if (!item.comp.visible || !item.object.activeInHierarchy) continue;
        this.drawElement(ctx, item);
      }
      ctx.restore();
    }
  }

  drawElement(ctx, item) {
    const comp = item.comp;
    const rect = item.rect;
    const opacity = clamp(comp.opacity, 0, 1);
    ctx.save();
    if (comp instanceof UIPanel) {
      ctx.globalAlpha = opacity;
      this._roundedRect(ctx, rect, comp.corner_radius);
      ctx.fillStyle = comp.color.css();
      ctx.fill();
      if (comp.border_width > 0) {
        ctx.strokeStyle = comp.border_color.css();
        ctx.lineWidth = comp.border_width;
        ctx.stroke();
      }
    } else if (comp instanceof UIImage) {
      const image = comp.sprite && this.runtime.assets ? this.runtime.assets.texture(comp.sprite) : null;
      if (image) {
        ctx.globalAlpha = opacity * clamp(comp.color.a, 0, 1);
        let target = new Rect(rect.x, rect.y, rect.w, rect.h);
        if (comp.preserve_aspect && image.width && image.height) {
          const ratio = image.width / image.height;
          let height = rect.h;
          let width = height * ratio;
          if (width > rect.w) {
            width = rect.w;
            height = width / ratio;
          }
          target = new Rect(rect.x + (rect.w - width) / 2, rect.y + (rect.h - height) / 2, width, height);
        }
        if (comp.round_corners > 0) {
          ctx.beginPath();
          this._roundedPath(ctx, target, comp.round_corners);
          ctx.clip();
        }
        ctx.imageSmoothingEnabled = !comp.pixel_art;
        ctx.drawImage(image, target.x, target.y, target.w, target.h);
        if (comp.color.r < 0.999 || comp.color.g < 0.999 || comp.color.b < 0.999) {
          ctx.globalCompositeOperation = "multiply";
          ctx.fillStyle = `rgb(${Math.round(comp.color.r * 255)}, ${Math.round(comp.color.g * 255)}, ${Math.round(comp.color.b * 255)})`;
          ctx.fillRect(target.x, target.y, target.w, target.h);
        }
      }
    } else if (comp instanceof UIText) {
      this._drawText(ctx, comp, rect, opacity);
    } else if (comp instanceof UIButton) {
      const color = comp.pressed ? comp.pressed_color : (comp.hovered && comp.interactable ? comp.hover_color : comp.normal_color);
      ctx.globalAlpha = opacity;
      this._roundedRect(ctx, rect, comp.corner_radius);
      ctx.fillStyle = color.css();
      ctx.fill();
      if (comp.border_width > 0) {
        ctx.strokeStyle = comp.border_color.css();
        ctx.lineWidth = comp.border_width;
        ctx.stroke();
      }
      ctx.fillStyle = comp.text_color.css();
      ctx.font = `bold ${comp.font_size}px "Segoe UI", system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(comp.label, rect.x + rect.w / 2, rect.y + rect.h / 2, rect.w - 12);
    }
    ctx.restore();
  }

  _roundedPath(ctx, rect, radius) {
    const r = Math.min(Math.max(0, radius), rect.w / 2, rect.h / 2);
    ctx.beginPath();
    ctx.moveTo(rect.x + r, rect.y);
    ctx.arcTo(rect.x + rect.w, rect.y, rect.x + rect.w, rect.y + rect.h, r);
    ctx.arcTo(rect.x + rect.w, rect.y + rect.h, rect.x, rect.y + rect.h, r);
    ctx.arcTo(rect.x, rect.y + rect.h, rect.x, rect.y, r);
    ctx.arcTo(rect.x, rect.y, rect.x + rect.w, rect.y, r);
    ctx.closePath();
  }

  _roundedRect(ctx, rect, radius) {
    if (radius > 0) this._roundedPath(ctx, rect, radius);
    else ctx.beginPath(), ctx.rect(rect.x, rect.y, rect.w, rect.h);
  }

  _drawText(ctx, comp, rect, opacity) {
    const family = comp.font || '"Segoe UI", system-ui, sans-serif';
    ctx.font = `${comp.italic ? "italic " : ""}${comp.bold ? "bold " : ""}${comp.font_size}px ${family}`;
    ctx.textAlign = comp.align === "center" ? "center" : comp.align === "right" ? "right" : "left";
    ctx.textBaseline = "top";
    const lines = this._wrap(comp.text, comp.wrap ? rect.w : null, ctx);
    const lineHeight = comp.font_size * 1.2;
    const totalHeight = lines.length * lineHeight;
    let y = rect.y;
    if (comp.vertical_align === "middle") y = rect.y + rect.h / 2 - totalHeight / 2;
    else if (comp.vertical_align === "bottom") y = rect.y + rect.h - totalHeight;
    const x = comp.align === "center" ? rect.x + rect.w / 2 : comp.align === "right" ? rect.x + rect.w : rect.x;
    ctx.globalAlpha = opacity;
    ctx.fillStyle = comp.color.css();
    lines.forEach((line, index) => {
      if (comp.shadow) {
        ctx.save();
        ctx.translate(comp.font_size * 0.04, comp.font_size * 0.06);
        ctx.fillStyle = `rgba(0, 0, 0, ${0.45 * comp.color.a})`;
        ctx.fillText(line, x, y + index * lineHeight);
        ctx.restore();
      }
      ctx.fillText(line, x, y + index * lineHeight);
    });
  }

  _wrap(text, maxWidth, ctx) {
    const paragraphs = String(text).split("\n");
    if (!maxWidth) return paragraphs;
    const lines = [];
    for (const paragraph of paragraphs) {
      const words = paragraph.split(" ");
      let current = "";
      for (const word of words) {
        const candidate = current ? `${current} ${word}` : word;
        if (ctx.measureText(candidate).width > maxWidth && current) {
          lines.push(current);
          current = word;
        } else {
          current = candidate;
        }
      }
      lines.push(current);
    }
    return lines;
  }
}

for (const cls of [Canvas, UIPanel, UIImage, UIText, UIButton]) {
  registerComponent(cls.typeName, cls);
}
