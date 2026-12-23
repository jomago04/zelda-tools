"""World index for the built-in map: every useful placed object, place names and enemy drop tables, read from your own
game files (mods first) and cached in world-cache/<game>.json. Nothing from the games ships in this repo.

TotK
  placements  Banc/MainField/<cell>_{Static,Dynamic}   surface      Banc/MainField/Sky/*      sky
              Banc/MainField/Cave/*, DeepHole/*          surface      Banc/MinusField/<cell>_*  depths
              MergedActor* entries point at Banc/.../Merged/*.bcett: their actors are placed relative to the entry
  places      LocationMarker actors, names from Mals LocationMsg/Location.msbt and Dungeon.msbt
  drops       Pack/Actor/<enemy>.pack: Component/DropParam -> DropTable(s) -> DropTableElementList(s)
BotW
  placements  Map/MainField/<cell>/<cell>_{Static,Dynamic}.smubin (DLC copy first, then the base game)
  places      Map/MainField/Static.smubin LocationMarker, names from Message/Msg_USen StaticMsg/LocationMarker.msbt
  drops       Actor/Pack/<enemy>.sbactorpack: Actor/DropTable/<x>.bdrop (AAMP)

The cache is rebuilt when the game files, the mod list or this file's VERSION change.
"""
import hashlib, json, os, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
CACHE = HERE / 'world-cache'
VERSION = 10

# what we keep, by actor name; anything else is kept only when the game gives it an English name (minus scenery)
KINDS = [  # (kind, test on the actor name)
    ('enemy', lambda a: a.startswith('Enemy_')),
    ('ore', lambda a: a.startswith(('Obj_Mineral', 'Obj_Ore', 'Obj_LiftRockGerudo', 'Obj_Zonaite'))),
    ('material', lambda a: a.startswith(('Item_', 'PlayerStole', 'MinusRupee', 'LightBall')) or re.search(r'Fu?it(_Static)?$', a) is not None),
    ('weapon', lambda a: a.startswith(('Weapon_', 'Armor_'))),
    ('chest', lambda a: a.startswith('TBox_')),
    ('animal', lambda a: a.startswith('Animal_')),
    ('npc', lambda a: a.startswith('Npc_')),
]
FALLBACK_NAMES = {'Obj_MineralGrain': 'Ore chunk', 'Obj_MineralBury': 'Ore Deposit (buried)', 'Obj_LiftRockGerudo': 'Liftable rock', 'Obj_LiftRockGerudo_Korok': 'Liftable rock (Korok)'}
SKIP = re.compile(r'^(Obj_Tree|Obj_Plant|Obj_Grass|Obj_Rock|Obj_Bush|Obj_Flower|FldObj|TwnObj|SkyObj|CaveObj|DgnObj|AsbObj|Area|Anchor|'
                  r'MergedActor|InsectSoundLocator|ForbidAutoPlacement|DestinationAnchor|EventRequest|AreaCulling|AreaInvalidate)')


def kind_of(actor, named):
    for k, test in KINDS:
        if test(actor):
            return k
    if named and not SKIP.match(actor):
        return 'object'
    return None


# ---------------------------------------------------------------- TotK
def _totk(folder):
    from fuse import Game
    from byml import parse
    from botw_inv import sarc, msbt
    g = Game(folder)
    names = g.names()[0]
    files = g.files

    places_text = {}
    mals = next(p for p in files if p.startswith('Mals/USen.Product'))
    for k, v in sarc(g.file(mals)[0]).items():
        if k.startswith('LocationMsg/') and k.endswith('.msbt'):
            places_text.update(msbt(v))

    tops = []
    for p in files:
        if re.match(r'Banc/MainField/[A-J]-\d+_(Static|Dynamic)\.bcett\.byml\.zs$', p):
            tops.append((p, 'surface'))
        elif re.match(r'Banc/MainField/(Cave|DeepHole)/[^/]+\.bcett\.byml\.zs$', p):
            tops.append((p, 'surface'))
        elif re.match(r'Banc/MainField/Sky/[^/]+\.bcett\.byml\.zs$', p):
            tops.append((p, 'sky'))
        elif re.match(r'Banc/MinusField/[A-J]-\d+_(Static|Dynamic)\.bcett\.byml\.zs$', p):
            tops.append((p, 'depths'))

    objs, places, seen = [], [], set()
    towers = []  # [x, z, layer, key, name]: Skyview Towers (the launch cannon carries its tower number)
    # how big a place is (when its name shows as you zoom in): 1 regions, 2 big, 4 middle, 8 small, 0 markers (shrines...)
    cat = {}
    try:
        rs = next(f for f in files if f.startswith('RSDB/Location.Product'))
        for row in parse(g.file(rs)[0]):
            cat[row.get('__RowId', '').split('/')[-1].split('.')[0]] = row.get('Category') or ''
    except Exception:  # noqa: BLE001
        pass

    def level(key):
        c = cat.get(key, '')
        if key.startswith('MapArea_') or c == 'Ground':
            return 1
        if c.startswith('SpotBig') or c in ('City', 'Dungeon', 'SkyArchipelago', 'Underground'):
            return 2
        if c.startswith('SpotMiddle') or c in ('Tower', 'Stable'):
            return 4
        if c.startswith('Spot'):
            return 8
        return 0

    def walk(path, layer, off, depth=0):
        try:
            d, _ = g.file(path)
        except KeyError:
            return
        for a in parse(d).get('Actors', []):
            act = a.get('Gyaml', '')
            t = a.get('Translate') or [0, 0, 0]
            x, y, z = t[0] + off[0], t[1] + off[1], t[2] + off[2]
            dyn = a.get('Dynamic') or {}
            if act.startswith('MergedActor') and 'BancPath' in dyn and depth < 3:
                walk(dyn['BancPath'].removesuffix('.bcett.byml') + '.bcett.byml.zs', layer, (x, y, z), depth + 1)
                continue
            if act == 'FldObj_Cannon_A_01' and dyn.get('TowerNo'):
                tk = dyn['TowerNo']
                towers.append([round(x, 1), round(z, 1), layer, tk, places_text.get(tk) or f'Skyview Tower {tk[5:]}'])
            if act == 'LocationMarker':
                key = dyn.get('Location')
                nm = places_text.get(key) if key else None
                if nm:
                    places.append([round(x, 1), round(z, 1), 'sky' if cat.get(key) == 'SkyArchipelago' else layer, nm, key, level(key)])
                continue
            h = a.get('Hash')
            if h in seen:
                continue
            nm = names.get(act)
            k = kind_of(act, bool(nm))
            if not k:
                continue
            seen.add(h)
            extra = {}
            for dk, dv in dyn.items():  # a chest's contents, an enemy's dropped item (an actor name, not a table tag)
                if 'Drop' in dk and isinstance(dv, str) and dv:
                    a2 = dv.split('/')[-1].split('.')[0]
                    if re.match(r'^[A-Z][A-Za-z]*_[A-Za-z0-9_]+$', a2):
                        extra['drop'] = a2
            if dyn.get('IsLevelSensorTarget'):  # this enemy changes color as you progress
                extra['lsm'] = 1
            objs.append((act, k, round(x, 1), round(y, 1), round(z, 1), layer, extra, h))

    for p, layer in tops:
        walk(p, layer, (0, 0, 0))

    # enemy scaling (GameBalance/LevelSensorTargetDefine in Bootup): points per enemy type from the save's
    # counters (defeats, plus no-damage defeats, headshots, perfect dodges and guards at their rates), and each
    # family's colors with the level they need. The thresholds are on BotW's scale, so the same 0.014 conversion
    # is assumed (TotK keeps it in the game code, not the files): an estimate.
    scaling = None
    try:
        bo = sarc(g.file(next(f for f in files if f.startswith('Pack/Bootup.') and f.endswith('.pack.zs')))[0])
        ls = parse(bo[next(k for k in bo if k.startswith('GameBalance/LevelSensorTargetDefine/'))])
        scaling = {'per_point': 0.014, 'estimate': True,
                   'rates': {k: ls.get(k, 0) for k in ('NoDamageDefeatedRate', 'HeadShotRate', 'JustAvoidRate', 'GuardJustRate')},
                   'counters': [[p['Point']] + [p['LevelSensorGameDataElement'].get(h, 0) for h in
                                ('DefeatedNumGameDataHash', 'DefeatedNoDamageCountHash', 'HeadShotCountHash',
                                 'JustAvoidCountHash', 'GuardJustCountHash')] for p in ls.get('PointDefineList', [])],
                   'series': [[[e['ActorName'], e['ConvertPointThreshold']] for e in gr['Elements'] if e.get('ActorName')]
                              for gr in ls.get('EnemyGroupList', [])]}
    except Exception:  # noqa: BLE001
        scaling = None
    series_actors = {a for sr in (scaling or {}).get('series', []) for a, _ in sr}
    # drop tables for every enemy that's placed, and every color one can turn into
    drops = {}
    for act in sorted({o[0] for o in objs if o[1] in ('enemy', 'ore')} | series_actors):  # enemies, ore deposits, colors
        try:
            pk = sarc(g.file(f'Pack/Actor/{act}.pack.zs')[0])
        except Exception:  # noqa: BLE001
            continue
        res = {k.removeprefix('Work/').replace('.gyml', '.bgyml'): v for k, v in pk.items()}

        def doc(ref):
            k = ref.removeprefix('Work/').replace('.gyml', '.bgyml')
            if k in res:
                return parse(res[k])
            try:
                return parse(g.file(k + '.zs')[0]) if (k + '.zs') in files else (parse(g.file(k)[0]) if k in files else None)
            except Exception:  # noqa: BLE001
                return None

        def field(ref, key, depth=0):
            dd = doc(ref)
            if dd is None or depth > 4:
                return None
            if key in dd:
                return dd[key]
            return field(dd['$parent'], key, depth + 1) if '$parent' in dd else None

        dp = next((k for k in res if k.startswith('Component/DropParam/')), None)
        tables = field('Work/' + dp.replace('.bgyml', '.gyml'), 'DropTableResourceList') if dp else None
        out = {}
        for tref in tables or []:
            tname = tref.split('/')[-1].split('.')[0]
            kind = 'depths' if 'Minus' in tname else 'normal' if tname.endswith('_Normal') or tname.endswith('Normal') else None
            if not kind or kind in out:
                continue
            rolls = []
            for lref in field(tref, 'DropTableElementResourceList') or []:
                ld = doc(lref) or {}
                lo, hi = ld.get('MinNumberOfDropChance', 1), ld.get('MaxNumberOfDropChance', 1)
                items = [[e['DropActorName'].split('/')[-1].split('.')[0], e.get('DropProbability', 0)]
                         for e in ld.get('DropTableElement', []) if e.get('DropProbability', 0) > 0 and e.get('DropActorName')]
                if items:
                    rolls.append({'n': [lo, hi], 'items': items})
            if rolls:
                out[kind] = rolls
        # the horn: not in the drop tables, it's attached to the enemy and always drops when you defeat it
        hk = next((k for k in res if k.startswith('Ecosystem/HornTypeAndAttachmentMappingTable/')), None)
        maps = (parse(pk[hk]) or {}).get('HornTypeAndAttachmentMapping', []) if hk and hk in pk else []
        horn = next((m.get('AttachmentName') for m in maps if m.get('HornType') == 'Default' and m.get('AttachmentName')), None) \
            or next((m.get('AttachmentName') for m in maps if m.get('AttachmentName')), None)
        if horn:
            ha = horn.split('/')[-1].split('.')[0]
            for kind in ('normal', 'depths'):
                out.setdefault(kind, []).insert(0, {'n': [1, 1], 'items': [[ha, 100.0]], 'horn': 1})
        if out:
            drops[act] = out
    return objs, places, drops, names, towers, scaling


# ---------------------------------------------------------------- BotW
BDROP_NAMES = (['Header', 'TableNum', 'RepeatNumMin', 'RepeatNumMax', 'ApproachType', 'OccurrenceSpeedType', 'ColumnNum']
               + [f'Table{i:02d}' for i in range(1, 31)] + [f'ItemName{i:02d}' for i in range(1, 41)]
               + [f'ItemProbability{i:02d}' for i in range(1, 41)] + ['Normal', 'Normal2', 'Normal3', 'Normal4', 'Normal5'])


def _botw(folder):
    import aamp
    import byml
    from botw_armor import BotW, yaz0
    from botw_inv import sarc, msbt
    g = BotW(folder)
    names = dict(g.names()[0])
    info = g.actor_info()[0]
    for a, r in info.items():  # a world item (Item_Mushroom_D) is named under its bag twin (systemSameGroupActorName)
        twin = r.get('systemSameGroupActorName')
        if a not in names and twin and names.get(twin):
            names[a] = names[twin]

    def load(path):
        try:
            return byml.parse(yaz0(g.file(path, dlc=True)[0]))
        except FileNotFoundError:
            return None

    objs, seen = [], set()
    for col in 'ABCDEFGHIJ':
        for row in range(1, 9):
            cell = f'{col}-{row}'
            for part in ('Static', 'Dynamic'):
                d = load(f'Map/MainField/{cell}/{cell}_{part}.smubin')
                for o in (d or {}).get('Objs', []):
                    act = o.get('UnitConfigName', '')
                    h = o.get('HashId')
                    if h in seen:
                        continue
                    nm = names.get(act)
                    k = kind_of(act, bool(nm))
                    if not k:
                        continue
                    seen.add(h)
                    t = o.get('Translate') or [0, 0, 0]
                    prm = o.get('!Parameters') or {}
                    extra = {}
                    if prm.get('DropActor'):
                        extra['drop'] = prm['DropActor']
                    if prm.get('SharpWeaponJudgeType') is not None:
                        extra['rank'] = prm.get('SharpWeaponJudgeType')
                    if prm.get('LevelSensorMode'):  # 0 or missing: this enemy never changes color
                        extra['lsm'] = prm['LevelSensorMode']
                    objs.append((act, k, round(t[0], 1), round(t[1], 1), round(t[2], 1), 'surface', extra, h))

    places = []
    d = load('Map/MainField/Static.smubin') or {}
    text = {}
    for name, romfs, aoc in reversed(g.roots):
        for root in (romfs, aoc):
            p = root / 'Pack' / 'Bootup_USen.pack'
            if not p.exists():
                continue
            boot = sarc(p.read_bytes())
            key = next((k for k in boot if k.startswith('Message/Msg_USen')), None)
            if key:
                for k, v in sarc(yaz0(boot[key])).items():
                    if 'LocationMarker' in k and k.endswith('.msbt'):
                        text.update(msbt(v))
    areas = []  # every area name with the zoom level it shows at (1 regions ... 8 small spots)
    for name, romfs, aoc in g.roots:
        bp = romfs / 'Pack' / 'Bootup.pack' if romfs else None
        if bp and bp.exists():
            try:
                bo = sarc(bp.read_bytes())
                if 'Map/MainField/Location.smubin' in bo:
                    areas = byml.parse(yaz0(bo['Map/MainField/Location.smubin'])) or []
                    break
            except Exception:  # noqa: BLE001
                pass
    got = set()
    for m in list(areas) + d.get('LocationPointer', []) + d.get('LocationMarker', []):  # areas, named spots, markers (shrines...)
        key = m.get('MessageID')
        t = m.get('Translate') or {}
        if key and text.get(key) and key not in got:
            got.add(key)
            places.append([round(t.get('X', 0), 1), round(t.get('Z', 0), 1), 'surface', text[key], key, m.get('ShowLevel', 0)])

    towers = [[round(m['Translate']['X'], 1), round(m['Translate']['Z'], 1), 'surface', m['MessageID'], text.get(m['MessageID'], m['MessageID'])]
              for m in d.get('LocationMarker', []) if m.get('Icon') == 'Tower' and m.get('MessageID')]
    # enemy scaling (Ecosystem/LevelSensor in Bootup.pack): kill points per enemy type, and each family's colors
    # with the level they need. The map shows what a scalable enemy will likely be at your save's points.
    scaling = None
    for name, romfs, aoc in g.roots:
        bp = romfs / 'Pack' / 'Bootup.pack' if romfs else None
        if bp and bp.exists():
            try:
                bo = sarc(bp.read_bytes())
                if 'Ecosystem/LevelSensor.sbyml' in bo:
                    ls = byml.parse(yaz0(bo['Ecosystem/LevelSensor.sbyml']))
                    scaling = {'per_point': ls['setting']['Level2EnemyPower'],
                               'flags': [[f['name'], f['point']] for f in ls.get('flag', [])],
                               'series': [[[a['name'], a['value']] for a in sr['actors']] for sr in ls.get('enemy', [])]}
                    break
            except Exception:  # noqa: BLE001
                pass
    series_actors = {a for sr in (scaling or {}).get('series', []) for a, _ in sr if a.startswith('Enemy_')}
    drops = {}
    for act in sorted({o[0] for o in objs if o[1] in ('enemy', 'ore')} | series_actors):  # enemies, ore, and every color an enemy can become
        pk = g.actor_pack(act)
        tab = next((v for k, v in pk.items() if k.endswith('.bdrop')), None)
        if not tab:
            continue
        try:
            first = aamp.parse(tab, BDROP_NAMES)['objects']
            hdr = first.get('Header', {})
            tnames = [hdr.get(f'Table{i:02d}') for i in range(1, (hdr.get('TableNum') or 0) + 1)]
            objs_ = aamp.parse(tab, BDROP_NAMES + [t for t in tnames if t])['objects']
        except Exception:  # noqa: BLE001
            continue
        out = {}
        for tn in tnames:
            if not tn or tn not in objs_:
                continue
            t = objs_[tn]
            items = [[t.get(f'ItemName{i:02d}'), t.get(f'ItemProbability{i:02d}', 0)]
                     for i in range(1, (t.get('ColumnNum') or 0) + 1) if t.get(f'ItemName{i:02d}')]
            items = [it for it in items if it[1] and it[1] > 0]
            if items:
                out.setdefault('normal' if tn == 'Normal' else tn.lower(), [{'n': [t.get('RepeatNumMin', 1), t.get('RepeatNumMax', 1)], 'items': items}])
        if out:
            drops[act] = out
    return objs, places, drops, names, towers, scaling


# ---------------------------------------------------------------- cache
def _files(root):
    """short fingerprint of every file under a mod folder (name, size, time): a folder's own time misses changes deeper in"""
    h = hashlib.sha1()
    for d, dirs, names in os.walk(root):
        dirs.sort()
        for n in sorted(names):
            p = os.path.join(d, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(f'{os.path.relpath(p, root)}|{st.st_size}|{int(st.st_mtime)}\n'.encode('utf-8', 'replace'))
    return h.hexdigest()[:16]


def _stamp(game, folder):
    """changes when the game files or mods do (mtimes of the mod folders and the files we read)"""
    f = Path(folder)
    parts = [str(VERSION)]
    if game == 'totk':
        parts += [str(int((f / 'romfs' / 'index.json').stat().st_mtime)), (f / 'totk.ini').read_text(errors='replace') if (f / 'totk.ini').exists() else '']
        mods = f / 'mods'
        if mods.is_dir():
            parts += [f'{d.name}:{int(d.stat().st_mtime)}' for d in sorted(mods.iterdir())]
    else:
        # which mods are active and the files in them; not the log's own time, the game writes to it the whole time it runs
        from botw_armor import BotW
        parts += [f'{root}:{_files(root)}' for _, root in BotW(f).mods]
        parts += [str(int((f / 'extracted').stat().st_mtime)) if (f / 'extracted').exists() else '']
    return '|'.join(parts)


def build(game, folder):
    t = time.time()
    objs, places, drops, names, towers, scaling = (_totk if game == 'totk' else _botw)(folder)
    # every color a scalable enemy can turn into is an actor too, even if none is placed as that color
    extra_enemies = {a for sr in (scaling or {}).get('series', []) for a, _ in sr if a.startswith('Enemy_')}
    actors = sorted({o[0] for o in objs} | extra_enemies)
    ai = {a: i for i, a in enumerate(actors)}
    kinds = sorted({o[1] for o in objs})
    ki = {k: i for i, k in enumerate(kinds)}
    layers = ['surface', 'depths', 'sky']
    data = {
        'game': game, 'version': VERSION, 'built': time.time(), 'seconds': 0,
        'layers': layers, 'kinds': kinds,
        'actors': [],  # [actor, English name, kind], filled below
        # objects: [x, z, y, layer, actor index, extra or 0]
        'objects': [[o[2], o[4], o[3], layers.index(o[5]), ai[o[0]], o[6] or 0] for o in objs],
        'places': places,
        'drops': drops,
        'towers': towers,
        'scaling': scaling,
        'item_names': {},  # filled below: names of everything that can drop or sit in a chest
    }
    hashes = [o[7] or 0 for o in objs]  # each object's id in the save; kept beside the index, not sent to the page
    kind_of_actor = {a: 'enemy' for a in extra_enemies}
    for o in objs:
        kind_of_actor.setdefault(o[0], o[1])
    def name_for(a):
        """English name; variants (Enemy_X_AllDay, Item_X_Static) fall back to the base actor's name"""
        if names.get(a):
            return names[a]
        parts = a.split('_')
        while len(parts) > 2:
            parts.pop()
            if names.get('_'.join(parts)):
                return names['_'.join(parts)]
        return FALLBACK_NAMES.get(re.sub(r'_[A-Z]?_?\d+$', '', a), '')
    data['actors'] = [[a, name_for(a), kind_of_actor[a]] for a in actors]
    wanted = {it[0] for tabs in drops.values() for rolls in tabs.values() for r in rolls for it in r['items']}
    wanted |= {o[6]['drop'] for o in objs if o[6] and o[6].get('drop')}
    data['item_names'] = {a: name_for(a) for a in sorted(wanted) if name_for(a)}
    data['seconds'] = round(time.time() - t, 1)
    data['_hashes'] = hashes
    return data


def get(game, rebuild=False):
    """the cached index for a game, rebuilt when the game files or mods changed"""
    cfg = json.loads((HERE / 'config.json').read_text())
    folder = cfg[game]
    stamp = _stamp(game, folder)
    path = CACHE / f'{game}.json'
    if path.exists() and not rebuild:
        try:
            d = json.loads(path.read_text(encoding='utf-8'))
            if d.get('stamp') == stamp:
                return d
        except Exception:  # noqa: BLE001
            pass
    d = build(game, folder)
    d['stamp'] = stamp
    CACHE.mkdir(exist_ok=True)
    (CACHE / f'{game}-ids.json').write_text(json.dumps({'stamp': stamp, 'ids': d.pop('_hashes')}, separators=(',', ':')), encoding='utf-8')
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, separators=(',', ':')), encoding='utf-8')
    tmp.replace(path)
    return d


def ids(game):
    """each world object's id in the save (same order as the index's objects), or None if not built yet"""
    path = CACHE / f'{game}-ids.json'
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return None
    return d['ids']


if __name__ == '__main__':  # python -I world_index.py botw|totk [--rebuild]
    game = sys.argv[1] if len(sys.argv) > 1 else 'totk'
    t = time.time()
    d = get(game, '--rebuild' in sys.argv)
    c = Counter(d['actors'][o[4]][2] for o in d['objects'])
    lc = Counter(d['layers'][o[3]] for o in d['objects'])
    print(f"{game}: {len(d['objects'])} objects, {len(d['places'])} places, {len(d['drops'])} enemies with drops "
          f"(built in {d['seconds']}s, total {time.time() - t:.1f}s)")
    print(' kinds:', dict(c.most_common()))
    print(' layers:', dict(lc))
    print(' size:', round((CACHE / f'{game}.json').stat().st_size / 1e6, 1), 'MB')

