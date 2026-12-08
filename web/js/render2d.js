// Orthographic 2D rendering, ported from pebble/render2d.py.

import { Vec2, Rect, clamp } from "./math.js";

export class CameraView {
  constructor(position = new Vec2(), rotation = 0, orthoHeight = 10, zoom = 1, background = null) {
    this.position = position;
    this.rotation = rotation;
    this.orthoHeight = orthoHeight;
    this.zoom = zoom;
    this.background = background;
  }

  pixelsPerUnit(viewportHeight) {
    return viewportHeight / Math.max(0.0001, this.orthoHeight / Math.max(0.0001, this.zoom));
  }

  visibleSize(viewport) {
    const ppu = this.pixelsPerUnit(viewport[1]);
    return new Vec2(viewport[0] / ppu, viewport[1] / ppu);
  }

  visibleRect(viewport) {
    const size = this.visibleSize(viewport);
    return new Rect(this.position.x - size.x / 2, this.position.y - size.y / 2, size.x, size.y).expanded(0.5);
  }

  worldToScreen(point, viewport) {
    const ppu = this.pixelsPerUnit(viewport[1]);
    const delta = point.sub(this.position).rotated(-this.rotation).scale(ppu);
    return new Vec2(viewport[0] / 2 + delta.x, viewport[1] / 2 + delta.y);
  }

  screenToWorld(point, viewport) {
    const ppu = this.pixelsPerUnit(viewport[1]);
    const delta = new Vec2(point.x - viewport[0] / 2, point.y - viewport[1] / 2).scale(1 / ppu);
    return delta.rotated(this.rotation).add(this.position);
  }
}

export class Renderer2D {
  constructor(assets = null) {
    this.assets = assets;
    this.ctx = null;
    this.camera = new CameraView();
    this.viewport = [1280, 720];
    this.visibleRect = new Rect(-1e6, -1e6, 2e6, 2e6);
    this.drawCalls = 0;
    this._patterns = new Map();
  }

  begin(ctx, viewport, camera, clear = true) {
    this.ctx = ctx;
    this.viewport = [Number(viewport[0]), Number(viewport[1])];
    this.camera = camera;
    this.visibleRect = camera.visibleRect(this.viewport);
    this.drawCalls = 0;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    if (clear) {
      ctx.fillStyle = camera.background ? camera.background.css() : "#151a22";
      ctx.fillRect(0, 0, this.viewport[0], this.viewport[1]);
    }
    this._applyCamera();
  }

  _applyCamera() {
    const ctx = this.ctx;
    const ppu = this.camera.pixelsPerUnit(this.viewport[1]);
    ctx.translate(this.viewport[0] / 2, this.viewport[1] / 2);
    if (this.camera.rotation) ctx.rotate((-this.camera.rotation * Math.PI) / 180);
    ctx.scale(ppu, ppu);
    ctx.translate(-this.camera.position.x, -this.camera.position.y);
  }

  /** Canvas transform matrix from Pebble's (a, b, c, d, tx, ty). */
  applyMatrix(matrix) {
    const [a, b, c, d, tx, ty] = matrix;
    this.ctx.transform(a, c, b, d, tx, ty);
  }

  end() {
    if (this.ctx) this.ctx.restore();
    this.ctx = null;
  }

  _visible(rect) {
    return rect.overlaps(this.visibleRect);
  }

  drawSprite(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.sprite);
    if (!image) return;
    const size = comp.worldSize(assets);
    const rect = new Rect(-size.x / 2, -size.y / 2, size.x, size.y);
    const world = comp.transform.worldPosition;
    if (!this._visible(new Rect(world.x - size.x, world.y - size.y, size.x * 2, size.y * 2))) return;

    const ctx = this.ctx;
    const matrix = comp.transform.worldMatrix();
    ctx.save();
    this.applyMatrix(matrix);
    const width = size.x / 100;
    const height = size.y / 100;
    const left = -width * comp.pivot.x;
    const top = -height * comp.pivot.y;
    const alpha = clamp(comp.color.a, 0, 1);
    ctx.globalAlpha = alpha;
    if (comp.flip_x || comp.flip_y) {
      ctx.translate(left + width / 2, top + height / 2);
      ctx.scale(comp.flip_x ? -1 : 1, comp.flip_y ? -1 : 1);
      ctx.translate(-(left + width / 2), -(top + height / 2));
    }
    if (comp.draw_mode === "sliced" && width > 0 && height > 0) {
      this._drawSliced(image, left, top, width, height, comp.slice_border / 100);
    } else if (comp.draw_mode === "tiled") {
      const pattern = this._pattern(image);
      ctx.fillStyle = pattern;
      ctx.save();
      ctx.translate(left, top);
      ctx.fillRect(0, 0, width, height);
      ctx.restore();
    } else {
      ctx.drawImage(image, left, top, width, height);
    }
    if (comp.color.r < 0.999 || comp.color.g < 0.999 || comp.color.b < 0.999) {
      ctx.globalCompositeOperation = "multiply";
      ctx.fillStyle = `rgb(${Math.round(clamp(comp.color.r, 0, 1) * 255)}, ${Math.round(clamp(comp.color.g, 0, 1) * 255)}, ${Math.round(clamp(comp.color.b, 0, 1) * 255)})`;
      ctx.fillRect(left, top, width, height);
    }
    ctx.restore();
    this.drawCalls += 1;
  }

  _pattern(image) {
    const cached = this._patterns.get(image.src);
    if (cached) return cached;
    const pattern = this.ctx.createPattern(image, "repeat");
    this._patterns.set(image.src, pattern);
    return pattern;
  }

  _drawSliced(image, x, y, width, height, border) {
    const ctx = this.ctx;
    const sourceBorder = border * 100;
    const b = Math.min(Math.max(0, sourceBorder), Math.min(image.width, image.height) / 2);
    const dstB = Math.min(border, width / 2, height / 2);
    const slicesX = [[0, b, x, dstB], [b, image.width - b * 2, x + dstB, width - dstB * 2], [image.width - b, b, x + width - dstB, dstB]];
    const slicesY = [[0, b, y, dstB], [b, image.height - b * 2, y + dstB, height - dstB * 2], [image.height - b, b, y + height - dstB, dstB]];
    for (const [sx, sw, dx, dw] of slicesX) {
      for (const [sy, sh, dy, dh] of slicesY) {
        if (sw <= 0 || sh <= 0 || dw <= 0 || dh <= 0) continue;
        ctx.drawImage(image, sx, sy, sw, sh, dx, dy, dw, dh);
      }
    }
  }

  drawParticles(comp, assets) {
    if (!assets || !comp.particles.length) return;
    const image = assets.texture(comp.texture);
    if (!image) return;
    const ctx = this.ctx;
    const matrix = comp.transform.worldMatrix();
    for (const particle of comp.particles) {
      const color = comp.particleColor(particle);
      const size = comp.particleSize(particle) / 100;
      if (size <= 0 || color.a <= 0.01) continue;
      ctx.save();
      if (comp.local_space) {
        this.applyMatrix(matrix);
      } else {
        ctx.translate(particle.position.x, particle.position.y);
      }
      ctx.rotate((particle.rotation * Math.PI) / 180);
      ctx.globalAlpha = clamp(color.a, 0, 1);
      ctx.drawImage(image, -size / 2, -size / 2, size, size);
      ctx.restore();
      this.drawCalls += 1;
    }
  }

  drawShape(comp) {
    if (!comp.visible) return;
    const ctx = this.ctx;
    ctx.save();
    this.applyMatrix(comp.transform.worldMatrix());
    const color = comp.color;
    ctx.globalAlpha = clamp(color.a, 0, 1);
    ctx.fillStyle = color.css();
    ctx.strokeStyle = color.css();
    ctx.lineWidth = comp.line_width / 100;
    if (comp.shape === "circle") {
      ctx.beginPath();
      ctx.arc(0, 0, comp.radius, 0, Math.PI * 2);
      if (comp.filled) ctx.fill();
      else ctx.stroke();
    } else if (comp.shape === "line") {
      ctx.beginPath();
      ctx.moveTo(-comp.size.x / 2, 0);
      ctx.lineTo(comp.size.x / 2, 0);
      ctx.stroke();
    } else if (comp.shape === "polygon") {
      ctx.beginPath();
      (comp.points || []).forEach((point, index) => {
        if (index === 0) ctx.moveTo(point.x, point.y);
        else ctx.lineTo(point.x, point.y);
      });
      ctx.closePath();
      if (comp.filled) ctx.fill();
      else ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.rect(-comp.size.x / 2, -comp.size.y / 2, comp.size.x, comp.size.y);
      if (comp.filled) ctx.fill();
      else ctx.stroke();
    }
    ctx.restore();
    this.drawCalls += 1;
  }

  drawText(comp) {
    if (!comp.visible || !comp.text) return;
    const ctx = this.ctx;
    const matrix = comp.transform.worldMatrix();
    ctx.save();
    this.applyMatrix(matrix);
    const size = comp.size / 100;
    const family = comp.font || '"Segoe UI", system-ui, sans-serif';
    ctx.font = `${comp.italic ? "italic " : ""}${comp.bold ? "bold " : ""}${size}px ${family}`;
    ctx.fillStyle = comp.color.css();
    ctx.textBaseline = "middle";
    ctx.textAlign = comp.align === "center" ? "center" : comp.align === "right" ? "right" : "left";
    const lines = this._wrapText(String(comp.text), comp.width > 0 ? comp.width / 100 : null, ctx);
    ctx.textAlign = comp.align === "center" ? "center" : comp.align === "right" ? "right" : "left";
    const lineHeight = size * comp.line_spacing;
    lines.forEach((line, index) => {
      ctx.fillText(line, 0, (index - (lines.length - 1) / 2) * lineHeight);
    });
    ctx.restore();
    this.drawCalls += 1;
  }

  _wrapText(text, maxWidth, ctx) {
    const paragraphs = text.split("\n");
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

  drawTilemap(comp, assets) {
    if (!comp.visible || !assets) return;
    const image = assets.texture(comp.tileset);
    if (!image) return;
    const ctx = this.ctx;
    const columns = Math.max(1, Math.floor(image.width / comp.tile_width));
    const tileW = comp.tile_width / 100;
    const tileH = comp.tile_height / 100;
    ctx.save();
    this.applyMatrix(comp.transform.worldMatrix());
    for (let row = 0; row < comp.data.length; row += 1) {
      for (let column = 0; column < comp.data[row].length; column += 1) {
        const value = Number(comp.data[row][column]) || 0;
        if (value <= 0) continue;
        const index = value - 1;
        const sx = (index % columns) * comp.tile_width;
        const sy = Math.floor(index / columns) * comp.tile_height;
        if (sy >= image.height) continue;
        ctx.drawImage(
          image, sx, sy, comp.tile_width, comp.tile_height,
          column * tileW, row * tileH, tileW, tileH,
        );
        this.drawCalls += 1;
      }
    }
    ctx.restore();
  }
}
