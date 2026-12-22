// Shared map pieces for Zelda Tools (progress maps and the Map tab). Uses Leaflet (BSD-2, web/leaflet/LICENSE).
// World: x -6000..6000, z -5000..5000 in both games, a 12 x 10 grid of 1000-unit squares; LatLng = [z, x].
// Each square exists at 135 / 300 / 840 / 3000 px (from your own game files, via the app's /p/map/ route).
(function () {
  'use strict';
  if (!window.L) return;
  const SCALE = 0.256;  // zoom 0: one 1000-unit square = 256 px
  const CRS = L.extend({}, L.CRS.Simple, {transformation: new L.Transformation(SCALE, 6000 * SCALE, SCALE, 5000 * SCALE)});
  const WORLD = L.latLngBounds([[-5000, -6000], [5000, 6000]]);
  const level = px => (px <= 160 ? 0 : px <= 340 ? 1 : px <= 900 ? 2 : 3);
  const inside = (col, row) => col >= 0 && col < 12 && row >= 0 && row < 10;

  // zoomed in, a tile shows part of one square (CSS background crop); zoomed out, a tile holds several squares
  const Squares = L.GridLayer.extend({
    createTile(c) {
      const el = document.createElement('div');
      el.className = 'zt-sq';
      const url = (lvl, col, row) => `map/${this.options.game}/${this.options.layer}/${lvl}/${col}-${row}.png`;
      if (c.z >= 0) {
        const n = 2 ** c.z, col = Math.floor(c.x / n), row = Math.floor(c.y / n);
        if (!inside(col, row)) return el;
        const size = 256 * n;
        el.style.backgroundImage = `url(${url(level(size), col, row)})`;
        el.style.backgroundSize = `${size}px ${size}px`;
        el.style.backgroundPosition = `-${(c.x - col * n) * 256}px -${(c.y - row * n) * 256}px`;
      } else {
        const k = 2 ** -c.z, px = 256 / k;
        for (let j = 0; j < k; j++) for (let i = 0; i < k; i++) {
          const col = c.x * k + i, row = c.y * k + j;
          if (!inside(col, row)) continue;
          const im = document.createElement('img');
          im.src = url(0, col, row);
          im.alt = '';
          im.style.cssText = `position:absolute;left:${i * px}px;top:${j * px}px;width:${px}px;height:${px}px`;
          el.appendChild(im);
        }
      }
      return el;
    },
  });

  window.ZT = {
    CRS, WORLD,
    tiles: (game, layer) => new Squares({game, layer, tileSize: 256, bounds: WORLD, noWrap: true, minZoom: -2, maxZoom: 4, keepBuffer: 4}),
    map: (el, extra) => L.map(el, Object.assign({
      crs: CRS, minZoom: -2, maxZoom: 4, zoomSnap: 0.5, zoomDelta: 0.5, wheelPxPerZoomLevel: 90,
      maxBounds: WORLD.pad(0.15), maxBoundsViscosity: 0.8, attributionControl: false,
    }, extra || {})),
    LAYER_NAMES: {surface: 'Surface', depths: 'Depths', sky: 'Sky'},
  };
})();
