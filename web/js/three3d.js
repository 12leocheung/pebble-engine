// three.js viewport for 3D scenes.
//
// The canvas painter still draws sprites, text, particles and the UI, but solid
// geometry goes through three.js: a real depth buffer instead of a sorted
// painter's queue, so a terrace hides whatever stands behind it from every
// angle, plus shadow maps and per-pixel fog.
//
// Geometry is built from the engine's own `Renderer3D.meshFaces`, so a box,
// floor, cylinder, wedge and pyramid all keep the sizes, pivots and rotations
// the editor shows. Triangles arrive in world space and the mesh sits at the
// origin, which keeps the update cheap: an object that has not moved does not
// upload anything.

import { Color } from "./math.js";
import { Renderer3D } from "./render3d.js";

const THREE_PATH = "../vendor/three.module.min.js";

export class Three3D {
  constructor(canvas) {
    this.canvas = canvas || null;
    this.ready = false;
    this.failed = false;
    this.error = null;
    this.drawCalls = 0;
    this._meshes = new Map();
    this._loader = null;
    this._signature = "";
  }

  // three.js is a 670 KB module: load it once, on first use, so a 2D project
  // never pays for it.
  load() {
    if (!this._loader) {
      this._loader = import(THREE_PATH)
        .then((THREE) => {
          this._init(THREE);
          return this;
        })
        .catch((error) => {
          this.failed = true;
          this.error = String(error && error.message ? error.message : error);
          return this;
        });
    }
    return this._loader;
  }

  _init(THREE) {
    this.THREE = THREE;
    this.renderer = new THREE.WebGLRenderer({
      canvas: this.canvas || undefined,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(1);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;

    // The canvas painter strokes every face, which is what gives the engine its
    // crisp look; the WebGL meshes get the same edge lines.
    this.edgeMaterial = new THREE.LineBasicMaterial({ color: 0x0a1220 });

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(60, 16 / 9, 0.08, 1200);
    this.ambient = new THREE.AmbientLight(0xffffff, 0.42);
    this.scene.add(this.ambient);

    this.sun = new THREE.DirectionalLight(0xffffff, 0.6);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    const shadow = this.sun.shadow.camera;
    shadow.left = -48;
    shadow.right = 48;
    shadow.top = 48;
    shadow.bottom = -48;
    shadow.near = 0.5;
    shadow.far = 220;
    shadow.updateProjectionMatrix();
    this.sun.shadow.bias = -0.0006;
    this.scene.add(this.sun);
    this.sunTarget = new THREE.Object3D();
    this.scene.add(this.sunTarget);
    this.sun.target = this.sunTarget;

    if (!this.canvas) this.canvas = this.renderer.domElement;
    this._faceReader = new Renderer3D(null);
    this.ready = true;
  }

  // -- scene sync -----------------------------------------------------------

  sync(runtime) {
    if (!this.ready) return;
    const THREE = this.THREE;
    const scene = runtime.scene;
    const camera = runtime.camera3d;
    const viewport = runtime.viewport;
    this._resize(viewport);

    // Camera: same eye, forward and up vectors the canvas painter uses, so the
    // overlay canvas lines up with the WebGL image to the pixel.
    this.camera.fov = camera.fov;
    this.camera.aspect = viewport[0] / Math.max(1, viewport[1]);
    this.camera.near = camera.near;
    this.camera.far = 1200;
    this.camera.position.set(camera.eye.x, camera.eye.y, camera.eye.z);
    this.camera.up.set(camera.up.x, camera.up.y, camera.up.z);
    this.camera.lookAt(
      camera.eye.x + camera.forward.x,
      camera.eye.y + camera.forward.y,
      camera.eye.z + camera.forward.z,
    );
    this.camera.updateProjectionMatrix();

    const light = runtime.sceneLight() || null;
    const direction = light ? light.direction : { x: 0, y: -1, z: 0 };
    const focus = camera.focus;
    // The engine shades with `normal · direction`, so in three the lamp sits on
    // the far side of the scene along that direction (surfaces face it).
    this.sun.position.set(
      focus.x + direction.x * 60,
      focus.y + direction.y * 60,
      focus.z + direction.z * 60,
    );
    this.sunTarget.position.set(focus.x, focus.y, focus.z);
    const intensity = light ? Math.max(0, light.intensity) : 1;
    const ambient = light ? Math.max(0, Math.min(1, light.ambient)) : 0.42;
    // three's physically based lights divide diffuse by PI, so the intensities
    // are scaled back up to the engine's `ambient + (1 - ambient) * n·d`.
    this.ambient.intensity = ambient * Math.PI;
    this.sun.intensity = (1 - ambient) * intensity * Math.PI;
    this.ambient.color.setRGB(1, 1, 1);
    // The engine's colours are sRGB; three works in linear space, so every one
    // of them has to be declared as sRGB or the scene renders washed out.
    const lit = light ? light.color : Color.white();
    this.sun.color.setRGB(lit.r, lit.g, lit.b, THREE.SRGBColorSpace);

    const background = scene.background || Color.fromHex("#151a22");
    this.renderer.setClearColor(new THREE.Color(0, 0, 0), 0);
    this._paintSky(background);
    if (camera.fogEnd > camera.fogStart) {
      if (!this.scene.fog) this.scene.fog = new THREE.Fog(0x000000, camera.fogStart, camera.fogEnd);
      this.scene.fog.color.setRGB(background.r, background.g, background.b, THREE.SRGBColorSpace);
      this.scene.fog.near = camera.fogStart;
      this.scene.fog.far = camera.fogEnd;
    } else if (this.scene.fog) {
      this.scene.fog = null;
    }

    const live = new Set();
    for (const object of scene.iterObjects()) {
      if (!object.activeInHierarchy) continue;
      for (const component of object.components) {
        if (component.typeName !== "MeshRenderer") continue;
        if (!component.enabled || component.visible === false) continue;
        live.add(component);
        this._syncMesh(component);
      }
    }
    for (const [component, entry] of this._meshes) {
      if (live.has(component)) continue;
      this.scene.remove(entry.mesh);
      entry.mesh.geometry.dispose();
      entry.mesh.material.dispose();
      for (const child of entry.mesh.children) child.geometry.dispose();
      this._meshes.delete(component);
    }
  }

  _syncMesh(comp) {
    const THREE = this.THREE;
    const matrix = comp.transform.worldMatrix();
    const base = comp.color || Color.white();
    const signature = [
      comp.mesh, comp.size.x, comp.size.y, comp.depth, comp.segments,
      comp.yaw, comp.pitch, comp.roll, comp.transform.worldZ,
      matrix[0].toFixed(4), matrix[1].toFixed(4), matrix[2].toFixed(4),
      matrix[3].toFixed(4), matrix[4].toFixed(4), matrix[5].toFixed(4),
    ].join("|");
    let entry = this._meshes.get(comp);

    if (!entry) {
      const material = new THREE.MeshLambertMaterial({
        color: 0xffffff,
        side: THREE.FrontSide,
        transparent: base.a < 1,
        opacity: base.a,
      });
      const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
      mesh.castShadow = comp.shadow !== false;
      mesh.receiveShadow = true;
      mesh.add(new THREE.LineSegments(new THREE.BufferGeometry(), this.edgeMaterial));
      this.scene.add(mesh);
      entry = { mesh, signature: "", tint: "" };
      this._meshes.set(comp, entry);
    }

    const tint = `${base.r.toFixed(3)},${base.g.toFixed(3)},${base.b.toFixed(3)},${base.a.toFixed(3)},${comp.shaded}`;
    if (entry.tint !== tint) {
      const material = entry.mesh.material;
      if (comp.shaded) {
        material.color.setRGB(base.r, base.g, base.b, THREE.SRGBColorSpace);
        material.emissive.setRGB(0, 0, 0);
      } else {
        // Unlit meshes keep their flat editor colour, like the canvas painter.
        material.color.setRGB(0, 0, 0);
        material.emissive.setRGB(base.r, base.g, base.b, THREE.SRGBColorSpace);
      }
      material.opacity = base.a;
      material.transparent = base.a < 1;
      entry.tint = tint;
    }

    if (entry.signature !== signature) {
      this._buildGeometry(entry.mesh, comp);
      entry.mesh.castShadow = comp.shadow !== false;
      entry.signature = signature;
    }
  }

  _buildGeometry(mesh, comp) {
    const THREE = this.THREE;
    const faces = this._faceReader.meshFaces(comp);
    const positions = [];
    const normals = [];
    for (const [normal, corners] of faces) {
      for (let index = 1; index + 1 < corners.length; index += 1) {
        const a = corners[0];
        let b = corners[index];
        let c = corners[index + 1];
        // Wind every triangle the way its face normal points, so back-face
        // culling and lighting agree with the engine's outward normals.
        const ux = b.x - a.x, uy = b.y - a.y, uz = b.z - a.z;
        const vx = c.x - a.x, vy = c.y - a.y, vz = c.z - a.z;
        const cx = uy * vz - uz * vy;
        const cy = uz * vx - ux * vz;
        const cz = ux * vy - uy * vx;
        if (cx * normal.x + cy * normal.y + cz * normal.z < 0) {
          const swap = b;
          b = c;
          c = swap;
        }
        positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
        for (let step = 0; step < 3; step += 1) normals.push(normal.x, normal.y, normal.z);
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
    geometry.computeBoundingSphere();
    mesh.geometry.dispose();
    mesh.geometry = geometry;

    const edges = mesh.children[0];
    if (edges) {
      edges.geometry.dispose();
      edges.geometry = new THREE.EdgesGeometry(geometry, 20);
      edges.visible = comp.outline !== false;
    }
  }

  // The engine's sky is a vertical gradient; the WebGL clear is flat, so the
  // gradient lives in the canvas's CSS background and the clear stays clear.
  _paintSky(base) {
    if (!this.canvas) return;
    const shade = (r, g, b) => `rgb(${Math.round(Math.min(1, r) * 255)}, ${Math.round(Math.min(1, g) * 255)}, ${Math.round(Math.min(1, b) * 255)})`;
    const key = `${base.r},${base.g},${base.b}`;
    if (this._skyKey === key) return;
    this._skyKey = key;
    const top = shade(base.r * 0.35, base.g * 0.42, base.b * 0.58);
    const middle = shade(base.r, base.g, base.b);
    const horizon = shade(base.r * 1.45 + 0.03, base.g * 1.45 + 0.03, base.b * 1.35 + 0.04);
    this.canvas.style.background = `linear-gradient(${top}, ${middle} 62%, ${horizon})`;
  }

  _resize(viewport) {
    const width = Math.max(1, Math.floor(viewport[0]));
    const height = Math.max(1, Math.floor(viewport[1]));
    if (this.renderer.domElement.width !== width || this.renderer.domElement.height !== height) {
      this.renderer.setSize(width, height, false);
    }
  }

  render() {
    if (!this.ready) return 0;
    this.renderer.render(this.scene, this.camera);
    this.drawCalls = this.scene.children.length;
    return this.drawCalls;
  }

  dispose() {
    if (!this.ready) return;
    for (const [, entry] of this._meshes) {
      entry.mesh.geometry.dispose();
      entry.mesh.material.dispose();
    }
    this._meshes.clear();
    this.renderer.dispose();
    this.ready = false;
  }
}
