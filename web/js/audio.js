// Web Audio playback for project .wav clips.

export class AudioSystem {
  constructor(assets) {
    this.assets = assets;
    this.context = null;
    this.buffers = new Map();
    this.pending = new Map();
    this.volume = 1;
    this.muted = false;
    this.playing = new Set();
  }

  ensureContext() {
    if (this.context) return this.context;
    if (typeof window === "undefined") return null;
    const Ctor = window.AudioContext || window.webkitAudioContext;
    if (!Ctor) return null;
    this.context = new Ctor();
    return this.context;
  }

  resume() {
    const context = this.ensureContext();
    if (context && context.state === "suspended") context.resume();
  }

  async buffer(path) {
    if (this.buffers.has(path)) return this.buffers.get(path);
    if (this.pending.has(path)) return this.pending.get(path);
    const context = this.ensureContext();
    if (!context || !path) return null;
    const request = fetch(this.assets.url(path))
      .then((response) => (response.ok ? response.arrayBuffer() : null))
      .then((data) => (data ? context.decodeAudioData(data) : null))
      .then((buffer) => {
        this.pending.delete(path);
        if (buffer) this.buffers.set(path, buffer);
        return buffer;
      })
      .catch(() => {
        this.pending.delete(path);
        return null;
      });
    this.pending.set(path, request);
    return request;
  }

  play(path, volume = 1, loop = false) {
    if (!path || this.muted) return null;
    const context = this.ensureContext();
    if (!context) return null;
    const handle = {
      source: null,
      stop: () => {
        if (handle.source) {
          try { handle.source.stop(); } catch (error) { /* already stopped */ }
          handle.source = null;
        }
        this.playing.delete(handle);
      },
    };
    this.playing.add(handle);
    this.buffer(path).then((buffer) => {
      if (!buffer || !this.playing.has(handle)) return;
      const source = context.createBufferSource();
      const gain = context.createGain();
      source.buffer = buffer;
      source.loop = !!loop;
      gain.gain.value = Math.max(0, Math.min(1, volume)) * this.volume;
      source.connect(gain).connect(context.destination);
      source.onended = () => this.playing.delete(handle);
      source.start();
      handle.source = source;
    });
    return handle;
  }

  stopAll() {
    for (const handle of Array.from(this.playing)) handle.stop();
    this.playing.clear();
  }
}
