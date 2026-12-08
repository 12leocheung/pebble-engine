# Vendored libraries

`three.module.min.js` — three.js r160 (MIT), copied here so the site stays a
static, offline-capable build with no CDN at runtime. `js/three3d.js` imports it
lazily, the first time a 3D scene opens.

To update, replace the file with a newer `three.module.min.js` from
`https://unpkg.com/three@<version>/build/three.module.min.js` and re-run the
selftest (`?selftest=1`) to confirm the 3D projects still render.
