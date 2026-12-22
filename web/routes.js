// Routes for the Map tab (Zelda Tools): pick what you want (an item, an enemy, ore, a progress category...), how many,
// and get a short path through the spots that give it. One stop can count for several goals.
// The world comes from your game files (web/worldmap.js); drop chances come from the game's drop tables.
// Distances are straight lines: the route knows nothing about cliffs, water or climbing.
(function () {
  'use strict';
  const M = window.WMAP;
  if (!M) return;
  const W = M.W, P = M.P, map = M.map;
  const $ = id => document.getElementById(id);
  const esc = t => String(t).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const KEY = 'wm_route_' + W.game, SAVES = 'wm_routes_' + W.game;
  const R = Object.assign({goals: [], area: 'view', loop: false, max: 60, start: null}, JSON.parse(localStorage.getItem(KEY) || '{}'));
  const keep = () => localStorage.setItem(KEY, JSON.stringify({goals: R.goals, area: R.area, loop: R.loop, max: R.max, start: R.start}));
  let route = null;     // {layer, start, stops: [{t, i, x, z, gets: [[goalIdx, amount]]}], got: [..], dist}
  let world = null, pending = [];
  const fmt = n => n >= 10 || n === Math.round(n) ? String(Math.round(n)) : n.toFixed(1);
  const LN = l => (window.ZT && ZT.LAYER_NAMES[l]) || l;

  // ---- the panel (goes above "Your progress")
  const box = document.createElement('section');
  box.id = 'routebox';
  box.innerHTML = `<h3>Route <span class="mini" id="rlayer"></span></h3>
    <input type="search" id="rgoal" placeholder="Add a goal: Flint, Moblin Horn, ore, Koroks..." autocomplete="off" aria-label="Add a route goal">
    <div id="rsugg" class="results"></div>
    <div id="rgoals"></div>
    <div class="ropts">
      <div class="seg" role="group" aria-label="Where"><button type="button" data-a="view">This view</button><button type="button" data-a="all">Whole layer</button></div>
      <label class="mini" title="Come back to where you started"><input type="checkbox" id="rloop"> loop</label>
      <label class="mini" title="Most stops on the route">max <input type="number" id="rmax" min="5" max="300" step="5"></label>
    </div>
    <div class="ropts"><button type="button" class="rb" id="rstart">Set start</button><span class="d" id="rstartlbl"></span></div>
    <div class="ropts"><button type="button" class="rb go" id="rgo">Make route</button><button type="button" class="rb" id="rclear">Clear</button></div>
    <div id="rout"></div>
    <div id="rsaved"></div>`;
  $('progress').closest('section').before(box);

  // ---- goals: what you can ask for
  // item:  an item by name (placed pickups + chests holding it + enemies/ore that drop it, at or above a chance)
  // actor: a thing by name and type (a Silver Lynel, a Korok... every one of them counts as 1)
  // kind:  everything of a type (all ore deposits, all chests)
  // cat:   what's left in one of your progress categories
  function suggestions(q) {
    q = q.trim().toLowerCase();
    if (q.length < 2 || !world) return [];
    const out = [], seen = new Set();
    const push = g => { const k = g.type + '|' + g.key; if (!seen.has(k)) { seen.add(k); out.push(g); } };
    const itemNames = new Set(Object.values(world.item_names));
    [...itemNames].filter(n => n.toLowerCase().includes(q)).forEach(n => push({type: 'item', key: n, label: n, qty: 10, minp: 1}));
    world.actors.forEach(a => {
      const n = a[1] || a[0];
      if (!n.toLowerCase().includes(q) || (a[2] === 'material' && itemNames.has(n))) return;
      push({type: 'actor', key: n + '|' + a[2], label: n, sub: M.KIND[a[2]] ? M.KIND[a[2]][1] : a[2], qty: 10});
    });
    Object.entries(M.KIND).forEach(([k, v]) => { if (v[1].toLowerCase().includes(q) || k.includes(q)) push({type: 'kind', key: k, label: 'All ' + v[1].toLowerCase(), qty: 0}); });
    P.cats.forEach((c, i) => { if (c.name.toLowerCase().includes(q) && c.total > c.done) push({type: 'cat', key: String(i), label: c.name + ' (not done)', qty: 0}); });
    const rank = g => (g.label.toLowerCase().startsWith(q) ? 0 : 1) + ({item: 0, cat: 0.1, actor: 0.2, kind: 0.3}[g.type]);
    return out.sort((a, b) => rank(a) - rank(b)).slice(0, 12);
  }
  function sugg() {
    const list = suggestions($('rgoal').value), el = $('rsugg');
    el.innerHTML = '';
    list.forEach(g => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'res';
      const what = {item: 'item: pick up, open chests, drops', actor: g.sub, kind: 'every one in the area', cat: 'your progress'}[g.type];
      b.innerHTML = `<b>${esc(g.label)}</b><span>${esc(what)}</span>`;
      b.onclick = () => { addGoal(g); $('rgoal').value = ''; el.innerHTML = ''; };
      el.appendChild(b);
    });
    if ($('rgoal').value.trim().length >= 2 && !list.length) el.innerHTML = '<div class="none">Nothing called that.</div>';
  }
  function addGoal(g) {
    if (R.goals.some(x => x.type === g.type && x.key === g.key)) return;
    R.goals.push({type: g.type, key: g.key, label: g.label, qty: g.qty || 0, minp: g.minp || 0});
    keep(); goalsUi();
  }
  function goalsUi() {
    const el = $('rgoals');
    el.innerHTML = '';
    R.goals.forEach((g, gi) => {
      const row = document.createElement('div'); row.className = 'rgoal';
      row.innerHTML = `<span class="gn" title="${esc(g.label)}">${esc(g.label)}</span>`
        + `<label title="How many (empty = every one in the area)">&times;<input type="number" min="0" value="${g.qty || ''}" placeholder="all"></label>`
        + (g.type === 'item' ? `<label title="Skip drops rarer than this">&ge;<select>${[0, 1, 5, 10, 25, 50].map(v => `<option value="${v}"${v === g.minp ? ' selected' : ''}>${v}%</option>`).join('')}</select></label>` : '')
        + '<button type="button" class="x" title="Remove" aria-label="Remove goal">&times;</button>';
      row.querySelector('input').onchange = e => { g.qty = Math.max(0, +e.target.value || 0); keep(); };
      const sel = row.querySelector('select'); if (sel) sel.onchange = () => { g.minp = +sel.value; keep(); };
      row.querySelector('.x').onclick = () => { R.goals.splice(gi, 1); keep(); goalsUi(); };
      el.appendChild(row);
    });
    $('rgo').disabled = !R.goals.length;
  }

  // ---- what each spot gives
  function dropTable(actor, layerName) {
    const d = world.drops[actor];
    if (!d) return null;
    return (layerName === 'depths' && d.depths) ? d.depths : d.normal || Object.values(d)[0];
  }
  function candidates(li) {
    const layerName = W.layers[li];
    const b = map.getBounds(), inArea = (x, z) => R.area === 'all' || b.contains(L.latLng(z, x));
    const per = new Map();  // key -> {t, i, x, z, y: [amount per goal]}
    const give = (t, i, x, z, gi, n) => {
      if (n <= 0) return;
      const k = t + i;
      let c = per.get(k);
      if (!c) { c = {t, i, x, z, y: R.goals.map(() => 0)}; per.set(k, c); }
      c.y[gi] += n;
    };
    R.goals.forEach((g, gi) => {
      if (g.type === 'cat') {
        P.items.forEach((it, i) => { if (it[2] === li && String(it[3]) === g.key && !it[5] && inArea(it[0], it[1])) give('p', i, it[0], it[1], gi, 1); });
        return;
      }
      // per actor: how much one of it gives toward this goal
      const val = world.actors.map(a => {
        if (g.type === 'kind') return a[2] === g.key ? 1 : 0;
        if (g.type === 'actor') return (a[1] || a[0]) + '|' + a[2] === g.key ? 1 : 0;
        let v = (a[1] || a[0]) === g.key && a[2] !== 'enemy' ? 1 : 0;  // the item lying there
        const t = dropTable(a[0], layerName);
        if (t) t.forEach(r => r.items.forEach(([it, pr]) => { if (pr >= g.minp && world.item_names[it] === g.key) v += pr / 100 * (r.n[0] + r.n[1]) / 2; }));
        return v;
      });
      const inChest = g.type === 'item' ? new Set(Object.entries(world.item_names).filter(([, n]) => n === g.key).map(([a]) => a)) : null;
      world.objects.forEach((o, i) => {
        if (o[3] !== li || !inArea(o[0], o[1])) return;
        let v = val[o[4]];
        if (inChest && o[5] && o[5].drop && inChest.has(o[5].drop)) v += 1;
        if (v > 0) give('w', i, o[0], o[1], gi, v);
      });
    });
    return [...per.values()];
  }

  // ---- the route: greedy by "share of what's still needed per step", then 2-opt to untangle
  const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
  function build() {
    if (!world || !R.goals.length) return;
    const li = W.layers.indexOf(M.layer);
    const cands = candidates(li);
    const c0 = map.getCenter();
    const start = R.start && R.start.l === li ? {x: R.start.x, z: R.start.z} : {x: c0.lng, z: c0.lat};
    // how many of each goal: a number, or everything there is in the area
    const total = R.goals.map((g, gi) => cands.reduce((s, c) => s + c.y[gi], 0));
    const want = R.goals.map((g, gi) => g.qty > 0 ? g.qty : total[gi]);
    const left = want.slice();
    const stops = [], used = new Set();
    let pos = start;
    const max = Math.max(1, R.max | 0);
    while (stops.length < max && left.some(v => v > 1e-6)) {
      let best = null, bs = 0;
      for (let k = 0; k < cands.length; k++) {
        if (used.has(k)) continue;
        const c = cands[k];
        let gain = 0;
        for (let gi = 0; gi < left.length; gi++) if (left[gi] > 0 && c.y[gi] > 0) gain += Math.min(left[gi], c.y[gi]) / want[gi];
        if (!gain) continue;
        const s = gain / (dist(pos, c) + 40);  // +40: a short detour for a lot beats a tiny step for a little
        if (s > bs) { bs = s; best = k; }
      }
      if (best == null) break;
      used.add(best);
      const c = cands[best];
      for (let gi = 0; gi < left.length; gi++) left[gi] -= Math.min(Math.max(left[gi], 0), c.y[gi]);
      stops.push(c);
      pos = c;
    }
    twoOpt(start, stops, R.loop);
    const got = R.goals.map((g, gi) => stops.reduce((s, c) => s + c.y[gi], 0));
    let d = 0, p = start;
    stops.forEach(c => { d += dist(p, c); p = c; });
    if (R.loop && stops.length) d += dist(p, start);
    route = {layer: M.layer, start, stops, got, want, total, dist: d, goals: R.goals.map(g => ({...g}))};
    out(); M.draw();
  }
  function twoOpt(start, s, loop) {
    const n = s.length;
    if (n < 3) return;
    const pt = i => i < 0 ? start : i >= n ? (loop ? start : null) : s[i];
    const d = (a, b) => (a && b ? dist(a, b) : 0);
    for (let pass = 0, better = true; better && pass < 30; pass++) {
      better = false;
      for (let i = 0; i < n - 1; i++) for (let j = i + 1; j < n; j++) {
        const a = pt(i - 1), b = pt(i), c = pt(j), e = pt(j + 1);
        if (d(a, c) + d(b, e) < d(a, b) + d(c, e) - 0.01) {
          for (let x = i, y = j; x < y; x++, y--) { const t = s[x]; s[x] = s[y]; s[y] = t; }
          better = true;
        }
      }
    }
  }

  // ---- show it
  function stopName(c) {
    if (c.t === 'p') return P.items[c.i][4];
    const a = world.actors[world.objects[c.i][4]];
    return a[1] || a[0];
  }
  function out() {
    const el = $('rout');
    if (!route) { el.innerHTML = ''; return; }
    if (!route.stops.length) { el.innerHTML = '<div class="none">Nothing for these goals here. Try "Whole layer", another layer, or a lower chance.</div>'; return; }
    const lines = route.goals.map((g, gi) => {
      const ok = route.got[gi] >= route.want[gi] - 0.05;
      const exp = g.type === 'item' ? '~' : '';
      return `<li class="${ok ? 'ok' : 'sh'}"><span>${esc(g.label)}</span><b>${exp}${fmt(route.got[gi])}${g.qty ? ' / ' + g.qty : ''}</b></li>`;
    }).join('');
    const short = route.goals.some((g, gi) => route.got[gi] < route.want[gi] - 0.05);
    el.innerHTML = `<div class="rsum"><b>${route.stops.length} stops</b> &middot; ${(route.dist / 1000).toFixed(1)} km on the ${esc(LN(route.layer))}${route.goals.some(g => g.type === 'item') ? ' &middot; ~ = expected from drop chances' : ''}</div>`
      + `<ul class="rgot">${lines}</ul>`
      + (short ? `<div class="none">Not enough ${R.area === 'view' ? 'in this view: zoom out or pick "Whole layer"' : 'on this layer within ' + R.max + ' stops'}.</div>` : '')
      + `<ol class="rstops">${route.stops.map((c, k) => `<li data-k="${k}"><span>${esc(stopName(c))}</span><em>${c.y.map((v, gi) => v > 0 ? `+${fmt(v)} ${esc(route.goals[gi].label)}` : '').filter(Boolean).join(', ')}</em></li>`).join('')}</ol>`
      + '<div class="ropts"><input type="text" id="rname" placeholder="Name this route" maxlength="60"><button type="button" class="rb" id="rsave">Save</button></div>';
    el.querySelectorAll('.rstops li').forEach(li => li.onclick = () => {
      const c = route.stops[+li.dataset.k];
      map.setView(L.latLng(c.z, c.x), Math.max(map.getZoom(), 2.5));
      L.popup({closeButton: false, maxWidth: 320}).setLatLng(L.latLng(c.z, c.x)).setContent(M.describe(c.t, c.i)).openOn(map);
    });
    $('rsave').onclick = () => {
      const name = $('rname').value.trim() || route.goals.map(g => g.label).join(' + ');
      const all = JSON.parse(localStorage.getItem(SAVES) || '[]').filter(r => r.name !== name);
      all.unshift({name, layer: route.layer, start: route.start, loop: R.loop, goals: route.goals, stops: route.stops.map(c => [c.t, c.i]), when: Date.now()});
      localStorage.setItem(SAVES, JSON.stringify(all.slice(0, 50)));
      savedUi();
    };
  }
  function savedUi() {
    const all = JSON.parse(localStorage.getItem(SAVES) || '[]'), el = $('rsaved');
    el.innerHTML = all.length ? '<h4>Saved routes</h4>' : '';
    all.forEach((r, k) => {
      const row = document.createElement('div'); row.className = 'rsaved';
      row.innerHTML = `<button type="button" class="rl" title="Show this route"><b>${esc(r.name)}</b><span>${r.stops.length} stops &middot; ${esc(LN(r.layer))}</span></button><button type="button" class="x" title="Delete" aria-label="Delete saved route">&times;</button>`;
      row.querySelector('.rl').onclick = () => load(r);
      row.querySelector('.x').onclick = () => { all.splice(k, 1); localStorage.setItem(SAVES, JSON.stringify(all)); savedUi(); };
      el.appendChild(row);
    });
  }
  function load(r) {
    if (!world) return;
    R.goals = r.goals.map(g => ({...g})); R.loop = !!r.loop; keep(); goalsUi(); optsUi();
    if (r.layer !== M.layer) M.setLayer(r.layer);
    const stops = r.stops.map(([t, i]) => {
      const src = t === 'p' ? P.items[i] : world.objects[i];
      return src ? {t, i, x: src[0], z: src[1], y: r.goals.map(() => 0)} : null;
    }).filter(Boolean);
    // what each stop gives, worked out again from today's data
    const li = W.layers.indexOf(r.layer), area = R.area;
    R.area = 'all';
    const cands = new Map(candidates(li).map(c => [c.t + c.i, c]));
    R.area = area;
    stops.forEach(s => { const c = cands.get(s.t + s.i); if (c) s.y = c.y; });
    const got = r.goals.map((g, gi) => stops.reduce((s, c) => s + c.y[gi], 0));
    let d = 0, p = r.start;
    stops.forEach(c => { d += dist(p, c); p = c; });
    if (r.loop && stops.length) d += dist(p, r.start);
    route = {layer: r.layer, start: r.start, stops, got, want: r.goals.map((g, gi) => g.qty || got[gi]), dist: d, goals: r.goals};
    out(); frame(); M.draw();
  }
  function frame() {
    if (!route || !route.stops.length) return;
    map.fitBounds(L.latLngBounds([route.start, ...route.stops].map(c => L.latLng(c.z, c.x))).pad(0.15), {maxZoom: 2.5});
  }

  // ---- drawn on the map: a line through the stops, numbered
  M.hooks.push((ctx, proj, li, zoom, vis, drawn) => {
    if (R.start && R.start.l === li && !route) {
      const [sx, sy] = proj(R.start.x, R.start.z);
      ctx.fillStyle = '#7bc47f'; ctx.beginPath(); ctx.arc(sx, sy, 6, 0, 6.283); ctx.fill();
    }
    if (!route || W.layers.indexOf(route.layer) !== li || !route.stops.length) return;
    const pts = [route.start, ...route.stops, ...(R.loop ? [route.start] : [])].map(c => proj(c.x, c.z));
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.strokeStyle = 'rgba(12,14,16,.8)'; ctx.lineWidth = 6; ctx.beginPath(); pts.forEach(([x, y], k) => k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke();
    ctx.strokeStyle = '#e7a07f'; ctx.lineWidth = 3; ctx.setLineDash([8, 5]); ctx.stroke(); ctx.setLineDash([]);
    const [sx, sy] = pts[0];
    ctx.fillStyle = '#7bc47f'; ctx.strokeStyle = '#0c0e10'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(sx, sy, 7, 0, 6.283); ctx.fill(); ctx.stroke();
    const r = zoom < 0 ? 7 : 9;
    ctx.font = `700 ${zoom < 0 ? 9 : 11}px system-ui, Segoe UI, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    route.stops.forEach((c, k) => {
      const [x, y] = pts[k + 1];
      if (!vis(x, y, 12)) return;
      ctx.fillStyle = '#1d2226'; ctx.strokeStyle = '#e7a07f'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#f1ead8'; ctx.fillText(String(k + 1), x, y + 0.5);
      drawn.push([x, y, c.t, c.i]);
    });
    ctx.restore();
  });

  // ---- options
  function optsUi() {
    box.querySelectorAll('[data-a]').forEach(b => { b.classList.toggle('on', b.dataset.a === R.area); b.setAttribute('aria-pressed', String(b.dataset.a === R.area)); });
    $('rloop').checked = R.loop; $('rmax').value = R.max;
    $('rstartlbl').textContent = R.start ? `start set on the ${LN(W.layers[R.start.l])}` : 'starts from the middle of the view';
    $('rlayer').textContent = 'on the ' + LN(M.layer);
  }
  box.querySelectorAll('[data-a]').forEach(b => b.onclick = () => { R.area = b.dataset.a; keep(); optsUi(); });
  $('rloop').onchange = () => { R.loop = $('rloop').checked; keep(); if (route) { twoOpt(route.start, route.stops, R.loop); M.draw(); } };
  $('rmax').onchange = () => { R.max = Math.min(300, Math.max(5, +$('rmax').value || 60)); keep(); optsUi(); };
  $('rstart').onclick = () => {
    if (R.start) { R.start = null; keep(); optsUi(); $('rstart').textContent = 'Set start'; M.draw(); return; }
    $('rstartlbl').textContent = 'click the map where you are...';
    M.blockClick = true;
    map.once('click', ev => {
      R.start = {x: ev.latlng.lng, z: ev.latlng.lat, l: W.layers.indexOf(M.layer)};
      keep(); optsUi(); $('rstart').textContent = 'Clear start'; M.draw();
    });
  };
  $('rgo').onclick = () => { build(); frame(); };
  $('rclear').onclick = () => { route = null; out(); M.draw(); };
  let t = null;
  $('rgoal').oninput = () => { clearTimeout(t); t = setTimeout(sugg, 120); };
  $('rgoal').onkeydown = e => { if (e.key === 'Enter') { const f = $('rsugg').querySelector('.res'); if (f) f.click(); } };
  map.on('baselayerchange', optsUi);
  // keep the "on the Surface" label right when the layer changes
  new MutationObserver(optsUi).observe($('layerseg'), {subtree: true, attributes: true, attributeFilter: ['class']});

  // ---- a route asked for from elsewhere (the armor shopping list): [[item name, how many], ...]
  function fromLink(spec) {
    let list;
    try { list = typeof spec === 'string' ? JSON.parse(spec) : spec; } catch (e) { return; }
    if (!Array.isArray(list)) return;
    if (!world) { pending.push(list); return; }
    const names = new Set(Object.values(world.item_names));
    R.goals = list.filter(([n]) => names.has(n)).map(([n, q]) => ({type: 'item', key: n, label: n, qty: Math.max(1, Math.round(q) || 1), minp: 1}));
    R.area = 'all'; keep(); goalsUi(); optsUi();
    box.scrollIntoView({block: 'start'});
    if (R.goals.length) { build(); frame(); }
    const missing = list.filter(([n]) => !names.has(n)).map(([n]) => n);
    if (missing.length) $('rout').insertAdjacentHTML('afterbegin', `<div class="none">Not found on the map: ${esc(missing.join(', '))} (bought in shops or from quests).</div>`);
  }
  M.onRoute.push(fromLink);
  M.onWorld.push(d => { world = d; pending.splice(0).forEach(fromLink); });
  if (M.world) world = M.world;

  goalsUi(); optsUi(); savedUi();
})();
