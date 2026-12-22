"""Pictures for the progress page, from the game files (cached in icon-cache/<game>/ like the armor page).

Compendium entries get their own item icon where the game has one; each category card gets a fitting item icon
(a Korok Seed for Korok seeds, a Hinox Toenail for Hinoxes...). Anything missing just shows no picture."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from icons_tex import icons  # noqa: E402

# category -> the game's own icon for it: an actor ID (Obj_..., PutRupee...) or an English item name; first hit wins
CATEGORY_ITEMS = {
    'totk': {
        'Main quests': ['Master Sword'], 'Side adventures': ['PutRupee_Gold'], 'Side quests': ['PutRupee_Purple'],
        'Shrine quests': ['Obj_DungeonClearSeal'], 'Shrines': ['Obj_DungeonClearSeal'],
        'Lightroots': ['Obj_CheckPointHonor_00'], 'Korok seeds': ['Obj_KorokNuts'], 'Korok friends': ['Obj_ProofKorok'],
        'Caves': ['Bubbul Gem'], 'Bubbul frogs': ['Bubbul Gem'], 'Wells': ['Obj_CaveWellHonor_00'],
        'Chasms': ['Large Zonaite', 'Zonaite'], 'Places discovered': ['Parasail'], 'Hudson signs (Addison)': ['Wood'],
        'Old maps': ['Obj_TreasureMap_00'], 'Schema stones': ['Obj_AutoBuilderDraft_00'],
        'Yiga schematics': ['Obj_AutoBuilderDraftAssassin_00'],
        'Hinoxes': ['Obj_DefeatHonor_01'], 'Stone Taluses': ['Obj_DefeatHonor_00'], 'Moldugas': ['Obj_DefeatHonor_02'],
        'Froxes': ['Obj_DefeatHonor_03'], 'Flux Constructs': ['Obj_DefeatHonor_04'], 'Gleeoks': ['Obj_DefeatHonor_05'],
        "Sage's Wills": ['Obj_SageWill'], "Dragon's Tears": ["Light Dragon's Scale"], 'Compendium': ['Obj_Camera'],
    },
    'botw': {
        'Main quests': ['Master Sword'], 'Shrine quests': ['Obj_ProofBook'], 'Side quests': ['Rupee', 'Ruby'],
        'Shrines': ['Obj_DRStone_Get'], 'Places discovered': ['PlayerStole2'], 'Korok seeds': ['Obj_KorokNuts'],
        'Memories': ['Obj_Photo_Other'], 'Big enemies': ['Obj_ProofGiantKiller'], 'Compendium': ['Obj_Camera'],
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
                a = n if n in names or n.startswith(('Obj_', 'Player', 'PutRupee')) else rev.get(n.lower())  # actor ID or name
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
