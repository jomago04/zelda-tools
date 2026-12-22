// Built-in map for the progress page (Zelda Tools). Uses Leaflet (BSD-2, web/leaflet/LICENSE).
// Map pictures come from the player's own game files through the app (/p/map/...), never from this repo.
//
// World: x -6000..6000, z -5000..5000 (both games), a 12 x 10 grid of 1000-unit squares.
// Each square exists at 135 / 300 / 840 / 3000 px; we show the smallest one that is sharp at the current zoom.
(function () {
  'use strict';
  if (!window.L || !window.MAP || !MAP.ok) return;

  const SCALE = 0.256;                       // zoom 0: one 1000-unit square = 256 px
  const CRS = L.extend({}, L.CRS.Simple, {transformation: new L.Transformation(SCALE, 6000 * SCALE, SCALE, 5000 * SCALE)});
  const WORLD = L.latLngBounds([[-5000, -6000], [5000, 6000]]);   // LatLng = [z, x]
  const level = px => (px <= 160 ? 0 : px <= 340 ? 1 : px <= 900 ? 2 : 3);
  const url = (layer, lvl, col, row) => `map/${MAP.game}/${layer}/${lvl}/${col}-${row}.png`;
  const inside = (col, row) => col >= 0 && col < 12 && row >= 0 && row < 10;

  // tiles: zoomed in, a tile shows part of one square (CSS background crop); zoomed out, a tile holds several squares
  const Squares = L.GridLayer.extend({
    createTile(c) {
      const el = document.createElement('div');
      el.className = 'zt-sq';
      if (c.z >= 0) {
        const n = 2 ** c.z, col = Math.floor(c.x / n), row = Math.floor(c.y / n);
        if (!inside(col, row)) return el;
        const size = 256 * n;
        el.style.backgroundImage = `url(${url(this.options.layer, level(size), col, row)})`;
        el.style.backgroundSize = `${size}px ${size}px`;
        el.style.backgroundPosition = `-${(c.x - col * n) * 256}px -${(c.y - row * n) * 256}px`;
      } else {
        const k = 2 ** -c.z, px = 256 / k;
        for (let j = 0; j < k; j++) for (let i = 0; i < k; i++) {
          const col = c.x * k + i, row = c.y * k + j;
          if (!inside(col, row)) continue;
          const im = document.createElement('img');
          im.src = url(this.options.layer, 0, col, row);
          im.alt = '';
          im.style.cssText = `position:absolute;left:${i * px}px;top:${j * px}px;width:${px}px;height:${px}px`;
          el.appendChild(im);
        }
      }
      return el;
    },
  });

  const NAMES = {surface: 'Surface', depths: 'Depths', sky: 'Sky'};
  const syncers = [];
  window.mapSync = () => syncers.forEach(f => f());

  function mount(cat) {
    const box = cat.querySelector('.mapbox');
    if (!box || box.dataset.ready) return;
    box.dataset.ready = '1';
    const items = [...cat.querySelectorAll('.it[data-x]')];
    const icon = cat.dataset.icon;
    const map = L.map(box.querySelector('.map'), {
      crs: CRS, minZoom: -2, maxZoom: 4, zoomSnap: 0.5, zoomDelta: 0.5, wheelPxPerZoomLevel: 90,
      maxBounds: WORLD.pad(0.15), maxBoundsViscosity: 0.8, attributionControl: false,
    });
    const tiles = {};
    MAP.layers.forEach(l => { tiles[l] = new Squares({layer: l, tileSize: 256, bounds: WORLD, noWrap: true, minZoom: -2, maxZoom: 4, keepBuffer: 4}); });

    const pins = L.layerGroup().addTo(map);
    const marks = items.map(it => {
      const done = it.classList.contains('done');
      const mk = L.marker([+it.dataset.z, +it.dataset.x], {
        icon: L.divIcon({className: 'zt-pin' + (done ? ' done' : ''), html: icon ? `<img src="${icon}" alt="">` : '<i></i>', iconSize: [30, 30], iconAnchor: [15, 15], popupAnchor: [0, -14]}),
        keyboard: false, title: it.querySelector('.n').textContent,
      });
      mk.it = it;
      mk.layer = it.dataset.l || 'surface';
      const guide = it.querySelector('a[href*="zeldawiki"]');
      const where = it.querySelector('.w');
      mk.bindPopup(`<b>${it.querySelector('.n').innerHTML}</b>` + (where ? `<span>${where.innerHTML}</span>` : '')
        + (done ? '<span class="ok">&#10003; finished</span>' : '')
        + (guide ? `<a target="_blank" href="${guide.href}">guide</a>` : ''), {closeButton: false, autoPanPadding: [40, 40]});
      mk.on('click', () => {
        it.scrollIntoView({behavior: 'smooth', block: 'nearest'});
        it.classList.remove('zt-flash'); void it.offsetWidth; it.classList.add('zt-flash');
      });
      it.classList.add('located');
      return mk;
    });

    // which layers this category uses (TotK); start on the one with the most still to do
    const used = MAP.layers.filter(l => marks.some(m => m.layer === l));
    const left = l => marks.filter(m => m.layer === l && !m.it.classList.contains('done')).length;
    let cur = null;
    const bar = box.querySelector('.mapbar');
    const seg = document.createElement('div');
    seg.className = 'seg';
    if (used.length > 1) {
      used.forEach(l => {
        const b = document.createElement('button');
        b.type = 'button'; b.dataset.l = l;
        b.onclick = () => show(l, true);
        seg.appendChild(b);
      });
      bar.prepend(seg);
    }
    const count = box.querySelector('.mapcount');

    function visible(m) {
      return m.layer === cur && !m.it.classList.contains('nomatch')
        && !(document.body.classList.contains('hidedone') && m.it.classList.contains('done'));
    }
    function sync() {
      pins.clearLayers();
      let n = 0;
      marks.forEach(m => { if (visible(m)) { pins.addLayer(m); n++; } });
      count.textContent = `${n} pin${n === 1 ? '' : 's'} on this map` + (used.length > 1 ? ` (${NAMES[cur]})` : '');
      seg.querySelectorAll('button').forEach(b => {
        b.classList.toggle('on', b.dataset.l === cur);
        b.setAttribute('aria-pressed', String(b.dataset.l === cur));
        b.textContent = `${NAMES[b.dataset.l]} (${left(b.dataset.l)} left)`;
      });
    }
    function show(l, fit) {
      if (cur === l) return;
      if (cur) map.removeLayer(tiles[cur]);
      cur = l;
      tiles[l].addTo(map);
      sync();
      if (fit) frame();
    }
    function frame() {
      const pts = marks.filter(visible).map(m => m.getLatLng());
      if (pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.15), {maxZoom: 1.5});
      else map.fitBounds(WORLD);
    }
    syncers.push(sync);
    show(used.slice().sort((a, b) => left(b) - left(a))[0] || 'surface', false);
    frame();

    // clicking an item card shows it on the map
    marks.forEach(m => {
      m.it.addEventListener('click', ev => {
        if (ev.target.closest('a')) return;
        show(m.layer, false);
        box.scrollIntoView({behavior: 'smooth', block: 'center'});
        setTimeout(() => { map.setView(m.getLatLng(), Math.max(map.getZoom(), 1.5)); if (pins.hasLayer(m)) m.openPopup(); }, 250);
      });
    });
    box.querySelector('.mapfit').onclick = frame;
    box._map = map;
  }

  // a map is built the first time its category opens, and resized whenever it opens again
  document.querySelectorAll('.cat').forEach(cat => {
    const check = () => {
      if (cat.classList.contains('closed')) return;
      mount(cat);
      const box = cat.querySelector('.mapbox');
      if (box && box._map) setTimeout(() => box._map.invalidateSize(), 0);
    };
    new MutationObserver(check).observe(cat, {attributes: true, attributeFilter: ['class']});
    check();
  });
})();
