"""The Map tab: one map per game with your progress, every useful placed object, place names, search, and links in from
the other tabs. The world data comes from world_index.py (your own game files, cached); this writes <game>-map.html.
usage: python -I worldmap.py botw|totk [--no-open]
"""
import html, json, sys, time, webbrowser
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s map</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="web/leaflet/leaflet.css?v=%(v)s"><link rel="stylesheet" href="web/worldmap.css?v=%(v)s">
</head><body>
<div id="wm">
 <aside id="side" aria-label="Map controls">
  <div class="sidehead"><b>%(title)s</b><button type="button" id="collapse" title="Hide this panel" aria-label="Hide panel">&lsaquo;</button></div>
  <input type="search" id="find" placeholder="Search anything: Silent Princess, Hinox, a shrine..." autocomplete="off" aria-label="Search the map">
  <div id="results" class="results" role="listbox"></div>
  <div id="layerseg" class="seg wide" role="group" aria-label="Map layer"></div>
  <section><h3>Your progress <span class="hbtns"><button type="button" class="hb" id="catsall" title="Show every category">All</button><button type="button" class="hb" id="catsnone" title="Hide every category">None</button><label class="mini"><input type="checkbox" id="showdone"> finished</label></span></h3><div id="progress" class="groups"></div></section>
  <section><h3>Everything in the world <span class="hbtns"><button type="button" class="hb" id="kindsnone" title="Hide everything in this section">None</button></span></h3><div id="world" class="groups"></div></section>
  <section><h3>Map</h3><label class="row"><input type="checkbox" id="places" checked> Place names</label></section>
  <div class="foot" id="foot"></div>
 </aside>
 <button type="button" id="expand" title="Show the panel" aria-label="Show panel">&rsaquo;</button>
 <div id="map" role="application" aria-label="Map"></div>
</div>
<script>window.WM=%(wm)s;</script>
<script src="web/leaflet/leaflet.js?v=%(v)s"></script><script src="web/zt-tiles.js?v=%(v)s"></script><script src="web/worldmap.js?v=%(v)s"></script><script src="web/walls.js?v=%(v)s"></script><script src="web/routes.js?v=%(v)s"></script>
</body></html>"""


def warp_points(game, cat, sav, w, layers, spot):
    """Every place you can warp to, and whether your save has it unlocked: [x, z, layer index, name, unlocked, type].
    BotW: a shrine is unlocked once you've entered it (Enter_/Clear_DungeonNNN), a tower once activated (MapTower_NN).
    TotK: a shrine once its state is Open/Enter/Clear (DungeonState.DungeonNNN), a lightroot once lit (Open),
    a Skyview Tower once its launch cannon is open (IsOpenCannon.TowerNN)."""
    out = []
    li = lambda name: layers.index(name) if name in layers else 0
    if game == 'botw':
        from botw_inv import save_flags
        from botw_track import crc
        by = save_flags(sav)
        on = lambda f: bool((by.get(crc(f)) or [0])[0])
        for x in cat['categories'].get('Shrines', []):
            sp = spot(x)
            mid = x['flag'].removeprefix('Clear_')
            if sp:
                out.append([sp[0], sp[1], li(sp[2]), x['name'], int(on(x['flag']) or on('Enter_' + mid)), 'shrine'])
        for t in w.get('towers', []):
            out.append([t[0], t[1], li(t[2]), t[4], int(on('MapTower_' + t[3][5:])), 'tower'])
    else:
        import totk_track as tt
        st, _ = tt.read_save(sav)
        open_states = {tt.mm3('Open'), tt.mm3('Enter'), tt.mm3('Clear')}
        for c, kind in (('Shrines', 'shrine'), ('Lightroots', 'lightroot')):
            for x in cat['categories'].get(c, []):
                sp = spot(x)
                if sp:
                    v = st.get(int(x['flag'].split(':', 1)[1]), 0)
                    out.append([sp[0], sp[1], li(sp[2]), x['name'], int(v in open_states), kind])
        for t in w.get('towers', []):
            out.append([t[0], t[1], li(t[2]), t[4], int(bool(st.get(tt.mm3('IsOpenCannon.' + t[3]), 0))), 'tower'])
    return out


def enemy_level(game, sav, w):
    """BotW enemy scaling: every kill of a listed enemy type adds its points (Defeated_<enemy>_Num x point);
    points x Level2EnemyPower is the level each enemy family's colors are checked against."""
    sc = w.get('scaling')
    if not sc or not sav:
        return None
    if game == 'totk':  # each enemy type: Point x (defeats + no-damage x rate + headshots x rate + dodges + guards)
        import totk_track as tt
        st, _ = tt.read_save(sav)
        r = sc['rates']
        mult = [1, r['NoDamageDefeatedRate'], r['HeadShotRate'], r['JustAvoidRate'], r['GuardJustRate']]
        points = sum(c[0] * sum(m * (st.get(h, 0) or 0) for m, h in zip(mult, c[1:])) for c in sc['counters'])
        return {'points': round(points), 'power': round(points * sc['per_point'], 2), 'estimate': True}
    from botw_inv import save_flags
    from botw_track import crc
    by = save_flags(sav)
    points = sum((((by.get(crc(f)) or [0])[0]) or 0) * pt for f, pt in sc['flags'])
    return {'points': round(points), 'power': round(points * sc['per_point'], 2)}


def make(game, cfg):
    import world_index
    from report import spot
    folder = Path(cfg[game])
    w = world_index.get(game)  # builds or reuses world-cache/<game>.json
    if game == 'botw':
        import botw_track as t
        title = 'Breath of the Wild'
    else:
        import totk_track as t
        title = 'Tears of the Kingdom'
    cat = t.catalog(folder, HERE / f'catalog-{game}.json')
    sav = t.newest_save(folder)
    done = t.check(cat, sav)
    try:
        from progress_icons import progress_icons
        pics = progress_icons(game, folder, cat)
    except Exception:  # noqa: BLE001
        pics = {'cat': {}, 'item': {}}
    layers = w['layers']
    cats, items = [], []
    names = [c for c in t.ORDER if c in cat['categories']] + [c for c in cat['categories'] if c not in t.ORDER]
    for c in names:
        its = cat['categories'][c]
        located = 0
        ci = len(cats)
        for x in its:
            sp = spot(x)
            if not sp:
                continue
            located += 1
            items.append([sp[0], sp[1], layers.index(sp[2]) if sp[2] in layers else 0, ci, x['name'],
                          1 if done.get(x['flag'], False) else 0, x.get('where') or '', x.get('guide') or ''])
        if located:
            cats.append({'name': c, 'icon': pics['cat'].get(c) or '', 'total': located,
                         'done': sum(1 for i in items if i[3] == ci and i[5])})
    wm_warps = warp_points(game, cat, sav, w, layers, spot)
    moon = None
    if game == 'botw' and sav:
        try:
            b = t.blood_moon(sav)
            moon = {'seconds': b['seconds'], 'tonight': b['nights'] == [1], 'started': b['left_plateau']}
        except Exception:
            moon = None
    gone = []
    if game == 'totk' and sav:
        try:  # killed and picked since the last blood moon, plus the learned estimate
            import totk_moon
            import world_index
            m = totk_moon.info(sav, w, world_index.ids('totk'))
            gone = m.pop('gone')
            moon = {**m, 'when': totk_moon.when(m)}
        except Exception:  # noqa: BLE001
            moon = None
    wm = {'game': game, 'title': title, 'warps': wm_warps, 'scale': enemy_level(game, sav, w), 'moon': moon, 'gone': gone, 'layers': layers if game == 'totk' else ['surface'],
          'progress': {'cats': cats, 'items': items}, 'world': f'world/{game}.json?v={int(w["built"])}',
          'saved': time.strftime('%b %d, %I:%M %p', time.localtime(sav.stat().st_mtime)) if sav else ''}
    v = max(int(f.stat().st_mtime) for f in (HERE / 'web').rglob('*.*'))
    out = HERE / f'{game}-map.html'
    out.write_text(PAGE % {'title': html.escape(title), 'v': v, 'wm': json.dumps(wm, separators=(',', ':')).replace('</', '<\\/')},
                   encoding='utf-8')
    return out, w


if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'totk').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    out, w = make(game, cfg)
    print(f"{len(w['objects'])} objects, {len(w['places'])} places\n{out}")
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
