"""TotK completion tracker.
Collectibles come from TotK Unexplored's list (github.com/lud99/totk-unexplored, downloaded once). Quests, Dragon's
Tears, the compendium, names, and the objmap object IDs come from your own game files (cached in catalog-totk.json).
usage: python -I totk_track.py <TotK recomp folder> [--out page.html]"""
import collections, json, math, struct, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import links  # noqa: E402

DATA_URL = 'https://raw.githubusercontent.com/lud99/totk-unexplored/main/romfs/map_data.json'
SAVE_TYPE_HASH = 0xa3db7114
CATALOG_VERSION = 4

def mm3(s):
    from murmur import murmur3
    return murmur3(s.encode())

CLEAR, OPEN = mm3('Clear'), mm3('Open')
COMPLETE, UNOPENED = mm3('Complete'), mm3('Unopened')

# (key in map_data.json, page title, item label, done rule, objmap object to match: (actor name parts, max distance))
CATS = [
    ('shrines', 'Shrines', None, 'clear', (['LocationMarker'], 5)),
    ('lightroots', 'Lightroots', None, 'open', (['MinusFieldCheckPoint'], 40)),
    ('hidden_koroks', 'Korok seeds', 'Korok', 'any', None),
    ('carry_koroks', 'Korok friends', 'Korok friend', 'clear', None),
    ('caves', 'Caves', None, 'any', (['LocationArea'], 5)),
    ('bubbuls', 'Bubbul frogs', None, 'any', None),
    ('wells', 'Wells', None, 'any', (['LocationArea'], 5)),
    ('chasms', 'Chasms', None, 'any', (['LocationArea'], 5)),
    ('locations', 'Places discovered', None, 'any', (['LocationMarker'], 5)),
    ('addison_signposts', 'Hudson signs (Addison)', 'Sign', 'guid', (['Npc_CraftSignboard'], 5)),
    ('old_maps', 'Old maps', 'Old map', 'any', (['TBox_'], 5)),
    ('schema_stones', 'Schema stones', None, 'any', None),
    ('yiga_schematics', 'Yiga schematics', None, 'any', None),
    ('hinoxes', 'Hinoxes', 'Hinox', 'any', (['Enemy_Giant'], 5)),
    ('taluses', 'Stone Taluses', 'Stone Talus', 'any', (['Enemy_Golem'], 5)),
    ('moldugas', 'Moldugas', 'Molduga', 'any', (['Enemy_Sandworm', 'Enemy_Molduga'], 20)),
    ('froxes', 'Froxes', 'Frox', 'any', (['Enemy_Mogurudo'], 5)),
    ('flux_constructs', 'Flux Constructs', 'Flux Construct', 'any', (['Enemy_Zonau_BlockMaster'], 5)),
    ('gleeoks', 'Gleeoks', 'Gleeok', 'any', (['Enemy_Drake'], 5)),
]
QUEST_KIND = {'Main': 'Main quests', 'Sub': 'Shrine quests', 'ImportantMini': 'Side adventures', None: 'Side quests'}
ORDER = ['Main quests', 'Side adventures', 'Shrine quests', 'Side quests', 'Shrines', 'Lightroots', 'Korok seeds',
         'Korok friends', "Dragon's Tears", 'Caves', 'Bubbul frogs', 'Wells', 'Chasms', 'Places discovered',
         'Hudson signs (Addison)', "Sage's Wills", 'Old maps', 'Schema stones', 'Yiga schematics', 'Hinoxes',
         'Stone Taluses', 'Moldugas', 'Froxes', 'Flux Constructs', 'Gleeoks', 'Compendium']

def map_data():
    p = HERE / 'totk-map-data.json'
    if not p.exists():
        with urllib.request.urlopen(DATA_URL, timeout=60) as r:
            p.write_bytes(r.read())
    return json.loads(p.read_text(encoding='utf-8'))

def active_mods(folder):
    """romfs folders of the enabled mods (totk.ini [mods]), highest priority first, and a fingerprint of their
    map files so the cached catalog is rebuilt when mods change."""
    folder = Path(folder)
    cfg = {}
    ini = folder / 'totk.ini'
    if ini.exists():
        for line in ini.read_text(encoding='utf-8', errors='replace').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                cfg[k.strip()] = v.strip()
    mods_dir = Path(cfg.get('mods_dir') or folder / 'mods')
    if not mods_dir.is_absolute():
        mods_dir = folder / mods_dir
    disabled = {m for m in cfg.get('mods_disabled', '').split('|') if m}
    order = [m for m in cfg.get('mods_order', '').split('|') if m]
    present = sorted(d.name for d in mods_dir.iterdir() if d.is_dir()) if mods_dir.is_dir() else []
    names = [m for m in order if m in present] + [m for m in present if m not in order]
    roots = [mods_dir / m / 'romfs' for m in names if m not in disabled and (mods_dir / m / 'romfs' / 'Banc').is_dir()]
    sig = [(r.parent.name, sum(1 for _ in r.glob('Banc/**/*.zs')),
            max((f.stat().st_mtime for f in r.glob('Banc/**/*.zs')), default=0)) for r in roots]
    return roots, sig

def game_data(romfs, mod_roots=()):
    """Everything read from the game files (map files as the game loads them, mods included): map objects,
    quests, names, and the flag list."""
    import byml
    from totk_inv import romfs_reader
    from botw_inv import sarc, msbt
    read, unz, files = romfs_reader(romfs)
    banc = {p: None for p in files
            if p.startswith(('Banc/MainField/', 'Banc/MinusField/')) and '/Merged/' not in p and p.endswith('.bcett.byml.zs')}
    for root in reversed(list(mod_roots)):  # lowest priority first, so the top mod wins
        for f in root.glob('Banc/**/*.bcett.byml.zs'):
            rel = f.relative_to(root).as_posix()
            if rel.startswith(('Banc/MainField/', 'Banc/MinusField/')) and '/Merged/' not in rel:
                banc[rel] = f
    objs = []  # (actor, hash, x, y, z, location key, dropped actor, layer)
    for p, mod_file in banc.items():
        layer = 'Depths' if p.startswith('Banc/MinusField/') else 'Sky' if p.startswith('Banc/MainField/Sky/') else 'Surface'
        raw = mod_file.read_bytes() if mod_file else read(p)
        for a in byml.parse(unz(raw)).get('Actors', []):
            t = a.get('Translate') or [0, 0, 0]
            dyn = a.get('Dynamic') if isinstance(a.get('Dynamic'), dict) else {}
            objs.append((a.get('Gyaml') or '', a.get('Hash'), t[0], t[1], t[2], dyn.get('Location'),
                         dyn.get('Drop__DropActor'), layer))
    mals = sarc(unz(read(next(p for p in files if p.startswith('Mals/USen.Product')))))
    actor_names = {}
    for p, data in mals.items():
        if p.startswith('ActorMsg/'):
            for label, text in msbt(data).items():
                if label.endswith('_Name'):
                    actor_names[label[:-5]] = text
    place_names = msbt(mals['LocationMsg/Location.msbt'])
    quest_names = {p[len('ChallengeMsg/Info_'):-5]: msbt(d).get('Name') for p, d in mals.items()
                   if p.startswith('ChallengeMsg/Info_')}
    challenges = byml.parse(unz(read(next(p for p in files if p.startswith('RSDB/Challenge.Product')))))
    gdl = byml.parse(unz(read(next(p for p in files if p.startswith('GameData/GameDataList')))))['Data']
    flag_hashes = {e['Hash'] for lst in gdl.values() for e in lst if isinstance(e, dict) and 'Hash' in e}
    return objs, actor_names, place_names, quest_names, challenges, flag_hashes

def build_catalog(folder, mod_roots=(), mod_sig=()):
    d = map_data()
    objs, actor_names, place_names, quest_names, challenges, flag_hashes = game_data(Path(folder) / 'romfs', mod_roots)
    grid = collections.defaultdict(list)
    for o in objs:
        grid[(int(o[2] // 50), int(o[4] // 50))].append(o)
    marker_by_loc = {o[5]: o for o in objs if o[0] == 'LocationMarker' and o[5]}

    def match(pos, want, tol):
        best, gx, gz, r = None, int(pos['x'] // 50), int(pos['z'] // 50), int(tol // 50) + 1
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                for o in grid.get((gx + dx, gz + dz), []):
                    if any(w in o[0] for w in want):
                        dist = math.dist((o[2], o[3], o[4]), (pos['x'], pos['y'], pos['z']))
                        if dist <= tol and (best is None or dist < best[0]):
                            best = (dist, o)
        return best[1] if best else None

    places = [(e['position']['x'], e['position']['z'], e['display_name']) for e in d.get('locations', []) if e.get('display_name')]

    def layer_of(x, y, z):
        """Surface, Sky or Depths: the map file of the nearest placed object (sky islands start well below any
        fixed height), else a guess from the height."""
        best, gx, gz = None, int(x // 50), int(z // 50)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for o in grid.get((gx + dx, gz + dz), []):
                    dd = math.dist((o[2], o[3], o[4]), (x, y, z))
                    if dd <= 60 and (best is None or dd < best[0]):
                        best = (dd, o[7])
        return best[1] if best else links.totk_layer(y)

    def near(x, z):
        return min(places, key=lambda p: (p[0] - x) ** 2 + (p[1] - z) ** 2)[2] if places else ''

    cats = {}
    cave_obj = {}
    for key, title, label, rule, want in CATS:
        items, seen = [], set()
        for e in d.get(key, []):
            ident = e.get('completion_hash') or e.get('guid_hash')
            if ident is None or (key == 'caves' and ident in seen):
                continue  # a cave with several entrances is one cave
            seen.add(ident)
            pos = e.get('position', {})
            x, y, z = pos.get('x'), pos.get('y', 0), pos.get('z')
            name = e.get('display_name') or (f"{label} ({e['type']})" if e.get('type') else label)
            depth = ' (Depths)' if y < -100 and key != 'lightroots' else ''
            where = '' if key == 'locations' else near(x, z) + depth if x is not None else ''
            item = {'name': name, 'flag': f'{rule}:{ident}', 'where': where}
            obj_hash = e.get('internalHash')  # koroks carry their object ID already
            if obj_hash is None and want and x is not None:
                o = match(pos, *want)
                obj_hash = o[1] if o else None
            if key == 'caves' and obj_hash is not None:
                cave_obj[name] = (x, y, z, obj_hash)
            if key == 'bubbuls' and name in cave_obj:  # a Bubbul frog lives in a cave: open that cave
                x, y, z, obj_hash = cave_obj[name]
            if x is not None:
                item['map'] = links.totk_spot(x, y, z, obj_hash, layer_of(x, y, z))
            if key in ('shrines', 'lightroots', 'caves', 'wells', 'chasms'):
                item['guide'] = links.wiki(name)
            items.append(item)
        cats[title] = items

    # Sage's Wills: the chests (or loose Wills) in the map files the game loads, so a mod that moves them is followed.
    # Opening one puts its object ID in the save's pickup list.
    wills = [o for o in objs if o[0] == 'Obj_SageWill' or o[6] == 'Obj_SageWill']
    for o in sorted(wills, key=lambda o: (o[4], o[2])):
        cats.setdefault("Sage's Wills", []).append(
            {'name': "Sage's Will", 'flag': f'guid:{o[1]}', 'where': near(o[2], o[4]) + (' (Sky)' if o[7] == 'Sky' else ''),
             'map': links.totk_spot(o[2], o[3], o[4], o[1], o[7])})

    # quests (the game's own list; progress is the Step_<quest> flag, done when it reads Complete)
    for c in challenges:
        if c.get('IsListAdventureLog') is False:
            continue
        n = c['__RowId'].split('/')[-1].split('.')[0]
        if mm3(f'Step_{n}') not in flag_hashes:
            continue
        title = quest_names.get(n) or n
        loc = (c.get('RequestLocation') or '').split('/')[-1].split('.')[0]
        item = {'name': title, 'flag': f'complete:{mm3("Step_" + n)}', 'where': place_names.get(loc, ''),
                'guide': links.wiki(title)}
        if loc in marker_by_loc:
            o = marker_by_loc[loc]
            item['map'] = links.totk_spot(o[2], o[3], o[4], o[1], o[7])
        cats.setdefault(QUEST_KIND.get(c.get('Category'), 'Side quests'), []).append(item)

    # Dragon's Tears (the memories)
    for i in range(1, 40):
        h = mm3(f'Complete_DragonTears{i:02d}')
        if h in flag_hashes:
            cats.setdefault("Dragon's Tears", []).append(
                {'name': f"Dragon's Tear {i}", 'flag': f'any:{h}', 'where': '', 'guide': links.wiki("Dragon's Tears")})

    # compendium: PictureBookData.<actor>.State is Unopened until you have its picture
    for actor, name in sorted(actor_names.items(), key=lambda kv: kv[1]):
        h = mm3(f'PictureBookData.{actor}.State')
        if h in flag_hashes:
            cats.setdefault('Compendium', []).append(
                {'name': name, 'flag': f'photo:{h}', 'where': '', 'map': links.totk_search(actor), 'guide': links.wiki(name)})
    return {'version': CATALOG_VERSION, 'game': 'totk', 'mods': mod_sig, 'categories': cats}

def catalog(folder, cache=HERE / 'catalog-totk.json'):
    cache = Path(cache)
    roots, sig = active_mods(folder)
    sig = json.loads(json.dumps(sig))
    if cache.exists():
        c = json.loads(cache.read_text(encoding='utf-8'))
        if c.get('version') == CATALOG_VERSION and c.get('mods') == sig:
            return c
    c = build_catalog(folder, roots, sig)
    cache.write_text(json.dumps(c), encoding='utf-8')
    return c

def read_save(sav):
    d = Path(sav).read_bytes()
    status, guids, guid_off = {}, set(), None
    for off in range(0x28, len(d) - 8, 8):
        h, v = struct.unpack_from('<II', d, off)
        if h == SAVE_TYPE_HASH:
            guid_off = v
            break
        status.setdefault(h, v)
    if guid_off:
        for off in range(guid_off, len(d) - 8, 8):
            g = struct.unpack_from('<Q', d, off)[0]
            if g == 0:
                break
            guids.add(g)
    return status, guids

PLAYTIME = 0xe573f564  # seconds played; only goes up within one playthrough

def sticky_guids(sav, guids, status, watched, store=HERE / 'seen-totk.json'):
    """The save's pickup list (opened Sage's Will chests, Hudson signs) gets trimmed by the game, so a chest you
    opened can drop out of it. Remember every watched ID ever seen done in this playthrough: from this save, the
    other saves and the game's save backups (same playthrough = play time not above this save's), and earlier runs.
    A new game (play time lower than recorded) starts the memory fresh."""
    playtime = status.get(PLAYTIME, 0)
    store = Path(store)
    mem = json.loads(store.read_text()) if store.exists() else {}
    seen = set(mem.get('guids', [])) if playtime >= mem.get('playtime', 0) else set()
    seen |= guids & watched
    profile = Path(sav).parents[3] if len(Path(sav).parents) > 3 else None
    if profile and profile.is_dir():
        for other in profile.rglob('progress.sav'):
            try:
                st, g = read_save(other)
            except Exception:
                continue
            if 0 < st.get(PLAYTIME, 0) <= playtime:
                seen |= g & watched
    store.write_text(json.dumps({'playtime': playtime, 'guids': sorted(seen)}))
    return guids | seen

def check(cat, sav):
    status, guids = read_save(sav)
    watched = {int(e['flag'].split(':', 1)[1]) for items in cat['categories'].values() for e in items
               if e['flag'].startswith('guid:')}
    guids = sticky_guids(sav, guids, status, watched)
    done = {}
    for items in cat['categories'].values():
        for e in items:
            rule, ident = e['flag'].split(':', 1)
            if rule == 'guid':
                done[e['flag']] = int(ident) in guids
                continue
            v = status.get(int(ident), 0)
            done[e['flag']] = {'clear': v == CLEAR, 'open': v == OPEN, 'complete': v == COMPLETE,
                               'photo': v not in (0, UNOPENED)}.get(rule, v != 0)
    return done

def newest_save(folder):
    found = list((Path(folder) / 'profile' / 'save').rglob('progress.sav'))
    if not found:
        raise SystemExit('No progress.sav found. Save in the game first.')
    return max(found, key=lambda p: p.stat().st_mtime)

if __name__ == '__main__':
    import report
    folder = Path(sys.argv[1])
    cat = catalog(folder)
    sav = newest_save(folder)
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else HERE / 'totk-progress.html'
    report.write(out, 'Tears of the Kingdom', cat, check(cat, sav), sav, ORDER)
    print(out)
