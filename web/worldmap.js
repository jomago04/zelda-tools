// The Map tab (Zelda Tools): your progress, everything placed in the world, place names, search.
// Leaflet (BSD-2, web/leaflet/LICENSE) + web/zt-tiles.js. World data: world/<game>.json, built from your own game files.
(function () {
  'use strict';
  const W = window.WM;
  if (!window.L || !window.ZT || !W) return;
  const $ = id => document.getElementById(id);
  const esc = t => String(t).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const KEY = 'wm_' + W.game;
  const saved = JSON.parse(localStorage.getItem(KEY) || '{}');
  const keep = () => localStorage.setItem(KEY, JSON.stringify(S));
  const S = Object.assign({layer: W.layers[0], cats: null, kinds: [], done: false, places: true, side: true}, saved);
  if (!W.layers.includes(S.layer)) S.layer = W.layers[0];

  const KIND = {  // colors and labels for the world layer
    enemy: ['#e06c5a', 'Enemies'], ore: ['#c9a96e', 'Ore deposits'], material: ['#7bc47f', 'Materials & plants'],
    chest: ['#d4b45a', 'Treasure chests'], weapon: ['#9db4c8', 'Weapons & armor'], animal: ['#b48ed1', 'Animals & bugs'],
    npc: ['#6cb2e8', 'People'], object: ['#8f9aa0', 'Other things'],
  };

  // ---- map
  const map = ZT.map($('map'), {zoomControl: true});
  map.fitBounds(ZT.WORLD);
  if (Array.isArray(S.view) && S.view.length === 3 && S.view.every(Number.isFinite)) map.setView(L.latLng(S.view[0], S.view[1]), S.view[2], {animate: false});
  // remember where you're looking, so the map opens there again
  map.on('moveend', () => { const c = map.getCenter(); S.view = [Math.round(c.lat * 10) / 10, Math.round(c.lng * 10) / 10, map.getZoom()]; keep(); });
  const tiles = {};
  W.layers.forEach(l => { tiles[l] = ZT.tiles(W.game, l); });
  let current = null;
  function setLayer(l) {
    if (current) map.removeLayer(tiles[current]);
    current = S.layer = l;
    tiles[l].addTo(map);
    $('layerseg').querySelectorAll('button').forEach(b => { b.classList.toggle('on', b.dataset.l === l); b.setAttribute('aria-pressed', String(b.dataset.l === l)); });
    keep(); draw();
  }
  if (W.layers.length > 1) W.layers.forEach(l => {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.l = l; b.textContent = ZT.LAYER_NAMES[l];
    b.onclick = () => setLayer(l); $('layerseg').appendChild(b);
  }); else $('layerseg').style.display = 'none';

  // ---- data
  const P = W.progress;
  const catImg = P.cats.map(c => { if (!c.icon) return null; const im = new Image(); im.src = c.icon; im.onload = () => draw(); return im; });
  if (!Array.isArray(S.cats)) S.cats = P.cats.map(() => true);
  let world = null;  // {objects, actors, places, drops, item_names, layers}
  let hl = null;     // highlighted points: [{x, z, l}], from search or a link
  let canvas = null; // the drawing layer (set below)

  // ---- canvas layer: everything is drawn here (fast enough for 100k points)
  const Canvas = L.Layer.extend({
    onAdd(m) {
      this._c = L.DomUtil.create('canvas', 'wm-canvas', m.getPane('overlayPane'));
      m.on('moveend zoomend resize viewreset', this._reset, this);
      m.on('zoomstart', () => { this._c.style.visibility = 'hidden'; });
      this._reset();
    },
    onRemove(m) { L.DomUtil.remove(this._c); m.off('moveend zoomend resize viewreset', this._reset, this); },
    _reset() {
      const m = this._map, size = m.getSize(), tl = m.containerPointToLayerPoint([0, 0]), r = window.devicePixelRatio || 1;
      L.DomUtil.setPosition(this._c, tl);
      this._c.width = size.x * r; this._c.height = size.y * r;
      this._c.style.width = size.x + 'px'; this._c.style.height = size.y + 'px';
      this._c.style.visibility = '';
      const ctx = this._c.getContext('2d'); ctx.setTransform(r, 0, 0, r, 0, 0);
      this._tl = tl; draw();
    },
  });
  // world (x, z) -> canvas pixel
  let proj = () => [0, 0];
  function setupProj() {
    const z = map.getZoom(), s = 0.256 * 2 ** z, o = map.getPixelOrigin(), tl = canvas._tl || {x: 0, y: 0};
    proj = (x, zz) => [(x + 6000) * s - o.x - tl.x, (zz + 5000) * s - o.y - tl.y];
  }

  let drawn = [];  // [cx, cy, what] for click hit testing
  function draw() {
    if (!canvas || !canvas._c) return;
    setupProj();
    const ctx = canvas._c.getContext('2d'), w = canvas._c.clientWidth, h = canvas._c.clientHeight;
    ctx.clearRect(0, 0, w, h);
    drawn = [];
    const li = W.layers.indexOf(current), zoom = map.getZoom();
    const vis = (cx, cy, m) => cx > -m && cy > -m && cx < w + m && cy < h + m;
    // world objects: small dots by kind
    if (world && S.kinds.length && actorOn.length) {
      const r = zoom < 0 ? 1.6 : zoom < 1.5 ? 2.4 : 3.4;
      world.objects.forEach((o, i) => {
        if (o[3] !== li) return;
        if (!actorOn[o[4]] || gone.has(i)) return;
        const kind = world.actorKind[o[4]];
        const [cx, cy] = proj(o[0], o[1]);
        if (!vis(cx, cy, 4)) return;
        ctx.fillStyle = KIND[world.kinds[kind]][0];
        ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.283); ctx.fill();
        drawn.push([cx, cy, 'w', i]);
      });
    }
    // killed since the last blood moon (TotK): a small red x where each one was
    if (world && S.killed && gone.size) {
      const kx = zoom < 0 ? 3 : 4.5;
      ctx.strokeStyle = '#e05a5a'; ctx.lineWidth = 2;
      gone.forEach(i => {
        const o = world.objects[i];
        if (o[3] !== li || world.actors[o[4]][2] !== 'enemy') return;
        const [cx, cy] = proj(o[0], o[1]);
        if (!vis(cx, cy, 6)) return;
        ctx.beginPath(); ctx.moveTo(cx - kx, cy - kx); ctx.lineTo(cx + kx, cy + kx); ctx.moveTo(cx + kx, cy - kx); ctx.lineTo(cx - kx, cy + kx); ctx.stroke();
        drawn.push([cx, cy, 'w', i]);
      });
    }
    // progress items: category icons
    const sz = zoom < 0 ? 16 : zoom < 1.5 ? 22 : 28;
    P.items.forEach((it, i) => {
      if (it[2] !== li || !S.cats[it[3]] || (it[5] && !S.done)) return;
      const [cx, cy] = proj(it[0], it[1]);
      if (!vis(cx, cy, sz)) return;
      ctx.globalAlpha = it[5] ? 0.45 : 1;
      ctx.fillStyle = '#1d2226'; ctx.strokeStyle = it[5] ? '#7bc47f' : '#d4b45a'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(cx, cy, sz / 2, 0, 6.283); ctx.fill(); ctx.stroke();
      const im = catImg[it[3]];
      if (im && im.complete && im.naturalWidth) ctx.drawImage(im, cx - sz * 0.36, cy - sz * 0.36, sz * 0.72, sz * 0.72);
      ctx.globalAlpha = 1;
      drawn.push([cx, cy, 'p', i]);
    });
    // highlights from search / links
    if (hl) {
      ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 2.5;
      hl.forEach(p => {
        if (p.l !== li) return;
        const [cx, cy] = proj(p.x, p.z);
        if (!vis(cx, cy, 20)) return;
        ctx.beginPath(); ctx.arc(cx, cy, 11, 0, 6.283); ctx.stroke();
        ctx.fillStyle = 'rgba(255,255,255,.18)'; ctx.fill();
        if (p.i != null) drawn.push([cx, cy, p.t, p.i]);
      });
    }
    // add-ons (routes) draw here, above the dots and below the names
    API.hooks.forEach(f => { try { f(ctx, proj, li, zoom, vis, drawn); } catch (e) { console.error(e); } });
    // place names, like the game's map: regions first, then big, middle and small spots as you zoom in; markers
    // (shrines, lightroots, caves...) last and only up close. Labels never overlap; bigger places win.
    if (world && S.places) {
      const taken = [];
      const minZoom = {1: -9, 2: -0.6, 4: 0.4, 8: 1.3, 0: 2.2};
      const size = {1: 22, 2: 18.5, 4: 16.5, 8: 15, 0: 13};
      ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic'; ctx.lineJoin = 'round';
      try { ctx.fontKerning = 'normal'; ctx.fontStretch = 'condensed'; } catch (e) { /* older browsers */ }
      placeOrder.forEach(p => {
        if (p[2] !== current) return;
        const lvl = p[5] || 0;
        if (zoom < minZoom[lvl]) return;
        const [cx, cy] = proj(p[0], p[1]);
        if (!vis(cx, cy, 80)) return;
        const px = size[lvl] + (zoom >= 2.5 && lvl ? 1 : 0);
        ctx.font = `${lvl === 0 ? 600 : 700} ${px}px ${LABEL_FONT}`;
        const text = lvl === 1 ? p[3].toUpperCase() : p[3];
        const tw = ctx.measureText(text).width + (lvl === 1 ? text.length * 1.5 : 0);
        const box = [cx - tw / 2 - 4, cy - px - 2, cx + tw / 2 + 4, cy + 4];
        if (taken.some(b => b[0] < box[2] && box[0] < b[2] && b[1] < box[3] && box[1] < b[3])) return;
        taken.push(box);
        if (lvl === 1) try { ctx.letterSpacing = '1.5px'; } catch (e) { /* no letter spacing */ }
        ctx.lineWidth = lvl === 1 ? 4.5 : 3.5;
        ctx.strokeStyle = 'rgba(20,16,10,.78)';
        ctx.fillStyle = lvl === 0 ? '#e9e3d2' : lvl === 1 ? '#fff6dc' : '#fbf3dd';
        ctx.strokeText(text, cx, cy); ctx.fillText(text, cx, cy);
        if (lvl === 1) try { ctx.letterSpacing = '0px'; } catch (e) { /* no letter spacing */ }
      });
    }
  }
  // the font for place names: a bold condensed face, close to the in-game map labels (system fonts only)
  const LABEL_FONT = '"Bahnschrift SemiBold Condensed", "Bahnschrift Condensed", Bahnschrift, "Roboto Condensed", "Arial Narrow", "Segoe UI", sans-serif';
  let placeOrder = [];
  const RANK = {1: 0, 2: 1, 4: 2, 8: 3, 0: 4};

  // ---- click: what's here?
  map.on('click', ev => {
    if (API.blockClick) { API.blockClick = false; return; }
    const pt = map.latLngToContainerPoint(ev.latlng);
    let best = null, bd = 13 * 13;
    drawn.forEach(d => { const dx = d[0] - pt.x, dy = d[1] - pt.y, dd = dx * dx + dy * dy; if (dd <= bd) { bd = dd; best = d; } });
    if (!best) return;
    L.popup({closeButton: false, autoPanPadding: [40, 40], maxWidth: 320}).setLatLng(ev.latlng).setContent(describe(best[2], best[3])).openOn(map);
  });
  const nameOf = a => (world && world.item_names[a]) || a;
  // every roll made when one is killed. BotW rolls several tables together (normal = fang 30%, normal2 = horn 100%...)
  function dropRolls(actor, layer) {
    const d = world && world.drops[actor];
    if (!d) return null;
    if (layer === 'depths' && d.depths) return d.depths;
    const all = Object.keys(d).filter(k => /^normal\d*$/.test(k)).flatMap(k => d[k]);
    return all.length ? all : Object.values(d)[0];
  }
  function dropsHtml(actor, layer) {
    const t = dropRolls(actor, layer);
    if (!t) return '';
    const rows = [];
    t.forEach(roll => roll.items.forEach(([a, p]) => rows.push(`<li>${esc(nameOf(a))} <span>${Math.round(p)}%${roll.n[1] > 1 ? ` &times;${roll.n[0]}-${roll.n[1]}` : ''}</span></li>`)));
    return rows.length ? `<div class="drops"><b>Drops</b><ul>${rows.join('')}</ul></div>` : '';
  }
  function describe(t, i) {
    if (t === 'p') {
      const it = P.items[i], c = P.cats[it[3]];
      return `<b>${esc(it[4])}</b><span>${esc(c.name)}${it[6] ? ' &middot; ' + esc(it[6]) : ''}</span>`
        + (it[5] ? '<span class="ok">&#10003; finished</span>' : '<span class="left">not done yet</span>')
        + (it[7] ? `<a target="_blank" href="${esc(it[7])}">guide</a>` : '');
    }
    const o = world.objects[i], a = world.actors[o[4]];
    const extra = (o[5] && o[5].drop ? `<span>contains: ${esc(nameOf(o[5].drop))}</span>` : '')
      + (o[6] != null ? `<span class="left">likely this color at your progress${W.scale && W.scale.estimate ? ' (estimate)' : ''} (placed as ${esc(world.actors[o[6]][1] || world.actors[o[6]][0])})</span>`
        : o[5] && o[5].lsm && W.scale ? '<span>scales with your progress</span>' : '');
    return `<b>${esc(a[1] || a[0])}</b><span>${esc(KIND[a[2]] ? KIND[a[2]][1] : a[2])}${a[1] ? ' &middot; <code>' + esc(a[0]) + '</code>' : ''}</span>`
      + extra + dropsHtml(a[0], world.layers[o[3]])
      + `<span class="xy">x ${Math.round(o[0])}, z ${Math.round(o[1])}, height ${Math.round(o[2])}</span>`;
  }

  // ---- side panel
  function groupRow(container, label, count, color, checked, onchange, icon) {
    const row = document.createElement('label'); row.className = 'row';
    const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = checked; cb.onchange = () => onchange(cb.checked);
    row.appendChild(cb);
    if (icon) { const im = document.createElement('img'); im.src = icon; im.alt = ''; row.appendChild(im); }
    else if (color) { const sw = document.createElement('i'); sw.style.background = color; row.appendChild(sw); }
    const t = document.createElement('span'); t.textContent = label; row.appendChild(t);
    const n = document.createElement('em'); n.textContent = count; row.appendChild(n);
    container.appendChild(row);
    return {row, cb, n};
  }
  const catRows = P.cats.map((c, i) => groupRow($('progress'), c.name, `${c.total - c.done} left`, null, S.cats[i], v => { S.cats[i] = v; keep(); draw(); }, c.icon));
  const catCbs = catRows.map(r => r.cb);
  function setCats(v) { S.cats = S.cats.map(() => v); catCbs.forEach(cb => { cb.checked = v; }); keep(); draw(); }
  $('catsall').onclick = () => setCats(true);
  $('catsnone').onclick = () => setCats(false);
  $('showdone').checked = S.done; $('showdone').onchange = () => { S.done = $('showdone').checked; keep(); draw(); };
  $('places').checked = S.places; $('places').onchange = () => { S.places = $('places').checked; keep(); draw(); };
  function sideState() { document.body.classList.toggle('noside', !S.side); setTimeout(() => map.invalidateSize(), 50); }
  $('collapse').onclick = () => { S.side = false; keep(); sideState(); };
  $('expand').onclick = () => { S.side = true; keep(); sideState(); };
  sideState();

  // ---- search
  function search(q) {
    q = q.trim().toLowerCase();
    const out = $('results');
    out.innerHTML = '';
    if (q.length < 2 || !world) { hl = null; draw(); return; }
    const groups = new Map();
    const add = (key, label, sub, pts) => { const g = groups.get(key) || {label, sub, pts: []}; g.pts.push(...pts); groups.set(key, g); };
    // one result per name and type: the game has several actors for the same thing (variants of a plant, an enemy...)
    const keyOf = a => 'a' + (a[1] || a[0]).toLowerCase() + '|' + a[2];
    world.actors.forEach(a => { if ((a[1] && a[1].toLowerCase().includes(q)) || a[0].toLowerCase().includes(q)) add(keyOf(a), a[1] || a[0], KIND[a[2]] ? KIND[a[2]][1] : a[2], []); });
    if (groups.size) world.objects.forEach((o, i) => { const g = groups.get(keyOf(world.actors[o[4]])); if (g) g.pts.push({x: o[0], z: o[1], l: o[3], t: 'w', i}); });
    // enemies that drop what you searched for (best chance first), from the game's drop tables
    const wantItems = Object.entries(world.item_names).filter(([a, n]) => n.toLowerCase().includes(q)).map(([a]) => a);
    if (wantItems.length) {
      const want = new Set(wantItems), best = {};
      Object.entries(world.drops).forEach(([enemy, tabs]) => Object.entries(tabs).forEach(([tab, rolls]) => rolls.forEach(r => r.items.forEach(([a, pr]) => {
        if (!want.has(a)) return;
        const per = pr / 100 * (r.n[0] + r.n[1]) / 2;  // expected number per defeat
        const k = enemy + '|' + tab;
        if (!best[k] || best[k].per < per) best[k] = {enemy, tab, item: a, pr, per};
      }))));
      const byEnemy = {};
      Object.values(best).forEach(b => { if (!byEnemy[b.enemy] || byEnemy[b.enemy].per < b.per) byEnemy[b.enemy] = b; });
      const ai = new Map(world.actors.map((a, i) => [a[0], i]));
      Object.values(byEnemy).forEach(b => {
        const idx = ai.get(b.enemy);
        if (idx == null) return;
        const a = world.actors[idx], pts = [];
        world.objects.forEach((o, i) => { if (o[4] === idx) pts.push({x: o[0], z: o[1], l: o[3], t: 'w', i}); });
        if (pts.length) add('d' + b.enemy + b.item, `${a[1] || a[0]}`, `drops ${world.item_names[b.item]} (${Math.round(b.pr)}%${b.tab === 'depths' ? ', in the Depths' : ''})`, pts);
      });
    }
    world.places.forEach(p => { if (p[3].toLowerCase().includes(q)) add('pl' + p[3], p[3], 'Place', [{x: p[0], z: p[1], l: W.layers.indexOf(p[2])}]); });
    P.items.forEach((it, i) => { if (it[4].toLowerCase().includes(q) || (it[6] || '').toLowerCase().includes(q)) add('pi' + it[4], it[4], P.cats[it[3]].name, [{x: it[0], z: it[1], l: it[2], t: 'p', i}]); });
    const list = [...groups.values()].filter(g => g.pts.length).sort((a, b) => (a.label.toLowerCase().startsWith(q) ? 0 : 1) - (b.label.toLowerCase().startsWith(q) ? 0 : 1) || b.pts.length - a.pts.length).slice(0, 40);
    list.forEach(g => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'res';
      const layersOf = [...new Set(g.pts.map(p => ZT.LAYER_NAMES[W.layers[p.l]]))];
      b.innerHTML = `<b>${esc(g.label)}</b><span>${esc(g.sub)} &middot; ${g.pts.length} on the map${W.layers.length > 1 ? ' (' + layersOf.join(', ') + ')' : ''}</span>`;
      b.onclick = () => show(g.pts, g.label);
      out.appendChild(b);
    });
    if (!list.length) out.innerHTML = '<div class="none">Nothing called that on the map.</div>';
  }
  function show(pts, label) {
    hl = pts;
    // go to the layer with most matches, then frame them
    const counts = W.layers.map((_, li) => pts.filter(p => p.l === li).length);
    const li = counts.indexOf(Math.max(...counts));
    if (W.layers[li] !== current) setLayer(W.layers[li]);
    const here = pts.filter(p => p.l === li).map(p => L.latLng(p.z, p.x));
    if (here.length === 1) map.setView(here[0], Math.max(map.getZoom(), 2));
    else if (here.length) map.fitBounds(L.latLngBounds(here).pad(0.2), {maxZoom: 2});
    draw();
  }
  let timer = null;
  $('find').oninput = () => { clearTimeout(timer); timer = setTimeout(() => search($('find').value), 150); };
  $('find').onkeydown = e => { if (e.key === 'Enter') { const f = $('results').querySelector('.res'); if (f) f.click(); } if (e.key === 'Escape') { $('find').value = ''; search(''); } };

  // ---- links in: #x=..&z=..&l=..&q=..  (or a message from another tab via the app)
  function goto(o) {
    if (o.l && W.layers.includes(o.l) && o.l !== current) setLayer(o.l);
    if (o.route) API.onRoute.forEach(f => f(o.route));
    if (o.q) { $('find').value = o.q; search(o.q); const f = $('results').querySelector('.res'); if (f && !o.x) f.click(); }
    if (o.x != null && o.z != null) {
      const x = +o.x, z = +o.z;
      hl = [{x, z, l: W.layers.indexOf(current)}];
      map.setView(L.latLng(z, x), Math.max(map.getZoom(), o.zoom ? +o.zoom : 2.5));
      draw();
    }
  }
  const fromHash = () => { const h = Object.fromEntries(new URLSearchParams(location.hash.slice(1))); if (Object.keys(h).length) goto(h); };
  window.addEventListener('hashchange', fromHash);
  window.addEventListener('message', e => { if (e.data && e.data.type === 'zt-goto') goto(e.data); });

  // ---- enemy colors (BotW): a scalable enemy turns into the strongest color of its family whose level your save
  // has reached (kill points x Level2EnemyPower, from the game's LevelSensor). Objects keep the placed actor in [6].
  let scaled = [];  // [object index, placed actor index, likely actor index]
  // the blood moon: BotW reads the game's timer; TotK has none in the save, so it shows what you've killed and a learned estimate
  const gone = new Set(W.gone || []);
  let moonSec = null, scaledRow = null;
  function moonUi() {
    const m = W.moon;
    if (moonSec) { moonSec.remove(); moonSec = null; }
    if (!m) return;
    const sec = document.createElement('section');
    sec.innerHTML = '<h3>Blood moon</h3>';
    const d = s => { const n = Math.round(s / 60); return n >= 60 ? `${Math.floor(n / 60)}h ${String(n % 60).padStart(2, '0')}m` : `${n}m`; };
    const p = document.createElement('div'); p.className = 'moonline';
    if (W.game === 'botw') p.textContent = m.started ? `Next one ${m.tonight ? 'tonight, ' : ''}in ${m.seconds.map(d).join(' or ')} of play.` : 'Blood moons start after you leave the Great Plateau.';
    else p.textContent = m.when ? `Next one ${m.when}.` : 'Next one: not known yet. The save has no timer, so the app learns it the first time it sees your killed list empty.';
    sec.appendChild(p);
    if (W.game === 'totk') {
      const row = document.createElement('label'); row.className = 'row';
      row.title = 'From your save: every enemy killed since the last blood moon, plus Bubbulfrogs, which never come back. Routes skip them, and anything you picked that has not grown back.';
      row.innerHTML = `<input type="checkbox" id="killed"${S.killed ? ' checked' : ''}><i style="background:#e05a5a"></i><span>Show what you've killed</span><em>${m.enemies}</em>`;
      sec.appendChild(row);
      row.querySelector('input').onchange = e => { S.killed = e.target.checked; keep(); draw(); };
    }
    $('places').closest('section').after(sec);
    moonSec = sec;
  }
  function setupScaling(d) {
    const sc = d.scaling, lvl = W.scale;
    if (scaledRow) { scaledRow.remove(); scaledRow = null; }
    if (!sc || !lvl) return;
    const ai = new Map(d.actors.map((a, i) => [a[0], i]));
    d.objects.forEach((o, i) => {
      if (!o[5] || !o[5].lsm) return;
      const actor = d.actors[o[4]][0];
      const sr = sc.series.find(s => s.some(e => e[0] === actor));
      if (!sr) return;
      let best = actor;
      for (let k = sr.findIndex(e => e[0] === actor) + 1; k < sr.length; k++) if (sr[k][1] <= lvl.power && ai.has(sr[k][0])) best = sr[k][0];
      if (best !== actor) scaled.push([i, o[4], ai.get(best)]);
    });
    applyScaling();
    const row = document.createElement('label'); row.className = 'row';
    row.title = `Your save has ${lvl.points.toLocaleString()} kill points, enemy level ${lvl.power}. Enemies that scale show as the color they'll likely be.`;
    row.innerHTML = `<input type="checkbox" id="scaled"${S.scaled !== false ? ' checked' : ''}><span>Enemy colors at your progress</span><em>level ${lvl.estimate ? '~' : ''}${Math.round(lvl.power)}</em>`;
    if (lvl.estimate) row.title += ' TotK keeps the exact conversion in the game code, so this level is an estimate.';
    $('places').closest('section').appendChild(row);
    scaledRow = row;
    $('scaled').onchange = () => { S.scaled = $('scaled').checked; keep(); applyScaling(); draw(); };
  }
  function applyScaling() {
    const on = S.scaled !== false;
    scaled.forEach(([i, placed, likely]) => { const o = world.objects[i]; o[4] = on ? likely : placed; o[6] = on ? placed : undefined; });
  }

  // ---- what add-ons (web/routes.js) can use
  // ---- "Everything in the world": each kind opens into families (Bokoblins, Shrooms, Claymores...), each family into the exact things
  let actorOn = [];
  const off = new Set(Array.isArray(S.off) ? S.off : []);   // names hidden inside a kind that is on
  const nodes = [];
  function refreshOn() {
    const kon = new Set(S.kinds);
    actorOn = world.actors.map(a => kon.has(a[2]) && !off.has(a[1] || a[0]));
    S.off = [...off]; keep(); draw();
  }
  function sync() {
    const kon = new Set(S.kinds);
    nodes.forEach(nd => {
      const v = kon.has(nd.k) ? nd.names.filter(n => !off.has(n)).length : 0;
      nd.cb.checked = v > 0; nd.cb.indeterminate = v > 0 && v < nd.names.length;
    });
  }
  function setNames(k, names, all, v) {
    if (v) {
      if (!S.kinds.includes(k)) { S.kinds = [...S.kinds, k]; all.forEach(n => off.add(n)); }  // turning a kind on from inside shows only that pick
      names.forEach(n => off.delete(n));
    } else names.forEach(n => off.add(n));
    if (all.every(n => off.has(n))) { S.kinds = S.kinds.filter(x => x !== k); all.forEach(n => off.delete(n)); }
    refreshOn(); sync();
  }
  const family = n => {
    const s = n.replace(/\s*\(.*?\)/g, '').replace(/\s+x\d+$/, '').trim();
    if (/^[A-Za-z]+_/.test(s)) return s.split('_').slice(0, 2).join('_');
    const w = s.split(/\s+/);
    while (w.length > 1 && /^([IVX]+|\d+)$/.test(w[w.length - 1])) w.pop();  // Flux Construct II -> Construct
    return w[w.length - 1];
  };
  function node(container, depth, label, count, color, k, names, all, kids) {
    const wrap = document.createElement('div'); wrap.className = 'tnode';
    const line = document.createElement('div'); line.className = 'tline'; line.style.paddingLeft = (depth * 14) + 'px';
    const car = document.createElement('button'); car.type = 'button'; car.className = 'car';
    line.appendChild(car); wrap.appendChild(line);
    const {cb} = groupRow(line, label, count, color, false, v => setNames(k, names, all, v));
    nodes.push({cb, k, names});
    if (kids) {
      const sub = document.createElement('div'); sub.className = 'sub'; sub.hidden = true; wrap.appendChild(sub);
      car.textContent = '\u25B8'; car.title = 'Show what is in here'; car.setAttribute('aria-expanded', 'false'); car.setAttribute('aria-label', 'Open ' + label);
      car.onclick = () => {
        if (!sub.childElementCount) { kids(sub); sync(); }
        sub.hidden = !sub.hidden; car.textContent = sub.hidden ? '\u25B8' : '\u25BE'; car.setAttribute('aria-expanded', String(!sub.hidden));
      };
    } else { car.disabled = true; car.tabIndex = -1; car.setAttribute('aria-hidden', 'true'); }
    container.appendChild(wrap);
  }
  function worldTree(d) {
    const per = {};  // kind -> family -> name -> count
    d.objects.forEach(o => {
      const a = d.actors[o[4]], n = a[1] || a[0], f = family(n);
      const K = per[a[2]] = per[a[2]] || {}, F = K[f] = K[f] || {};
      F[n] = (F[n] || 0) + 1;
    });
    Object.keys(KIND).filter(k => per[k]).forEach(k => {
      const fams = Object.entries(per[k]).map(([f, ns]) => {
        const list = Object.entries(ns).sort((a, b) => b[1] - a[1]);
        return {f, list, names: list.map(x => x[0]), n: list.reduce((s, x) => s + x[1], 0)};
      }).sort((a, b) => b.n - a.n);
      const all = fams.flatMap(F => F.names), total = fams.reduce((s, F) => s + F.n, 0);
      node($('world'), 0, KIND[k][1], total.toLocaleString(), KIND[k][0], k, all, all, all.length > 1 && (sub => fams.forEach(F => {
        if (F.list.length === 1) node(sub, 1, F.list[0][0], F.n.toLocaleString(), null, k, F.names, all, null);
        else node(sub, 1, `${F.f} (${F.list.length})`, F.n.toLocaleString(), null, k, F.names, all,
          sub2 => F.list.forEach(([n, c]) => node(sub2, 2, n, c.toLocaleString(), null, k, [n], all, null)));
      })));
    });
    $('kindsnone').onclick = () => { S.kinds = []; off.clear(); refreshOn(); sync(); };
    refreshOn(); sync();
  }

  const footText = () => `${world.objects.length.toLocaleString()} things and ${world.places.length} places, read from your game files`
    + (W.saved ? ` \u00b7 progress from your save (${W.saved})` : '');
  // a new save: take only what changed from the rebuilt page. The view, route, search and open groups stay as they are.
  // Says no (and the app reloads the page) when the app itself, the game files or the list of things to find changed.
  const assets = t => (t.match(/worldmap\.js\?v=(\d+)/) || [])[1];
  async function update(url) {
    const r = await fetch(url, {cache: 'no-store'});
    if (!r.ok) throw new Error('page ' + r.status);
    const text = await r.text(), m = text.match(/window\.WM\s*=\s*(\{.*\});?\s*<\/script>/);
    if (!m || !world) throw new Error('not ready');
    const n = JSON.parse(m[1]), names = p => p.cats.map(c => c.name).join('|');
    if (assets(text) !== assets(document.documentElement.innerHTML) || n.world !== W.world || names(n.progress) !== names(P)
      || n.progress.items.length !== P.items.length) throw new Error('needs a full load');
    const level = s => (s ? s.power : null), rescale = level(n.scale) !== level(W.scale);
    P.cats = n.progress.cats; P.items = n.progress.items;
    Object.assign(W, n, {progress: P});
    catRows.forEach((row, i) => { row.n.textContent = `${P.cats[i].total - P.cats[i].done} left`; });
    gone.clear(); (W.gone || []).forEach(i => gone.add(i));
    if (rescale) {
      scaled.forEach(([i, placed]) => { const o = world.objects[i]; o[4] = placed; o[6] = undefined; });
      const before = JSON.stringify(scaled);
      scaled = []; setupScaling(world);
      if (JSON.stringify(scaled) !== before) { $('world').innerHTML = ''; nodes.length = 0; worldTree(world); }
    }
    moonUi();
    $('foot').textContent = footText();
    API.onSave.forEach(f => f());
    draw();
  }

  const API = window.WMAP = {map, W, P, KIND, update, hooks: [], onWorld: [], onRoute: [], onSave: [], blockClick: false, hideProgress: () => setCats(false), gone, dropRolls,
    get world() { return world; }, get layer() { return current; }, setLayer: l => setLayer(l), draw: () => draw(), describe: (t, i) => describe(t, i), nameOf: a => nameOf(a)};
  // ---- start: the drawing layer goes on last, once every helper above exists
  canvas = new Canvas();
  canvas.addTo(map);
  setLayer(S.layer);
  $('foot').textContent = 'Loading the world from your game files...';
  fetch(W.world).then(r => r.json()).then(d => {
    world = d;
    world.actorKind = d.actors.map(a => d.kinds.indexOf(a[2]));
    placeOrder = d.places.slice().sort((a, b) => RANK[a[5] || 0] - RANK[b[5] || 0]);
    setupScaling(d);
    moonUi();
    worldTree(d);
    $('foot').textContent = footText();
    API.onWorld.forEach(f => f(d));
    draw(); fromHash();
  }).catch(() => { $('foot').textContent = 'Could not load the world data. Press Refresh in the app.'; });
})();
