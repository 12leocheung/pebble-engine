// Project assets: textures resolved from the project folder, audio from WAVs.

export class AssetStore {
  constructor(root = "") {
    this.root = root.replace(/\/$/, "");
    this.images = new Map();
    this.failing = new Set();
    this.onLoad = null;
    this.audio = null;
    this.baseUrl = new URL(".", document.baseURI).href;
  }

  url(path) {
    if (!path) return null;
    if (/^(https?:|data:|blob:)/i.test(path)) return path;
    return `${this.root.replace(/\/$/, "")}/${path.replace(/^\//, "")}`;
  }

  texture(path) {
    if (!path) return null;
    const cached = this.images.get(path);
    if (cached) return cached.complete ? cached : null;
    if (this.failing.has(path)) return null;
    const image = new Image();
    image.decoding = "async";
    image.onload = () => {
      if (this.onLoad) this.onLoad(path);
    };
    image.onerror = () => {
      this.failing.add(path);
      if (this.onLoad) this.onLoad(path);
    };
    image.src = this.url(path);
    this.images.set(path, image);
    return null;
  }

  textureSize(path) {
    const image = this.texture(path);
    return image ? [image.naturalWidth || image.width, image.naturalHeight || image.height] : [1, 1];
  }

  /** Resolve once every requested texture has loaded (used by tests). */
  async preload(paths) {
    await Promise.all(Array.from(new Set(paths)).filter(Boolean).map((path) => new Promise((resolve) => {
      this.texture(path);
      const image = this.images.get(path);
      if (!image || image.complete) {
        resolve();
        return;
      }
      image.addEventListener("load", () => resolve(), { once: true });
      image.addEventListener("error", () => resolve(), { once: true });
    })));
  }
}
