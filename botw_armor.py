"""BotW armor upgrade tracker (Savage Wind): every armor piece you own, what its next Great Fairy upgrade costs, what
you are short, and the total shopping list. Same page as the TotK one (armor.py). Reads your newest save.
usage: python -I botw_armor.py [--no-open]   (game folder from config.json, written by setup.py)

Mods are read the way Savage Wind loads them: the overlay layers it lists in savagewind.log (SWMM+ deploys there, and
Savage Wind's own mods folder), highest priority first, then the base game (extracted/romfs + the DLC in extracted/aoc1).
No mods works the same, just from the base game. Only reads; never changes the save or the game."""
import configparser, json, re, sys, webbrowser
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import aamp  # noqa: E402
import byml  # noqa: E402
from armor import build_page, set_name  # noqa: E402
from botw_inv import h, msbt, porch, sarc, save_flags, yaz0  # noqa: E402
from icons_tex import icons  # noqa: E402

PARTS = {'Head': 'Head', 'Upper': 'Body', 'Lower': 'Legs'}
EFFECTS = {
    'ResistHot': 'Heat resistance', 'ResistCold': 'Cold resistance', 'ResistElectric': 'Shock resistance',
    'ResistBurn': 'Flame guard', 'ResistLightning': 'Unshockable', 'ResistFreeze': 'Unfreezable',
    'SwimSpeedUp': 'Swim speed up', 'ClimbSpeedUp': 'Climb speed up', 'Quietness': 'Stealth up',
    'AttackUp': 'Attack up', 'DefenseUp': 'Defense up', 'SandMoveSpeedUp': 'Sand speed up',
    'SnowMovingSpeedUp': 'Snow speed up', 'Fireproof': 'Fireproof', 'MovingSpeed': 'Speed up',
    'NightSpeedUp': 'Night speed up', 'AllSpeed': 'Speed up', 'SwimStaminaSave': 'Swim stamina up',
    'ResistAncient': 'Guardian resist', 'ClimbWaterfall': 'Waterfall climbing', 'Bloodmoon': 'Blood moon',
}
SET_NAMES = {'Old': 'Old clothes', 'Hylia': 'Hylian set', 'Wild': 'Wild set', 'Gerudo': 'Gerudo set', 'Ancient': 'Ancient set',
             'Zora': 'Zora set', 'Rito': 'Snowquill set', 'Goron': 'Flamebreaker set', 'Sheikah': 'Stealth set',
             'Climb': "Climber's set", 'Radiant': 'Radiant set', 'Royal': 'Royal Guard set', 'Barbarian': 'Barbarian set',
             'Rubber': 'Rubber set', 'Desert': 'Desert Voe set', 'Snow': 'Snow set', 'Soldier': "Soldier's set",
             'DivineHelms': 'Divine Beast helms', 'None': 'Other', '': 'Other'}
NAMES = ['Header', 'TableNum', 'Table01', 'Table02', 'ColumnNum', 'Normal0', 'Normal1'] + \
        [f'{k}{i:02d}' for k in ('ItemName', 'ItemNum', 'ItemSort', 'ItemPrice', 'ItemAmount') for i in range(1, 60)]
FAIRY_SHOPS = ['Npc_DressFairy_00', 'Npc_DressFairy_01', 'Npc_DressFairy_02', 'Npc_DressFairy_03']


class BotW:
    """Reads files the way Savage Wind does: overlay layers (mods) first, then the base game and DLC"""
    icon_tag = 'botw'

    def __init__(self, folder):
        self.folder = Path(folder)
        base = self.folder / 'extracted'
        self.mods = self._layers()
        self.roots = [(n, p, p / 'aoc' / '0010') for n, p in self.mods] + [('base game', base / 'romfs', base / 'aoc1')]
        self._packs = {}

    def _layers(self):
        """[(name, folder)] highest priority first, from the game's own log of what it loaded last time"""
        out = []
        log = self.folder / 'savagewind.log'
        if log.exists():
            lines = log.read_text(encoding='utf-8', errors='replace').splitlines()
            start = max((i for i, l in enumerate(lines) if 'active overlay layers' in l), default=None)
            if start is not None:
                for l in lines[start + 1:]:
                    m = re.match(r'\[mods\]\s+#\d+\s+(\S+)\s+\((.+)\)\s*$', l)
                    if not m:
                        if not l.startswith('[mods]'):
                            break
                        continue
                    p = Path(m.group(2))
                    # SWMM+ writes the mods in its overlay as "1. <name> (<format>)" lines after the layer
                    names = [re.sub(r'\s*\([^)]*\)\s*$', '', re.sub(r'^\[mods\]\s+\d+\.\s*', '', x)).strip()
                             for x in lines[start + 1:] if re.match(r'\[mods\]\s+\d+\.', x)]
                    names = [re.sub(r'(\S+)(?: \1)+', r'\1', n) for n in names]  # "X 2026-07-20 2026-07-20" -> once
                    label = ', '.join(names) if names else m.group(1)
                    if p.is_dir():
                        out.append((label or p.name, p / 'romfs' if (p / 'romfs').is_dir() else p))
        if not out:  # no log yet: SWMM+'s overlay if Savage Wind is set to load it, else the mods folder
            ini = configparser.ConfigParser(interpolation=None, strict=False)
            p = self.folder / 'savagewind.ini'
            if p.exists():
                ini.read_string('[x]\n' + p.read_text(encoding='utf-8', errors='replace'))
            if ini.get('x', 'swmm_mods', fallback='0').strip() == '1':
                import os
                ov = Path(os.environ.get('LOCALAPPDATA', '')) / 'SWMM' / 'overlay'
                if ov.is_dir():
                    out.append(('SWMM+ mods', ov))
            md = self.folder / 'mods'
            if md.is_dir():
                for d in sorted(md.iterdir()):
                    if d.is_dir():
                        out.append((d.name, d / 'romfs' if (d / 'romfs').is_dir() else d))
        return out

    def file(self, path, dlc=False):
        for name, romfs, aoc in self.roots:
            for root in ((aoc, romfs) if dlc else (romfs, aoc)):
                p = root / path
                if p.exists():
                    return p.read_bytes(), name
        raise FileNotFoundError(path)

    def pack(self, path):
        """members of a .pack (SARC) from the first layer that has it"""
        if path not in self._packs:
            try:
                d, _ = self.file(path)
                self._packs[path] = sarc(d)
            except FileNotFoundError:
                self._packs[path] = {}
        return self._packs[path]

    def actor_pack(self, a):
        try:
            return sarc(self.file(f'Actor/Pack/{a}.sbactorpack')[0])
        except FileNotFoundError:
            pass
        for p in ('Pack/AocMainField.pack', 'Pack/TitleBG.pack', 'Pack/Bootup.pack'):
            m = self.pack(p).get(f'Actor/Pack/{a}.sbactorpack')
            if m:
                return sarc(m)
        return {}

    def actor_info(self):
        d, src = self.file('Actor/ActorInfo.product.sbyml')
        return {a['name']: a for a in byml.parse(yaz0(d))['Actors']}, src

    def names(self):
        out, src = {}, 'base game'
        for name, romfs, aoc in reversed(self.roots):  # base first, mods last so their names win
            for root in (romfs, aoc):
                p = root / 'Pack' / 'Bootup_USen.pack'
                if not p.exists():
                    continue
                boot = sarc(p.read_bytes())
                key = next((k for k in boot if k.startswith('Message/Msg_USen')), None)
                if not key:
                    continue
                src = name
                for path, data in sarc(boot[key]).items():
                    if path.startswith('ActorType/') and path.endswith('.msbt'):
                        for label, text in msbt(data).items():
                            if label.endswith('_Name'):
                                out[label[:-5]] = text
        return out, src

    def icon_bytes(self, a):
        # some items borrow another actor's icon (the jewelry uses Obj_Head_0NN): ActorInfo itemUseIconActorName
        if not hasattr(self, '_icon_alias'):
            self._icon_alias = {k: v.get('itemUseIconActorName') for k, v in self.actor_info()[0].items()
                                if v.get('itemUseIconActorName')}
        for name in (a, self._icon_alias.get(a)):
            if not name:
                continue
            try:
                return yaz0(self.file(f'UI/StockItem/{name}.sbitemico')[0])
            except FileNotFoundError:
                pass
        return None


def recipe(game, a):
    """materials to make actor a (the next star), leaving out the armor piece itself"""
    pk = game.actor_pack(a)
    r = next((v for k, v in pk.items() if k.endswith('.brecipe')), None)
    if not r:
        return None
    t = aamp.parse(r, NAMES)['objects']
    tab = t.get('Normal0') or next((v for k, v in t.items() if k != 'Header'), {})
    items = []
    for i in range(1, 60):
        n, c = tab.get(f'ItemName{i:02d}'), tab.get(f'ItemNum{i:02d}')
        if n and c and not n.startswith('Armor_'):
            items.append((n, c))
    return items


def build(game, sav):
    info, info_src = game.actor_info()
    names, names_src = game.names()
    name = lambda a: names.get(a) or f'{a} (no in-game name)'
    armor = {a: r for a, r in info.items() if str(r.get('profile', '')).startswith('Armor') and 'armorStarNum' in r}
    nxt = {a: r['armorNextRankName'] for a, r in armor.items() if r.get('armorNextRankName') in armor}
    prev = {}
    for a, b in sorted(nxt.items(), key=lambda x: x[0].endswith('_B')):  # hood-down _B copies: the normal one wins
        prev.setdefault(b, a)
    fairy = {}
    for i, shop in enumerate(FAIRY_SHOPS, 1):
        pk = game.actor_pack(shop)
        b = next((v for k, v in pk.items() if k.endswith('.bshop')), None)
        if b:
            for target in re.findall(rb'Armor_[A-Za-z0-9_]+', b):
                fairy.setdefault(target.decode(), i)

    def chain(a):
        while a in prev:
            a = prev[a]
        out = [a]
        while out[-1] in nxt and nxt[out[-1]] not in out:
            out.append(nxt[out[-1]])
        return out

    cost_cache = {}

    def cost(target):
        if target not in cost_cache:
            items = recipe(game, target)
            if items is not None:  # a recipe can name the world version of an item (Item_Plant_J); the bag holds
                # the picked-up one (Item_PlantGet_J), which the game links through systemSameGroupActorName
                items = [(info.get(a, {}).get('systemSameGroupActorName') or a, n) for a, n in items]
            cost_cache[target] = None if items is None else {'items': items, 'price': 0, 'fairy': fairy.get(target)}
        return cost_cache[target]

    by = save_flags(sav)
    bag = porch(by)
    have = defaultdict(int)
    for a, c in bag:
        if not a.startswith(('Armor_', 'Weapon_')):
            have[a] += c
    owned_ids = list(dict.fromkeys(a for a, _ in bag if a in armor))

    def piece(a, owned):
        ch = chain(a)
        pos = ch.index(a)
        steps = [cost(x) for x in ch[pos + 1:]]
        for star, st in enumerate(steps, pos + 1):  # not on a fairy's list (amiibo sets): star N needs N fairies
            if st and not st.get('fairy'):
                st['fairy'] = star
        r = armor[a]
        part = next((v for k, v in PARTS.items() if f'_{k}' in a), '')

        def series_of(a, r):
            # the four Divine Beast helms (Relics of the Past) are filed as Ancient in the game data;
            # they're their own thing, so they get their own set instead of crowding the Ancient one
            if 'Divine Helm' in name(a) or 'Divine Helm' in name(ch[0]):
                return 'DivineHelms'
            return r.get('seriesArmorSeriesType') or ''
        return {'id': a, 'name': name(a), 'part': part, 'owned': owned, 'stars': pos, 'max': len(ch) - 1,
                'def': r.get('armorDefenceAddLevel', 0), 'def_max': armor[ch[-1]].get('armorDefenceAddLevel', 0),
                'effect': EFFECTS.get(r.get('armorEffectEffectType'), '') if r.get('armorEffectEffectType') != 'None' else '',
                'next': steps[0] if steps else None, 'rest': [s for s in steps if s],
                'series': series_of(a, r), 'base': ch[0]}

    owned = [piece(a, True) for a in owned_ids]
    bases = {pc['base'] for pc in owned}
    missing = [piece(a, False) for a in armor if a not in prev and a in nxt and a not in bases]
    seen = {(pc['name'], pc['part']) for pc in owned if pc['max']}
    uniq = []
    for pc in sorted(missing, key=lambda pc: -pc['max']):
        if (pc['name'], pc['part']) not in seen and not pc['name'].endswith('(no in-game name)'):
            seen.add((pc['name'], pc['part']))
            uniq.append(pc)
    missing = uniq

    sets = defaultdict(list)
    for pc in owned + missing:
        key = pc['series'] if pc['series'] not in ('', 'None') else 'one:' + pc['base']
        sets[key].append(pc)
    out_sets = []
    order = {'Head': 0, 'Body': 1, 'Legs': 2}
    for k, pcs in sets.items():
        pcs.sort(key=lambda pc: (not pc['owned'], order.get(pc['part'], 3), pc['name']))
        pretty = SET_NAMES.get(k) if not k.startswith('one:') else pcs[0]['name']
        out_sets.append({'key': k, 'name': pretty or set_name(k, sorted({pc['name'] for pc in pcs})), 'pieces': pcs})
    out_sets.sort(key=lambda st: (not any(pc['owned'] for pc in st['pieces']), st['name'].lower()))

    def total(pieces, steps):
        need = defaultdict(int)
        for pc in pieces:
            for st in steps(pc):
                for a, n in st['items']:
                    need[a] += n
        return need, 0

    totals = {'next': total(owned, lambda pc: [pc['next']] if pc['next'] else []),
              'owned': total(owned, lambda pc: pc['rest']),
              'all': total(owned + missing, lambda pc: pc['rest'])}
    mats = {a for need, _ in totals.values() for a in need}
    try:
        pics = icons(game, [pc['id'] for pc in owned + missing] + [pc['base'] for pc in owned + missing] + list(mats))
    except Exception:  # noqa: BLE001
        pics = {}
    for pc in owned + missing:
        pc['icon'] = pics.get(pc['id']) or pics.get(pc['base'])
    rupee = by.get(h('CurrentRupee'))
    return {'sets': out_sets, 'owned': owned, 'have': dict(have), 'totals': totals,
            'rupees': rupee[0] if rupee else None, 'pics': pics,
            'mat_names': {a: name(a) for a in mats | set(have)},
            'sources': {'armor and recipes': info_src, 'names': names_src},
            'mods': [n for n, _ in game.mods], 'title': 'BotW armor upgrades',
            'note': 'Each star needs that many Great Fairies freed (any of the four).'}


def newest(folder):
    found = list((Path(folder) / 'save').rglob('game_data.sav'))
    if not found:
        raise SystemExit('No game_data.sav found. Save in the game first.')
    return max(found, key=lambda p: p.stat().st_mtime)


if __name__ == '__main__':
    cfg = json.loads((HERE / 'config.json').read_text())
    if 'botw' not in cfg:
        raise SystemExit('BotW is not set up. Run setup.py.')
    folder = Path(cfg['botw'])
    sav = newest(folder)
    p = build(BotW(folder), sav)
    out = HERE / 'botw-armor.html'
    out.write_text(build_page(p, sav), encoding='utf-8')
    ready = sum(1 for pc in p['owned'] if pc['next'] and all(p['have'].get(a, 0) >= n for a, n in pc['next']['items']))
    print(f'Read {sav}\nMods: {", ".join(p["mods"]) or "none"}\n{len(p["owned"])} pieces owned, {ready} ready to upgrade, '
          f'{len(p["sets"])} sets\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
