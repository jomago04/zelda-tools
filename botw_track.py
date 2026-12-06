"""BotW completion tracker: builds the list of collectibles from your own game files, checks your save, writes a page.
usage: python -I botw_track.py <Savage Wind folder> [--out page.html]"""
import json, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import byml  # noqa: E402
import links  # noqa: E402
from botw_inv import yaz0, sarc, msbt, save_flags  # noqa: E402

CATALOG_VERSION = 3

def crc(name):
    return zlib.crc32(name.encode()) & 0xffffffff

def _pack_member(romfs, pack, member):
    p = romfs / 'Pack' / pack
    return sarc(p.read_bytes()).get(member) if p.exists() else None

def build_catalog(folder):
    folder = Path(folder)
    romfs = folder / 'extracted' / 'romfs'
    aoc = folder / 'extracted' / 'aoc1'
    boot = sarc((romfs / 'Pack' / 'Bootup_USen.pack').read_bytes())
    msgs = sarc(boot[next(k for k in boot if k.startswith('Message/'))])
    places = msbt(msgs['StaticMsg/LocationMarker.msbt'])
    actor_names = {}
    for p, data in msgs.items():
        if p.startswith('ActorType/'):
            for label, text in msbt(data).items():
                if label.endswith('_Name'):
                    actor_names[label[:-5]] = text

    def map_file(rel):
        for base in (aoc, romfs):
            if (base / rel).exists():
                return (base / rel).read_bytes()
        return _pack_member(romfs, 'TitleBG.pack', rel)

    static = byml.parse(yaz0(map_file('Map/MainField/Static.smubin')))
    markers = [m for m in static.get('LocationMarker', []) + static.get('LocationPointer', []) if m.get('MessageID')]
    named = [(m['Translate']['X'], m['Translate']['Z'], places.get(m['MessageID'], m['MessageID']))
             for m in markers if not m['MessageID'].startswith('Dungeon') and m['MessageID'] in places]

    def near(x, z):
        return min(named, key=lambda n: (n[0] - x) ** 2 + (n[1] - z) ** 2)[2] if named else ''

    cats = {}
    def add(cat, name, flag, x=None, z=None, where=None, map_id=None, map=None, guide=None):
        e = {'name': name, 'flag': flag,
             'where': where if where is not None else (near(x, z) if x is not None else '')}
        if map:
            e['map'] = map
        elif x is not None:
            e['map'] = links.botw_spot(x, z, map_id)  # map_id opens that exact object's panel on objmap
        if guide:
            e['guide'] = guide
        cats.setdefault(cat, []).append(e)
    marker_pos = {m['MessageID']: (m['Translate']['X'], m['Translate']['Z']) for m in markers}

    # one pass over the map sections: object IDs for koroks, shrine/place tags and big enemies
    boss_types = {'Enemy_Giant': 'Hinox', 'Enemy_Golem': 'Stone Talus', 'Enemy_Sandworm': 'Molduga', 'Enemy_Lynel': 'Lynel'}
    objs, korok_sec, loc_tag = {}, {}, {}
    for f in sorted((aoc if (aoc / 'Map/MainField').exists() else romfs).glob('Map/MainField/*/*_*.smubin')):
        sec = f.parent.name
        for o in byml.parse(yaz0(f.read_bytes())).get('Objs', []):
            u = o['UnitConfigName']
            if u.startswith('Npc_HiddenKorok'):
                korok_sec[o['HashId']] = sec
            elif u == 'LocationTag':
                loc_tag.setdefault(o.get('!Parameters', {}).get('MessageID'), f"MainField,{sec},{o['HashId']}")
            elif any(u.startswith(b) for b in boss_types) and 'Little' not in u:
                o['_sec'] = sec
                objs[o['HashId']] = o

    # quests
    quests = byml.parse(yaz0(sarc((romfs / 'Pack' / 'TitleBG.pack').read_bytes())['Quest/QuestProduct.sbquestpack']))
    kind = {'Main': 'Main quests', 'Sub': 'Shrine quests', 'Mini': 'Side quests'}
    for q in quests:
        ql = f"QuestMsg/QL_{q['Name']}.msbt"
        title = msbt(msgs[ql]).get(f"QL_{q['Name']}_Name", q['Name']) if ql in msgs else q['Name']
        lid = q.get('Location', '')
        loc = places.get(lid, '')
        qmap = links.botw_spot(*marker_pos[lid], loc_tag.get(lid)) if lid in marker_pos else None
        add(kind.get(q.get('Type'), 'Other quests'), title, q['Steps'][-1]['NextFlag'], where=loc,
            map=qmap, guide=links.wiki(title))
    # shrines (completed) and places (visited)
    seen = set()
    for m in markers:
        mid, x, z = m['MessageID'], m['Translate']['X'], m['Translate']['Z']
        if mid in seen or not m.get('SaveFlag'):
            continue
        seen.add(mid)
        name = places.get(mid, mid)
        if mid.startswith('Dungeon'):
            add('Shrines', name, f'Clear_{mid}', x, z, map_id=loc_tag.get(mid), guide=links.wiki(name))
        else:
            add('Places discovered', name, m['SaveFlag'], x, z, where='', map_id=loc_tag.get(mid))
    # koroks
    for k in static.get('KorokLocation', []):
        t = k['Translate']
        hid = int(k['Flag'].rsplit('_', 1)[1])
        add('Korok seeds', 'Korok seed', k['Flag'], t['X'], t['Z'],
            map_id=f'MainField,{korok_sec[hid]},{hid}' if hid in korok_sec else None)
    # memories
    for i in range(18):
        add('Memories', f'Memory {i + 1}', f'IsGet_MemoryPhoto_{i:03d}', where='', guide=links.wiki('Recovered Memories'))
    # big enemies: per-instance defeat flags, positions from the map sections
    for hid, o in objs.items():
        u = o['UnitConfigName']
        label = next(v for k, v in boss_types.items() if u.startswith(k))
        variant = actor_names.get(u, label)
        t = o['Translate']
        add('Big enemies', variant, f'MainField_IsDefeat_{u}_{hid}', t[0], t[2], map_id=f"MainField,{o['_sec']},{hid}")
    # compendium
    gd = sarc(sarc((romfs / 'Pack' / 'Bootup.pack').read_bytes())['GameData/gamedata.ssarc'])
    flags = set()
    for data in gd.values():
        for lst in byml.parse(data).values():
            flags.update(f['DataName'] for f in lst)
    for f in sorted(flags):
        if f.startswith('IsRegisteredPictureBook_'):
            actor = f[len('IsRegisteredPictureBook_'):]
            if actor in actor_names:
                add('Compendium', actor_names[actor], f, where='', map=links.botw_search(actor),
                    guide=links.wiki(actor_names[actor]))
    # keep only entries whose flag the game actually has
    for c in cats:
        cats[c] = [e for e in cats[c] if e['flag'] in flags]
    # one boss entry per defeat flag only (some variants share placements)
    return {'version': CATALOG_VERSION, 'game': 'botw', 'categories': cats}

def catalog(folder, cache):
    cache = Path(cache)
    if cache.exists():
        c = json.loads(cache.read_text(encoding='utf-8'))
        if c.get('version') == CATALOG_VERSION:
            return c
    c = build_catalog(folder)
    cache.write_text(json.dumps(c), encoding='utf-8')
    return c

def check(cat, sav):
    by = save_flags(sav)
    done = {}
    for c, items in cat['categories'].items():
        for e in items:
            v = by.get(crc(e['flag']))
            done[e['flag']] = bool(v and v[0])
    return done

ORDER = ['Main quests', 'Shrines', 'Shrine quests', 'Side quests', 'Korok seeds', 'Memories', 'Places discovered',
         'Big enemies', 'Compendium']

def newest_save(folder):
    found = list((Path(folder) / 'save').rglob('game_data.sav'))
    if not found:
        raise SystemExit('No game_data.sav found. Save in the game first.')
    return max(found, key=lambda p: p.stat().st_mtime)

if __name__ == '__main__':
    import report
    folder = Path(sys.argv[1])
    here = Path(__file__).parent
    cat = catalog(folder, here / 'catalog-botw.json')
    sav = newest_save(folder)
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else here / 'botw-progress.html'
    report.write(out, 'Breath of the Wild', cat, check(cat, sav), sav, ORDER,
                 'https://objmap.zeldamods.org/#/map/z6,{x},{z}')
    print(out)
