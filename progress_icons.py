"""Pictures for the progress page, from the game files (cached in icon-cache/<game>/ like the armor page).

Compendium entries get their own item icon where the game has one; each category card gets a fitting item icon
(a Korok Seed for Korok seeds, a Hinox Toenail for Hinoxes...). Anything missing just shows no picture."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from icons_tex import icons  # noqa: E402

# category -> item names to try, first one with an icon wins
CATEGORY_ITEMS = {
    'totk': {
        'Shrines': ['Light of Blessing'], 'Lightroots': ['Brightbloom Seed'], 'Korok seeds': ['Korok Seed'],
        'Korok friends': ['Korok Seed'], 'Caves': ['Bubbul Gem'], 'Bubbul frogs': ['Bubbul Gem'],
        'Wells': ['Hylian Rice'], 'Chasms': ['Large Zonaite', 'Zonaite'], 'Schema stones': ['Zonai Charge'],
        'Yiga schematics': ['Large Zonai Charge'], 'Hinoxes': ['Hinox Toenail'], 'Stone Taluses': ['Diamond', 'Luminous Stone'],
        'Moldugas': ['Molduga Fin'], 'Froxes': ['Frox Fang'], 'Flux Constructs': ['Zonaite'],
        'Gleeoks': ['Gleeok Flame Horn', 'Gleeok Horn'], "Dragon's Tears": ["Light Dragon's Scale"],
        'Hudson signs (Addison)': ['Wood'], "Sage's Wills": ['Star Fragment'], 'Old maps': ['Treasure Chest', 'Rupee'],
        'Main quests': ['Master Sword'], 'Side quests': ['Rupee'], 'Side adventures': ['Ruby'], 'Shrine quests': ['Light of Blessing'],
    },
    'botw': {
        'Shrines': ['Spirit Orb'], 'Shrine quests': ['Spirit Orb'], 'Korok seeds': ["Korok Seed"], 'Big enemies': ['Hinox Toenail'],
        'Main quests': ['Master Sword'], 'Side quests': ['Rupee', 'Ruby'], 'Memories': ['Sheikah Slate'],
    },
}


class _Botw:
    """the BotW game view from the armor tool (mods first), plus an actor -> English name table"""
    icon_tag = 'botw'

    def __init__(self, folder):
        from botw_armor import BotW
        self.g = BotW(folder)

    def icon_bytes(self, a):
        return self.g.icon_bytes(a)

    def names(self):
        return self.g.names()[0]


def _game(key, folder):
    if key == 'botw':
        return _Botw(folder)
    from fuse import Game
    g = Game(folder)
    g.names_only = lambda: g.names()[0]
    return g


def _reverse(names):
    """English name -> actor; when several actors share a name, prefer plain item/object actors over variants"""
    rank = lambda a: (not a.startswith(('Item_', 'Obj_', 'Animal_', 'Enemy_', 'Weapon_')), a.count('_'), len(a), a)
    out = {}
    for a in sorted(names, key=rank):
        out.setdefault(str(names[a]).lower(), a)
    return out


def progress_icons(key, folder, cat):
    """{'cat': {category: url}, 'item': {flag: url}} for report.write; empty on any trouble (the page works without)"""
    try:
        g = _game(key, folder)
        names = g.names() if key == 'botw' else g.names_only()
        rev = _reverse(names)
        cats = cat['categories']
        want_cat = {}
        for c, items in CATEGORY_ITEMS.get(key, {}).items():
            for n in items:
                a = rev.get(n.lower())
                if a:
                    want_cat.setdefault(c, []).append(a)
        want_item = {}
        for c, items in cats.items():
            if c != 'Compendium':
                continue
            for x in items:
                f = x['flag']
                a = f.removeprefix('IsRegisteredPictureBook_') if key == 'botw' and f.startswith('IsRegisteredPictureBook_') \
                    else rev.get(x['name'].lower())
                if a:
                    want_item[f] = a
        got = icons(g if key != 'botw' else g, [a for v in want_cat.values() for a in v] + list(want_item.values()))
        return {'cat': {c: next((got[a] for a in v if a in got), None) for c, v in want_cat.items()},
                'item': {f: got[a] for f, a in want_item.items() if a in got}}
    except Exception:  # noqa: BLE001
        return {'cat': {}, 'item': {}}


if __name__ == '__main__':
    import json, sys, time
    key = sys.argv[1] if len(sys.argv) > 1 else 'totk'
    cfg = json.loads((Path(__file__).parent / 'config.json').read_text())
    cat = json.loads((Path(__file__).parent / f'catalog-{key}.json').read_text(encoding='utf-8'))
    t = time.time()
    r = progress_icons(key, cfg[key], cat)
    print(f'{len(r["cat"])} category icons, {len(r["item"])} item icons in {time.time() - t:.1f}s')
    print({c: bool(u) for c, u in r['cat'].items()})
