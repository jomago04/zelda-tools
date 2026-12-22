"""BotW completion tracker: builds the list of collectibles from your own game files, checks your save, writes a page.
usage: python -I botw_track.py <Savage Wind folder> [--out page.html]"""
import json, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import byml  # noqa: E402
import links  # noqa: E402
from botw_inv import yaz0, sarc, msbt, save_flags  # noqa: E402

CATALOG_VERSION = 7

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
    def add(cat, name, flag, x=None, z=None, where=None, map_id=None, map=None, guide=None, alt=None):
        e = {'name': name, 'flag': flag,
             'where': where if where is not None else (near(x, z) if x is not None else '')}
        if map:
            e['map'] = map
        elif x is not None:
            e['map'] = links.botw_spot(x, z, map_id)  # map_id opens that exact object's panel on objmap
        if guide:
            e['guide'] = guide
        if alt:
            e['alt'] = alt  # other flags that also mean done
        cats.setdefault(cat, []).append(e)
    marker_pos = {m['MessageID']: (m['Translate']['X'], m['Translate']['Z']) for m in markers}

    # one pass over the map sections: object IDs for koroks, shrine/place tags and big enemies
    boss_types = {'Enemy_Giant': 'Hinox', 'Enemy_Golem': 'Stone Talus', 'Enemy_Sandworm': 'Molduga', 'Enemy_Lynel': 'Lynel'}
    objs, korok_sec, loc_tag, tag_pos = {}, {}, {}, {}
    for f in sorted((aoc if (aoc / 'Map/MainField').exists() else romfs).glob('Map/MainField/*/*_*.smubin')):
        sec = f.parent.name
        for o in byml.parse(yaz0(f.read_bytes())).get('Objs', []):
            u = o['UnitConfigName']
            if u.startswith('Npc_HiddenKorok'):
                korok_sec[o['HashId']] = sec
            elif u == 'LocationTag':
                tmid = o.get('!Parameters', {}).get('MessageID')
                loc_tag.setdefault(tmid, f"MainField,{sec},{o['HashId']}")
                tag_pos.setdefault(tmid, (o['Translate'][0], o['Translate'][2]))
            elif any(u.startswith(b) for b in boss_types) and 'Little' not in u:
                o['_sec'] = sec
                objs[o['HashId']] = o

    # every place name shown on the map (incl. small areas like Horon Lagoon), from Bootup.pack
    lraw = sarc((romfs / 'Pack' / 'Bootup.pack').read_bytes()).get('Map/MainField/Location.smubin')
    area_pos = {a['MessageID']: (a['Translate']['X'], a['Translate']['Z'])
                for a in (byml.parse(yaz0(lraw) if lraw[:4] == b'Yaz0' else lraw) if lraw else [])
                if a.get('MessageID')}
    # quests
    quests = byml.parse(yaz0(sarc((romfs / 'Pack' / 'TitleBG.pack').read_bytes())['Quest/QuestProduct.sbquestpack']))
    kind = {'Main': 'Main quests', 'Sub': 'Shrine quests', 'Mini': 'Side quests'}
    for q in quests:
        ql = f"QuestMsg/QL_{q['Name']}.msbt"
        title = msbt(msgs[ql]).get(f"QL_{q['Name']}_Name") if ql in msgs else None
        if not title:
            continue  # internal quests (minigames, tutorial) have no name and never show in the Adventure Log
        lid = q.get('Location', '')
        loc = places.get(lid, '')
        # big places are map markers; smaller areas (e.g. Horon Lagoon) are only LocationTags in the map sections
        pos = marker_pos.get(lid) or tag_pos.get(lid) or area_pos.get(lid)
        qmap = links.botw_spot(*pos, loc_tag.get(lid)) if pos else None
        fin = q['Steps'][-1]['NextFlag']
        # a quest finished without talking to its giver is marked done by its dependency flag instead
        alt = [d['DependencyFlag'] for d in q.get('StepDependencyFlags', []) if d.get('NextFlag') == fin]
        if q['Name'] == 'GanonQuest':
            # the game never sets GanonQuest_Finished (beating him reloads the pre-fight save),
            # but it keeps the Dark Beast Ganon kill count
            alt.append('Defeated_Enemy_GanonBeast_Num')
        add(kind.get(q.get('Type'), 'Other quests'), title, fin, where=loc,
            map=qmap, guide=links.wiki(title), alt=alt)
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
    # the 12 photo memories (IsGet_MemoryPhoto_012/013 exist in the game data but are unused)
    for i in range(12):
        add('Memories', f'Memory {i + 1}', f'IsGet_MemoryPhoto_{i:03d}', where='', guide=links.wiki('Recovered Memories'))
    add('Memories', 'Memory 13 (secret, after all 12)', 'PictureMemory_Finish', where='',
        guide=links.wiki('Recovered Memories'))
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
            done[e['flag']] = any((by.get(crc(f)) or [0])[0] for f in [e['flag']] + e.get('alt', []))
    return done

DAY = 360.0  # the game clock runs 0-360 per day; 1 unit = 4 real seconds

def blood_moon(sav):
    """When the next blood moon is due, from the game's own timer. Rules: zeldaret/botw worldTimeMgr.cpp handleNewDay.
    At each midnight a timer over 7 days marks the new day as a blood moon day; the blood moon is the midnight ENDING it.
    The timer counts played time only: sitting at a fire or sleeping moves the clock but not the timer."""
    by = save_flags(sav)
    raw = lambda n: (by.get(crc(n)) or [0])[0]
    f32 = lambda n: struct.unpack('<f', struct.pack('<I', raw(n)))[0]
    timer, now, day = f32('WM_BloodyMoonTimer'), f32('WM_Time'), raw('WM_NumberOfDays')
    r = {'timer': timer, 'now': now, 'day': day, 'left_plateau': bool(raw('FirstTouchdown')), 'last': None}
    # WM_bloodyEndReserveTimer > 0: the blood moon just happened and the flag is about to clear
    if raw('WM_BloodyDay') and not raw('WM_bloodyEndReserveTimer'):
        nights = [1]
    else:
        def midnights(limit):  # first midnight with the timer over limit, plus the blood moon day after it
            k = 1
            while timer + k * DAY - now <= limit:
                k += 1
            return k + 1
        # A timer reset at midnight comes back to almost exactly 7 days, so a hair either way decides the night.
        nights = sorted({midnights(7 * DAY - 0.5), midnights(7 * DAY + 0.5)})
        days = (timer - now) / DAY
        if day and days > -0.01 and abs(days - round(days)) < 0.002:
            r['last'] = day - 1 - round(days)
    r['nights'] = nights                                  # 1 = the coming midnight
    r['days'] = [day + k - 1 for k in nights]             # it happens at the midnight ending this day
    r['seconds'] = [(k * DAY - now) * 4 for k in nights]  # real seconds of play, no sleeping
    return r

def blood_moon_card(sav):
    b = blood_moon(sav)
    mins = int(b['now'] * 4)
    clock = f"{(mins // 60) % 12 or 12}:{mins % 60:02d} {'AM' if mins < 720 else 'PM'}"
    if not b['left_plateau']:
        head, when, pct = 'Not yet', 'Blood moons start after you leave the Great Plateau.', 0
    else:
        def dur(s):
            m = round(s / 60)
            return f'{m // 60}h {m % 60:02d}m' if m >= 60 else f'{m}m'
        head = ' or '.join(dur(s) for s in b['seconds']) + ' of play'
        if b['nights'] == [1]:
            head, when = f'Tonight, in {head}', f"At the midnight ending day {b['days'][0]}."
        else:
            when = ('At the midnight ending day ' + ' or '.join(map(str, b['days'])) + ' ('
                    + ' or '.join(map(str, b['nights'])) + ' midnights from this save).')
        if len(b['nights']) > 1:
            when += ' The timer lands right on the 7-day mark, so it could be either night.'
        total = b['seconds'][0] + b['timer'] * 4
        pct = 100 if b['nights'] == [1] else 100 * b['timer'] * 4 / total
    last = f" Last one: midnight ending day {b['last']}." if b['last'] else ''
    return ('<div class="moon"><div class="disc"></div><div class="mt"><b>Next blood moon</b>'
            f'<strong>{head}</strong><div class="bar"><i style="width:{pct:.1f}%"></i></div>'
            f"<span>{when}{last}</span><span>Your save: day {b['day']}, {clock}. "
            'Sleeping or sitting at a fire moves the clock but does not charge the blood moon.</span></div></div>')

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
                 'https://objmap.zeldamods.org/#/map/z6,{x},{z}', blood_moon_card(sav))
    print(out)
