// Walls for routes (Zelda Tools). On the TotK Depths map, black is rock you can't walk through. This reads the map
// pictures (the app's own /p/map/ tiles, made from your game files) into a grid of ~37 m cells and finds walking
// distances around the walls. Distances are worked out only as far as a route needs them (a Dijkstra search that
// stops and resumes), so routes stay fast.
(function () {
  'use strict';
  const PX = 135;              // the smallest map pictures: one 1000-unit square = 135 px
  const C = 5;                 // px per cell
  const GW = 12 * PX / C, GH = 10 * PX / C, CELL = 1000 * C / PX;
  const LAYERS = {totk: ['depths']};   // where black means wall
  const cache = {};

  function load(game, layer) {
    if (!(LAYERS[game] || []).includes(layer)) return Promise.resolve(null);
    const key = game + '/' + layer;
    if (cache[key]) return cache[key];
    return cache[key] = new Promise(done => {
      const cv = document.createElement('canvas');
      cv.width = 12 * PX; cv.height = 10 * PX;
      const ctx = cv.getContext('2d', {willReadFrequently: true});
      let left = 120;
      const one = () => { if (--left === 0) done(grid(ctx.getImageData(0, 0, cv.width, cv.height).data, cv.width)); };
      for (let c = 0; c < 12; c++) for (let r = 0; r < 10; r++) {
        const im = new Image();
        im.onload = () => { ctx.drawImage(im, c * PX, r * PX, PX, PX); one(); };
        im.onerror = () => { ctx.fillStyle = '#808080'; ctx.fillRect(c * PX, r * PX, PX, PX); one(); };  // no picture: treat as open
        im.src = `map/${game}/${layer}/0/${c}-${r}.png`;
      }
    });
  }

  function grid(px, w) {
    const N = GW * GH, open = new Uint8Array(N);
    for (let gy = 0; gy < GH; gy++) for (let gx = 0; gx < GW; gx++) {
      let dark = 0;
      for (let y = 0; y < C; y++) for (let x = 0; x < C; x++) {
        const k = ((gy * C + y) * w + gx * C + x) * 4;
        if (Math.max(px[k], px[k + 1], px[k + 2]) < 45) dark++;
      }
      open[gy * GW + gx] = dark * 2 < C * C ? 1 : 0;
    }
    const cell = (x, z) => {
      const gx = Math.floor((x + 6000) / CELL), gy = Math.floor((z + 5000) / CELL);
      return gx < 0 || gy < 0 || gx >= GW || gy >= GH ? -1 : gy * GW + gx;
    };
    const center = i => ({x: (i % GW + 0.5) * CELL - 6000, z: (Math.floor(i / GW) + 0.5) * CELL - 5000});
    // a spot drawn a little inside a wall (map pictures are coarse): use the nearest open cell close by
    const snap = i => {
      if (i < 0) return -1;
      if (open[i]) return i;
      const gx = i % GW, gy = Math.floor(i / GW);
      let best = -1, bd = Infinity;
      for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const x = gx + dx, y = gy + dy;
        if (x < 0 || y < 0 || x >= GW || y >= GH || !open[y * GW + x]) continue;
        const d = dx * dx + dy * dy;
        if (d < bd) { bd = d; best = y * GW + x; }
      }
      return best;
    };
    const at = (x, z) => snap(cell(x, z));
    const NB = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]];
    // a resumable search from one or more starting cells: get(i) settles cells until i is known
    function field(srcs) {
      const dist = new Float32Array(N).fill(Infinity), done = new Uint8Array(N), par = new Int32Array(N).fill(-1), from = new Int32Array(N).fill(-1);
      const hd = [], hi = [];  // binary heap of (distance, cell)
      const push = (d, i) => {
        let k = hd.length; hd.push(d); hi.push(i);
        while (k) { const p = (k - 1) >> 1; if (hd[p] <= d) break; hd[k] = hd[p]; hi[k] = hi[p]; k = p; }
        hd[k] = d; hi[k] = i;
      };
      const pop = () => {
        const i = hi[0], ld = hd.pop(), li = hi.pop();
        if (hd.length) {
          let k = 0;
          for (;;) {
            let c = 2 * k + 1;
            if (c >= hd.length) break;
            if (c + 1 < hd.length && hd[c + 1] < hd[c]) c++;
            if (hd[c] >= ld) break;
            hd[k] = hd[c]; hi[k] = hi[c]; k = c;
          }
          hd[k] = ld; hi[k] = li;
        }
        return i;
      };
      srcs.forEach(([i, d, id]) => { if (i >= 0 && d < dist[i]) { dist[i] = d; from[i] = id; push(d, i); } });
      const get = i => {
        if (i < 0) return Infinity;
        while (!done[i] && hd.length) {
          const u = pop();
          if (done[u]) continue;
          done[u] = 1;
          const ux = u % GW, uy = (u - ux) / GW, du = dist[u];
          for (const [dx, dy, w] of NB) {
            const x = ux + dx, y = uy + dy;
            if (x < 0 || y < 0 || x >= GW || y >= GH) continue;
            const v = y * GW + x;
            if (!open[v] || done[v]) continue;
            if (dx && dy && (!open[uy * GW + x] || !open[y * GW + ux])) continue;  // no squeezing between two wall corners
            const nd = du + w * CELL;
            if (nd < dist[v]) { dist[v] = nd; par[v] = u; from[v] = from[u]; push(nd, v); }
          }
        }
        return done[i] ? dist[i] : Infinity;
      };
      // the way from the start to cell i, as map points (only the corners)
      const path = i => {
        if (get(i) === Infinity) return null;
        const pts = [];
        for (let u = i; u >= 0; u = par[u]) pts.push(u);
        pts.reverse();
        const out = [];
        pts.forEach((u, k) => {
          if (k && k < pts.length - 1) {
            const a = pts[k - 1], b = pts[k + 1];
            if (u - a === b - u) return;  // still going the same way
          }
          out.push(center(u));
        });
        return out;
      };
      return {get, path, origin: i => (get(i) === Infinity ? -1 : from[i])};
    }
    return {at, field, open, CELL};
  }

  window.ZTWALLS = {load, has: (game, layer) => (LAYERS[game] || []).includes(layer)};
})();
