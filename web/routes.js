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
  const KEY = 'wm_route_' + W.game, SAVES = 'wm_routes_' + W.game, NOW = 'wm_routenow_' + W.game;
  const R = Object.assign({goals: [], area: 'view', loop: false, max: 60, start: null, warp: 'walk', warpCost: 300}, JSON.parse(localStorage.getItem(KEY) || '{}'));
  const keep = () => localStorage.setItem(KEY, JSON.stringify({goals: R.goals, area: R.area, loop: R.loop, max: R.max, start: R.start, warp: R.warp, warpCost: R.warpCost}));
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
    <div class="ropts"><span class="d">Travel</span><div class="seg" role="group" aria-label="Travel"><button type="button" data-w="walk" title="Walk the whole way: straight lines between stops">Walk</button><button type="button" data-w="free" title="Warp to a shrine or lightroot when that's closer than walking">Warp</button><button type="button" data-w="cost" title="Warp only when it saves more than this much walking">Warp if &gt;</button></div><label class="mini" id="rwcost" title="A warp has to save this much walking to be worth it"><input type="number" id="rwc" min="0" max="5000" step="50"> m</label></div>
    <div class="d" id="rwnote"></div>
    <div class="ropts"><button type="button" class="rb" id="rstart">Set start</button><span class="d" id="rstartlbl"></span></div>
    <div class="ropts"><button type="button" class="rb go" id="rgo" title="Route from where you are looking (or your start)">Make route</button><button type="button" class="rb" id="rbest" title="Search every layer for the shortest route that gets all of it">Best spot</button><button type="button" class="rb" id="rclear">Clear</button></div>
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
  const dropTable = (actor, layerName) => M.dropRolls(actor, layerName);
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
        if (o[3] !== li || !inArea(o[0], o[1]) || (M.gone && M.gone.has(i))) return;
        let v = val[o[4]];
        if (inChest && o[5] && o[5].drop && inChest.has(o[5].drop)) v += 1;
        if (v > 0) give('w', i, o[0], o[1], gi, v);
      });
    });
    return [...per.values()];
  }

  // ---- the route: greedy by "share of what's still needed per step", then 2-opt to untangle
  const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
  // warp points your save has unlocked (shrines, towers, lightroots), on this layer. Locked ones are never used.
  function warps(li) {
    return (W.warps || []).filter(w => w[2] === li && w[4]).map(w => ({x: w[0], z: w[1], name: w[3], type: w[5]}));
  }
  const warpTotal = li => (W.warps || []).filter(w => w[2] === li).length;
  // travel between two spots: walk, or warp to the warp point nearest the next spot and walk from there
  const grids = {};  // layer -> wall grid, once loaded (TotK Depths)
  async function needWalls(li) {
    const ln = W.layers[li];
    if (!window.ZTWALLS || !ZTWALLS.has(W.game, ln) || grids[ln] !== undefined) return;
    grids[ln] = await ZTWALLS.load(W.game, ln);
  }
  if (window.ZTWALLS) W.layers.forEach((ln, li) => { if (ZTWALLS.has(W.game, ln)) needWalls(li); });
  function traveller(li) {
    const G = grids[W.layers[li]];
    if (G) return wallTraveller(li, G);
    const on = R.warp !== 'walk', ws = on ? warps(li) : [], fee = R.warp === 'cost' ? Math.max(0, +R.warpCost || 0) : 0;
    const near = new WeakMap();
    const nearest = b => {
      let n = near.get(b);
      if (!n) { n = {d: Infinity, w: null}; ws.forEach(w => { const d = dist(w, b); if (d < n.d) n = {d, w}; }); near.set(b, n); }
      return n;
    };
    const cost = (a, b) => {
      const walk = dist(a, b);
      if (!ws.length) return walk;
      const n = nearest(b);
      return Math.min(walk, fee + n.d);
    };
    const how = (a, b) => {  // {walk: metres walked, warp: warp point or null}
      const walk = dist(a, b);
      if (!ws.length) return {walk, warp: null};
      const n = nearest(b);
      return fee + n.d < walk ? {walk: n.d, warp: n.w} : {walk, warp: null};
    };
    return {cost, lb: cost, how, count: ws.length, on};
  }
  // the same, walking around walls: distances follow the open ground, legs carry the way taken
  function wallTraveller(li, G) {
    const on = R.warp !== 'walk', ws = on ? warps(li) : [], fee = R.warp === 'cost' ? Math.max(0, +R.warpCost || 0) : 0;
    const fields = new WeakMap(), cells = new WeakMap();
    const cellOf = p => { let c = cells.get(p); if (c === undefined) { c = G.at(p.x, p.z); cells.set(p, c); } return c; };
    const fieldOf = a => { let f = fields.get(a); if (!f) { const i = cellOf(a); f = i < 0 ? null : G.field([[i, 0, 0]]); fields.set(a, f); } return f; };
    const wf = ws.length ? G.field(ws.map((w, k) => [G.at(w.x, w.z), 0, k])) : null;
    const walkD = (a, b) => {
      const f = fieldOf(a), j = cellOf(b);
      if (!f || j < 0) return dist(a, b);
      return Math.max(dist(a, b), f.get(j));
    };
    const viaWarp = b => {  // nearest unlocked warp point by walking, and the walk from it
      if (!wf) return {d: Infinity, w: null};
      const j = cellOf(b), d = wf.get(j);
      return d === Infinity ? {d, w: null} : {d: Math.max(d, 0), w: ws[wf.origin(j)]};
    };
    const cost = (a, b) => Math.min(walkD(a, b), fee + viaWarp(b).d);
    const lb = (a, b) => Math.min(dist(a, b), fee + viaWarp(b).d);
    const how = (a, b) => {
      const walk = walkD(a, b), v = viaWarp(b);
      if (v.w && fee + v.d < walk) {
        const p = wf.path(cellOf(b));
        return {walk: v.d, warp: v.w, path: p ? [v.w, ...p.slice(1, -1), b] : null};
      }
      if (walk === Infinity) return {walk: dist(a, b), warp: null, path: null, blocked: true};
      const f = fieldOf(a), p = f && cellOf(b) >= 0 ? f.path(cellOf(b)) : null;
      return {walk, warp: null, path: p ? [a, ...p.slice(1, -1), b] : null};
    };
    return {cost, lb, how, count: ws.length, on, walls: true};
  }
  function legsOf(start, stops, loop, T) {
    const legs = [];
    let p = start, walk = 0, nw = 0;
    const step = c => { const h = T.how(p, c); legs.push(h); walk += h.walk; if (h.warp) nw++; p = c; };
    stops.forEach(step);
    if (loop && stops.length) step(start);
    return {legs, walk, warps: nw};
  }
  // one route on layer li from a start spot. opt=false skips the untangling pass (used while comparing many starts)
  function plan(li, start, cands, opt = true) {
    const total = R.goals.map((g, gi) => cands.reduce((s, c) => s + c.y[gi], 0));
    const want = R.goals.map((g, gi) => g.qty > 0 ? g.qty : total[gi]);
    const left = want.slice();
    const stops = [], used = new Set();
    let pos = start;
    const T = traveller(li);
    const max = Math.max(1, R.max | 0);
    while (stops.length < max && left.some(v => v > 1e-6)) {
      let best = null, bs = 0;
      const opts = [];
      for (let k = 0; k < cands.length; k++) {
        if (used.has(k)) continue;
        const c = cands[k];
        let gain = 0;
        for (let gi = 0; gi < left.length; gi++) if (left[gi] > 0 && c.y[gi] > 0) gain += Math.min(left[gi], c.y[gi]) / want[gi];
        if (!gain) continue;
        opts.push([gain / (T.lb(pos, c) + 40), gain, k]);  // +40: a short detour for a lot beats a tiny step for a little
      }
      opts.sort((a, b) => b[0] - a[0]);
      for (const [ub, gain, k] of opts) {
        if (ub <= bs) break;  // nothing further down can beat it, even in a straight line
        const s = gain / (T.cost(pos, cands[k]) + 40);
        if (s > bs) { bs = s; best = k; }
      }
      if (best == null) break;
      used.add(best);
      const c = cands[best];
      for (let gi = 0; gi < left.length; gi++) left[gi] -= Math.min(Math.max(left[gi], 0), c.y[gi]);
      stops.push(c);
      pos = c;
    }
    if (opt) twoOpt(start, stops, R.loop, T);
    const got = R.goals.map((g, gi) => stops.reduce((s, c) => s + c.y[gi], 0));
    const L_ = legsOf(start, stops, R.loop, T);
    // how much of the list this gets: the average share of each goal (a layer missing one thing can still be the best)
    const met = want.reduce((s, w, gi) => s + (w > 0 ? Math.min(1, got[gi] / w) : 1), 0) / Math.max(1, want.length);
    const fee = R.warp === 'cost' ? Math.max(0, +R.warpCost || 0) : 0;
    return {level: myLevel(), layer: W.layers[li], start, stops, got, want, total, dist: L_.walk, legs: L_.legs, warps: L_.warps,
      warpOn: T.on, warpCount: T.count, goals: R.goals.map(g => ({...g})), met, cost: L_.walk + fee * L_.warps};
  }
  async function build() {
    if (!world || !R.goals.length) return;
    const li = W.layers.indexOf(M.layer);
    await needWalls(li);
    const cands = candidates(li);
    const c0 = map.getCenter();
    const start = R.start && R.start.l === li ? {x: R.start.x, z: R.start.z} : {x: c0.lng, z: c0.lat};
    route = plan(li, start, cands);
    if (M.hideProgress) M.hideProgress();  // progress icons clutter a route; All brings them back
    out(); M.draw();
  }
  // the best place in the whole game for these goals: try the busiest spots on every layer as starts, keep the shortest route
  // that gets everything (or the most of it). The other layers stay one click away.
  async function best(pick) {
    if (!world || !R.goals.length) return;
    for (let li = 0; li < W.layers.length; li++) await needWalls(li);
    const area = R.area; R.area = 'all';
    const per = [];
    W.layers.forEach((ln, li) => {
      const cands = candidates(li);
      if (!cands.length) return;
      const want = R.goals.map((g, gi) => g.qty > 0 ? g.qty : cands.reduce((s, c) => s + c.y[gi], 0));
      // busiest spots: how much of the goals lies within 500 m of each candidate (grid buckets keep this fast)
      const G = 500, grid = new Map(), cell = (x, z) => Math.floor(x / G) + ',' + Math.floor(z / G);
      cands.forEach(c => { const k = cell(c.x, c.z); (grid.get(k) || grid.set(k, []).get(k)).push(c); });
      const score = c => {
        const cx = Math.floor(c.x / G), cz = Math.floor(c.z / G);
        let s = 0;
        for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) (grid.get((cx + a) + ',' + (cz + b)) || []).forEach(o => {
          if (dist(o, c) <= G) o.y.forEach((v, gi) => { if (want[gi] > 0) s += Math.min(v, want[gi]) / want[gi]; });
        });
        return s;
      };
      const ranked = cands.map(c => [score(c), c]).sort((a, b) => b[0] - a[0]);
      const seeds = [];
      for (const [, c] of ranked) {
        if (seeds.every(s => dist(s, c) > 1500)) seeds.push(c);
        if (seeds.length >= 8) break;
      }
      let top = null;
      seeds.forEach(sd => {
        const r = plan(li, {x: sd.x, z: sd.z}, cands, false);
        if (!top || r.met > top.met + 0.01 || (Math.abs(r.met - top.met) <= 0.01 && r.cost < top.cost)) top = r;
      });
      if (top) per.push(plan(li, top.start, cands));  // untangle the winner
    });
    R.area = area;
    if (!per.length) { route = {stops: []}; out(); return; }
    per.sort((a, b) => (Math.abs(b.met - a.met) > 0.01 ? b.met - a.met : a.cost - b.cost));  // all of it first, then shortest
    const chosen = pick != null ? per.find(r => r.layer === pick) || per[0] : per[0];
    chosen.alts = per.map(r => ({layer: r.layer, dist: r.dist, warps: r.warps, met: r.met, best: r === per[0]}));
    chosen.bestRun = per;
    route = chosen;
    if (M.layer !== route.layer) M.setLayer(route.layer);
    if (M.hideProgress) M.hideProgress();
    out(); frame(); M.draw();
  }
  function twoOpt(start, s, loop, T) {
    const n = s.length;
    if (n < 3) return;
    if (T && (T.walls || (T.on && T.count))) return twoOptAsym(start, s, loop, T);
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

  // with warps, going A->B can cost less than B->A, so try each reversal and keep it if the whole stretch gets cheaper
  function twoOptAsym(start, s, loop, T) {
    const n = s.length;
    const pt = i => i < 0 ? start : i >= n ? (loop ? start : null) : s[i];
    const stretch = (i, j) => { let c = 0; for (let k = i - 1; k <= j; k++) { const a = pt(k), b = pt(k + 1); if (a && b) c += T.cost(a, b); } return c; };
    const t0 = performance.now();
    for (let pass = 0, better = true; better && pass < 12 && performance.now() - t0 < 1500; pass++) {
      better = false;
      for (let i = 0; i < n - 1; i++) for (let j = i + 1; j < n; j++) {
        const before = stretch(i, j);
        for (let x = i, y = j; x < y; x++, y--) { const t = s[x]; s[x] = s[y]; s[y] = t; }
        if (stretch(i, j) < before - 0.01) better = true;
        else for (let x = i, y = j; x < y; x++, y--) { const t = s[x]; s[x] = s[y]; s[y] = t; }
      }
    }
  }

  // ---- show it
  function stopName(c) {
    if (c.t === 'x') return c.label || 'Spot';
    if (c.t === 'p') return P.items[c.i][4];
    const a = world.actors[world.objects[c.i][4]];
    return a[1] || a[0];
  }
  const myLevel = () => (W.scale ? W.scale.power : null);
  const lvlText = v => v == null ? '' : `${W.scale && W.scale.estimate ? '~' : ''}${Math.round(v)}`;
  // routes are kept by position + name (not the map's internal numbers), so they survive other mods and other saves
  function pack(name, route_ = route) {
    const route = route_;
    return {zt: 'route', v: 2, game: W.game, name, layer: route.layer, start: {x: route.start.x, z: route.start.z},
      loop: R.loop, warp: R.warp, warpCost: R.warpCost, level: route.level, goals: route.goals.map(g => ({...g})),
      stops: route.stops.map(c => [c.t, Math.round(c.x * 10) / 10, Math.round(c.z * 10) / 10, stopName(c),
        c.t === 'w' ? world.actors[world.objects[c.i][6] != null ? world.objects[c.i][6] : world.objects[c.i][4]][0] : '']),
      when: Date.now()};
  }
  // the route on screen is remembered as it is (what each stop gives, the way walked), so it's still there if the page loads again
  function remember() {
    try {
      if (!route || !route.stops.length) { localStorage.removeItem(NOW); return; }
      const pt = p => ({x: Math.round(p.x * 10) / 10, z: Math.round(p.z * 10) / 10});
      const snap = r => ({...pack(r.name, r), y: r.stops.map(c => c.y), got: r.got, want: r.want, dist: r.dist, warps: r.warps, met: r.met, cost: r.cost,
        warpOn: r.warpOn, warpCount: r.warpCount, lost: r.lost,
        legs: (r.legs || []).map(l => ({walk: l.walk, blocked: l.blocked, warp: l.warp && {...pt(l.warp), name: l.warp.name}, path: l.path && l.path.map(pt)}))});
      const runs = route.bestRun || [route];
      localStorage.setItem(NOW, JSON.stringify({at: Math.max(0, runs.indexOf(route)), alts: route.alts, best: !!route.bestRun, runs: runs.map(snap)}));
    } catch (e) { console.error(e); }
  }
  function restore() {
    try {
      const s = JSON.parse(localStorage.getItem(NOW) || 'null');
      if (!s || route) return;
      const runs = s.runs.map(r => ({...r, stops: r.stops.map((c, k) => Object.assign(resolve(c, W.layers.indexOf(r.layer)), {y: r.y[k]}))}));
      if (s.best) runs.forEach(r => { r.alts = s.alts; r.bestRun = runs; });
      route = runs[s.at];
      out(); M.draw();
    } catch (e) { route = null; localStorage.removeItem(NOW); console.error(e); }
  }
  // BotW: killed enemies (and picked plants) come back at the blood moon, so say when that is
  function moonNote() {
    const m = W.moon;
    if (!m || !route.goals.some(g => g.type !== 'cat')) return '';
    if (W.game === 'totk') return `<div class="rmoon">Skips the ${m.enemies} enemies you've killed since the last blood moon${m.when ? ' (the next one is due ' + esc(m.when) + ')' : ''}, and anything you've picked that hasn't grown back yet.</div>`;
    if (!m.started || !m.seconds) return '';
    const d = s => { const n = Math.round(s / 60); return n >= 60 ? `${Math.floor(n / 60)}h ${String(n % 60).padStart(2, '0')}m` : `${n}m`; };
    return `<div class="rmoon">What you clear on this route comes back at the next blood moon: ${m.tonight ? 'tonight, ' : ''}in ${m.seconds.map(d).join(' or ')} of play.</div>`;
  }
  function out() {
    const el = $('rout');
    remember();
    if (!route) { el.innerHTML = ''; return; }
    if (!route.stops.length) { el.innerHTML = '<div class="none">Nothing for these goals here. Try "Whole layer", another layer, or a lower chance.</div>'; return; }
    const lines = route.goals.map((g, gi) => {
      const ok = route.got[gi] >= route.want[gi] - 0.05;
      const exp = g.type === 'item' ? '~' : '';
      return `<li class="${ok ? 'ok' : 'sh'}"><span>${esc(g.label)}</span><b>${exp}${fmt(route.got[gi])}${g.qty ? ' / ' + g.qty : ''}</b></li>`;
    }).join('');
    const short = route.goals.some((g, gi) => route.got[gi] < route.want[gi] - 0.05);
    const now = myLevel(), lvlNote = route.level != null && now != null && Math.round(route.level) !== Math.round(now)
      ? `<div class="rlvl">Made at enemy level ${lvlText(route.level)}; you're at ${lvlText(now)}, so enemy colors and drops can differ. <button type="button" class="rb" id="rredo">Remake for my level</button></div>` : '';
    el.innerHTML = (route.name ? `<div class="rname">${esc(route.name)}</div>` : '') + lvlNote
      + `<div class="rsum"><b>${route.stops.length} stops</b> &middot; ${(route.dist / 1000).toFixed(1)} km on foot${route.warps ? ` &middot; ${route.warps} warp${route.warps > 1 ? 's' : ''}` : ''} on the ${esc(LN(route.layer))}${route.level != null ? ` &middot; enemy level ${lvlText(route.level)}` : ''}${route.goals.some(g => g.type === 'item') ? ' &middot; ~ = expected from drop chances' : ''}</div>`
      + (route.alts && route.alts.length > 1 ? `<div class="ralts">${route.alts.map(a => `<button type="button" class="rb sm${a.layer === route.layer ? ' on' : ''}" data-alt="${a.layer}">${esc(LN(a.layer))} ${(a.dist / 1000).toFixed(1)} km${a.warps ? ' + ' + a.warps + ' warps' : ''}${a.met < 0.999 ? ' (' + Math.round(a.met * 100) + '%)' : ''}${a.best ? ' &middot; best' : ''}</button>`).join('')}</div>` : '')
      + `<ul class="rgot">${lines}</ul>`
      + moonNote()
      + (short ? `<div class="none">${R.area === 'view' ? 'Not enough in this view: zoom out or pick "Whole layer".' : 'Not all of it is on the ' + esc(LN(route.layer)) + (route.stops.length >= R.max ? ' within ' + R.max + ' stops' : '') + ': ' + esc(route.goals.filter((g, gi) => route.got[gi] < route.want[gi] - 0.05).map(g => g.label).join(', ')) + '.'}`
        + (route.goals.every(g => g.type === 'item') ? ` <button type="button" class="rb sm" id="rrest" title="Save this route first if you want to keep it: this makes a new route for only what's missing, on whichever layer has it">Route what's left</button>` : '') + '</div>' : '')
      + (route.lost ? `<div class="none">${route.lost} stop${route.lost > 1 ? 's' : ''} from the shared route aren't in your game (other mods?) and show as plain spots.</div>` : '')
      + `<ol class="rstops">${route.stops.map((c, k) => `<li data-k="${k}">${route.legs && route.legs[k] && route.legs[k].warp ? `<i class="rw">warp to ${esc(route.legs[k].warp.name)}</i>` : ''}<span>${esc(stopName(c))}</span><em>${c.y.map((v, gi) => v > 0 ? `+${fmt(v)} ${esc(route.goals[gi].label)}` : '').filter(Boolean).join(', ')}</em></li>`).join('')}</ol>`
      + `<div class="ropts"><input type="text" id="rname" placeholder="Name this route" maxlength="60" value="${esc(route.name || '')}"><button type="button" class="rb" id="rsave">Save</button><button type="button" class="rb" id="rshare" title="Get a code or file to send this route to someone">Share</button></div>`
      + '<div id="rsharebox"></div>';
    const rest = $('rrest');
    if (rest) rest.onclick = () => fromLink(route.goals.map((g, gi) => [g.key, Math.ceil(route.want[gi] - route.got[gi])]).filter(([, q]) => q > 0));
    el.querySelectorAll('[data-alt]').forEach(b => b.onclick = () => {
      const r = route.bestRun.find(x => x.layer === b.dataset.alt);
      if (!r) return;
      r.alts = route.alts; r.bestRun = route.bestRun; route = r;
      if (M.layer !== r.layer) M.setLayer(r.layer);
      out(); frame(); M.draw();
    });
    el.querySelectorAll('.rstops li').forEach(li => li.onclick = () => {
      const c = route.stops[+li.dataset.k];
      map.setView(L.latLng(c.z, c.x), Math.max(map.getZoom(), 2.5));
      L.popup({closeButton: false, maxWidth: 320}).setLatLng(L.latLng(c.z, c.x))
        .setContent(c.t === 'x' ? `<b>${esc(c.label || 'Spot')}</b><span>from a shared route</span>` : M.describe(c.t, c.i)).openOn(map);
    });
    $('rsave').onclick = () => {
      const name = $('rname').value.trim() || route.goals.map(g => g.label).join(' + ');
      route.name = name;
      const all = JSON.parse(localStorage.getItem(SAVES) || '[]').filter(r => r.name !== name);
      all.unshift(pack(name));
      localStorage.setItem(SAVES, JSON.stringify(all.slice(0, 100)));
      savedUi(); out();
    };
    $('rshare').onclick = () => {
      const name = $('rname').value.trim() || route.name || route.goals.map(g => g.label).join(' + ');
      const data = pack(name);
      const code = 'ZTROUTE:' + btoa(unescape(encodeURIComponent(JSON.stringify(data))));
      const box = $('rsharebox');
      box.innerHTML = `<textarea readonly id="rcode" rows="3" aria-label="Route code">${esc(code)}</textarea>`
        + '<div class="ropts"><button type="button" class="rb" id="rcopy">Copy code</button><a class="rb" id="rfile">Download file</a><span class="d">Paste it into Import on their Map tab.</span></div>';
      const blob = new Blob([JSON.stringify(data, null, 1)], {type: 'application/json'});
      const a = $('rfile'); a.href = URL.createObjectURL(blob);
      a.download = `${name.replace(/[^\w\- ]+/g, '').trim().slice(0, 50) || 'route'}.ztroute.json`;
      $('rcopy').onclick = () => {
        const t = $('rcode'); t.select();
        (navigator.clipboard ? navigator.clipboard.writeText(code) : Promise.reject()).catch(() => document.execCommand('copy'))
          .finally(() => { $('rcopy').textContent = 'Copied'; });
      };
    };
    const redo = $('rredo');
    if (redo) redo.onclick = () => { const nm = route.name; const area = R.area; R.area = 'all'; R.start = {x: route.start.x, z: route.start.z, l: W.layers.indexOf(route.layer)}; keep(); build(); R.area = area; keep(); optsUi(); if (route) { route.name = nm; out(); } frame(); };
  }
  function savedUi() {
    const all = JSON.parse(localStorage.getItem(SAVES) || '[]'), el = $('rsaved');
    el.innerHTML = '<div class="rsavedhead"><h4>Saved routes</h4><button type="button" class="rb sm" id="rimport">Import</button></div><div id="rimportbox"></div>'
      + (all.length ? '' : '<div class="none">Nothing saved yet. Make a route and press Save, or Import one someone shared.</div>');
    all.forEach((r, k) => {
      const row = document.createElement('div'); row.className = 'rsaved';
      const lv = r.level != null ? ` &middot; level ${lvlText(r.level)}` : '';
      row.innerHTML = `<button type="button" class="rl" title="Show this route"><b>${esc(r.name)}</b><span>${r.stops.length} stops &middot; ${esc(LN(r.layer))}${lv}${r.from ? ' &middot; shared' : ''}</span></button><button type="button" class="x" title="Delete" aria-label="Delete saved route">&times;</button>`;
      row.querySelector('.rl').onclick = () => load(r);
      row.querySelector('.x').onclick = () => { all.splice(k, 1); localStorage.setItem(SAVES, JSON.stringify(all)); savedUi(); };
      el.appendChild(row);
    });
    $('rimport').onclick = () => {
      const b = $('rimportbox');
      if (b.innerHTML) { b.innerHTML = ''; return; }
      b.innerHTML = '<textarea id="rpaste" rows="3" placeholder="Paste a route code (ZTROUTE:...)" aria-label="Route code to import"></textarea>'
        + '<div class="ropts"><button type="button" class="rb go" id="rdoimp">Import</button><label class="rb">or a file<input type="file" id="rfilein" accept=".json,application/json" hidden></label></div><div id="rimpmsg" class="none"></div>';
      $('rdoimp').onclick = () => importText($('rpaste').value);
      $('rfilein').onchange = e => { const f = e.target.files[0]; if (f) f.text().then(importText); };
    };
  }
  function importText(text) {
    const msg = t => { const m = $('rimpmsg'); if (m) m.textContent = t; };
    let r;
    try {
      text = String(text || '').trim();
      r = JSON.parse(text.startsWith('ZTROUTE:') ? decodeURIComponent(escape(atob(text.slice(8).replace(/\s+/g, '')))) : text);
    } catch (e) { msg("That isn't a route code or route file."); return; }
    if (!r || r.zt !== 'route' || !Array.isArray(r.stops)) { msg("That isn't a route code or route file."); return; }
    if (r.game !== W.game) { msg(`That route is for ${r.game === 'botw' ? 'Breath of the Wild' : 'Tears of the Kingdom'}: import it on that game's Map tab.`); return; }
    if (!W.layers.includes(r.layer)) { msg('That route is on a layer this map does not have.'); return; }
    r.from = true;
    const all = JSON.parse(localStorage.getItem(SAVES) || '[]').filter(x => x.name !== r.name);
    all.unshift(r); localStorage.setItem(SAVES, JSON.stringify(all.slice(0, 100)));
    savedUi(); load(r);
  }
  // a stored stop back to something on this map: the same thing near the same spot, else a plain spot
  function resolve(s, li) {
    if (!Array.isArray(s) || s.length < 3) return null;
    if (typeof s[1] !== 'number' || typeof s[2] !== 'number') {  // old saves: [type, internal number]
      const src = s[0] === 'p' ? P.items[s[1]] : world.objects[s[1]];
      return src ? {t: s[0], i: s[1], x: src[0], z: src[1]} : null;
    }
    const [t, x, z, label, actor] = s;
    let best = null, bd = 1e9;
    if (t === 'p') {
      P.items.forEach((it, i) => { if (it[2] !== li || it[4] !== label) return; const d = Math.hypot(it[0] - x, it[1] - z); if (d < bd) { bd = d; best = i; } });
      if (best != null && bd < 30) return {t: 'p', i: best, x: P.items[best][0], z: P.items[best][1]};
    } else if (t === 'w') {
      world.objects.forEach((o, i) => {
        if (o[3] !== li || Math.abs(o[0] - x) > 12 || Math.abs(o[1] - z) > 12) return;
        const a = world.actors[o[6] != null ? o[6] : o[4]][0], d = Math.hypot(o[0] - x, o[1] - z) + (a === actor ? 0 : 6);
        if (d < bd) { bd = d; best = i; }
      });
      if (best != null && bd < 12) return {t: 'w', i: best, x: world.objects[best][0], z: world.objects[best][1]};
    }
    return {t: 'x', x, z, label: label || 'Spot', lost: true};
  }
  function load(r) {
    if (!world) return;
    R.goals = r.goals.map(g => ({...g})); R.loop = !!r.loop;
    if (r.warp) { R.warp = r.warp; R.warpCost = r.warpCost != null ? r.warpCost : R.warpCost; }
    keep(); goalsUi(); optsUi();
    if (r.layer !== M.layer) M.setLayer(r.layer);
    const li = W.layers.indexOf(r.layer);
    const stops = r.stops.map(s => resolve(s, li)).filter(Boolean).map(s => Object.assign(s, {y: r.goals.map(() => 0)}));
    // what each stop gives, worked out again from today's data (your enemy colors, your drop tables)
    const area = R.area;
    R.area = 'all';
    const cands = new Map(candidates(li).map(c => [c.t + c.i, c]));
    R.area = area;
    stops.forEach(s => { const c = cands.get(s.t + s.i); if (c) s.y = c.y; });
    const got = r.goals.map((g, gi) => stops.reduce((s, c) => s + c.y[gi], 0));
    const start = r.start || stops[0] || {x: 0, z: 0};
    const T = traveller(li), L_ = legsOf(start, stops, r.loop, T);
    route = {name: r.name, level: r.level != null ? r.level : null, lost: stops.filter(s => s.lost).length,
      layer: r.layer, start, stops, got, want: r.goals.map((g, gi) => g.qty || got[gi]), dist: L_.walk, legs: L_.legs, warps: L_.warps, warpOn: T.on, warpCount: T.count, goals: r.goals};
    if (M.hideProgress) M.hideProgress();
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
    const seq = [route.start, ...route.stops, ...(R.loop ? [route.start] : [])];
    const pts = seq.map(c => proj(c.x, c.z));
    ctx.save();
    ctx.lineJoin = 'round';
    // one path for walking legs; a warp leg starts at the warp point instead of the previous stop
    const path = () => {
      ctx.beginPath();
      for (let k = 1; k < seq.length; k++) {
        const leg = route.legs && route.legs[k - 1];
        if (leg && leg.path && leg.path.length > 1) {
          leg.path.forEach((p, n) => { const [x, y] = proj(p.x, p.z); if (n) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
          continue;
        }
        const from = leg && leg.warp ? proj(leg.warp.x, leg.warp.z) : pts[k - 1];
        ctx.moveTo(from[0], from[1]); ctx.lineTo(pts[k][0], pts[k][1]);
      }
    };
    path(); ctx.strokeStyle = 'rgba(12,14,16,.8)'; ctx.lineWidth = 6; ctx.stroke();
    ctx.strokeStyle = '#e7a07f'; ctx.lineWidth = 3; ctx.setLineDash([8, 5]); ctx.stroke(); ctx.setLineDash([]);
    // warp points used: a blue diamond
    (route.legs || []).forEach(leg => {
      if (!leg.warp) return;
      const [wx, wy] = proj(leg.warp.x, leg.warp.z);
      if (!vis(wx, wy, 12)) return;
      ctx.fillStyle = '#6cb2e8'; ctx.strokeStyle = '#0c0e10'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(wx, wy - 9); ctx.lineTo(wx + 7, wy); ctx.lineTo(wx, wy + 9); ctx.lineTo(wx - 7, wy); ctx.closePath(); ctx.fill(); ctx.stroke();
    });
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
      if (c.t !== 'x') drawn.push([x, y, c.t, c.i]);
    });
    ctx.restore();
  });

  // ---- options
  function optsUi() {
    box.querySelectorAll('[data-a]').forEach(b => { b.classList.toggle('on', b.dataset.a === R.area); b.setAttribute('aria-pressed', String(b.dataset.a === R.area)); });
    $('rloop').checked = R.loop; $('rmax').value = R.max;
    box.querySelectorAll('[data-w]').forEach(b => { b.classList.toggle('on', b.dataset.w === R.warp); b.setAttribute('aria-pressed', String(b.dataset.w === R.warp)); });
    $('rwc').value = R.warpCost; $('rwcost').style.display = R.warp === 'cost' ? '' : 'none';
    const nw = warps(W.layers.indexOf(M.layer)).length;
    const kinds = [...new Set((W.warps || []).filter(w => w[2] === W.layers.indexOf(M.layer)).map(w => w[5] + 's'))].join(', ');
    $('rwnote').textContent = R.warp === 'walk' ? '' : nw ? `uses the ${nw} of ${warpTotal(W.layers.indexOf(M.layer))} warp points your save has unlocked on the ${LN(M.layer)} (${kinds})` : `nothing unlocked to warp to on the ${LN(M.layer)} yet`;
    $('rstartlbl').textContent = R.start ? `start set on the ${LN(W.layers[R.start.l])}` : 'starts from the middle of the view';
    $('rlayer').textContent = 'on the ' + LN(M.layer);
  }
  box.querySelectorAll('[data-a]').forEach(b => b.onclick = () => { R.area = b.dataset.a; keep(); optsUi(); });
  box.querySelectorAll('[data-w]').forEach(b => b.onclick = () => { R.warp = b.dataset.w; keep(); optsUi(); if (route) { build(); } });
  $('rwc').onchange = () => { R.warpCost = Math.max(0, +$('rwc').value || 0); keep(); if (route) build(); };
  $('rloop').onchange = () => { R.loop = $('rloop').checked; keep(); if (route) build(); };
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
  $('rgo').onclick = async () => { await build(); frame(); };
  $('rbest').onclick = () => best();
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
    // anything that drops, sits in a chest, or lies around (plants, bugs, fish, ore...)
    const names = new Set([...Object.values(world.item_names), ...world.actors.filter(a => a[1] && a[2] !== 'enemy').map(a => a[1])]);
    R.goals = list.filter(([n]) => names.has(n)).map(([n, q]) => ({type: 'item', key: n, label: n, qty: Math.max(1, Math.round(q) || 1), minp: 1}));
    R.area = 'all';
    // enough stops for the whole list: drops come a fraction at a time, so allow a few stops per item
    const need = R.goals.reduce((n, g) => n + g.qty, 0);
    R.max = Math.max(R.max | 0, Math.min(300, Math.ceil(need * 2.5)));
    keep(); goalsUi(); optsUi();
    box.scrollIntoView({block: 'start'});
    if (R.goals.length) best();
    const missing = list.filter(([n]) => !names.has(n)).map(([n]) => n);
    if (missing.length) $('rout').insertAdjacentHTML('afterbegin', `<div class="none">Not found on the map: ${esc(missing.join(', '))} (bought in shops or from quests).</div>`);
  }
  M.onRoute.push(fromLink);
  M.onWorld.push(d => { world = d; if (!pending.length) restore(); pending.splice(0).forEach(fromLink); });
  // a new save: the route stays exactly as it was; only the blood moon line and the warp count change
  M.onSave.push(() => {
    const el = $('rout').querySelector('.rmoon');
    if (el && route) el.outerHTML = moonNote();
    optsUi();
  });
  if (M.world) world = M.world;

  goalsUi(); optsUi(); savedUi();
})();
