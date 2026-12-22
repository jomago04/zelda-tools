"""Where to get each armor piece: shops that sell it (shops.py) and chests that hold it (the world index), each with
its spot on the map. Pieces from shrines, quests or bosses aren't in either, so the page links Zelda Wiki for them."""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def sources(game, chains):
    """chains: {piece id: [every actor in its upgrade chain]} -> {piece id: [source, ...]}
    source = {'t': 'shop'|'chest'|'lying', 'who': name, 'place': place, 'price': in words or None, 'x', 'z', 'l'}"""
    import world_index
    import shops
    try:
        w = world_index.get(game)
        sh = shops.get(game)
    except Exception:  # noqa: BLE001
        return {}
    places = [p for p in w['places'] if p[5] in (0, 2, 4, 8) and not str(p[4]).startswith(('MapArea', 'Tower')) and not p[3].endswith(' Shrine')]

    def near(x, z, li):
        best, bd = '', 1e18
        for p in places:
            if (w['layers'].index(p[2]) if p[2] in w['layers'] else 0) != li:
                continue
            d = math.hypot(p[0] - x, p[1] - z) / {0: 2.5, 2: 1.5}.get(p[5], 1)
            if d < bd:
                best, bd = p[3], d
        return best if bd < 1200 else ''
    want = {}
    for pid, ch in chains.items():
        for a in ch:
            want.setdefault(a, set()).add(pid)
    out = {}
    for s in sh:
        if s['npc'].startswith('Npc_DressFairy'):  # Great Fairies upgrade armor, they don't sell it
            continue
        for a, price in s['goods']:
            for pid in want.get(a, ()):
                sp = s['spots'][0] if s['spots'] else None
                out.setdefault(pid, []).append({'t': 'shop', 'who': s['name'] or ('a traveling merchant' if shops.roams(s['npc']) else 'a shop'), 'place': s['place'], 'price': price,
                                                'x': sp[0] if sp else None, 'z': sp[1] if sp else None, 'l': sp[2] if sp else None})
    for o in w['objects']:
        a = w['actors'][o[4]][0]
        hits = set()
        if o[5] and isinstance(o[5], dict) and o[5].get('drop') in want:
            hits |= {(pid, 'chest') for pid in want[o[5]['drop']]}
        if a in want:
            hits |= {(pid, 'lying') for pid in want[a]}
        for pid, t in hits:
            out.setdefault(pid, []).append({'t': t, 'who': '', 'place': near(o[0], o[1], o[3]), 'price': None, 'x': o[0], 'z': o[1], 'l': o[3]})
    # one line per shop or spot
    for pid, lst in out.items():
        seen, keep = set(), []
        for s in lst:
            k = (s['t'], s['who'], s['place'], round(s['x'] or 0, -1), round(s['z'] or 0, -1))
            if k not in seen:
                seen.add(k)
                keep.append(s)
        out[pid] = keep[:6]
    return out
