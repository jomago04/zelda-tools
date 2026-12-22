"""Shops: who sells what, and where they stand. Read from the game files (mods first) and placed with the world
index (the NPC's spots on the map, named after the nearest place). Cached in world-cache/shops-<game>.json until
the game files or mods change. Used by the armor page ("sold by ...") and the Shops tab.
usage: python -I shops.py botw|totk   (prints a summary)"""
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import world_index  # noqa: E402

GOODS = re.compile(rb'(?:Armor|Item|Weapon|Obj|Animal|BeeHome|PlayerStole2|Get)_[A-Za-z0-9_]+')
VERSION = 3


def _botw(folder, info_names):
    from botw_armor import BotW
    from botw_inv import sarc
    g = BotW(folder)
    info, _ = g.actor_info()
    out = {}
    seen = set()
    for _, romfs, aoc in g.roots:  # mods first, so their shops win
        for root in (romfs, aoc):
            d = root / 'Actor' / 'Pack'
            if not d.is_dir():
                continue
            for f in d.glob('Npc_*.sbactorpack'):
                a = f.stem
                if a in seen:
                    continue
                seen.add(a)
                try:
                    pk = sarc(f.read_bytes())
                except Exception:  # noqa: BLE001
                    continue
                b = next((v for k, v in pk.items() if k.endswith('.bshop')), None)
                if not b:
                    continue
                goods = []
                for m in GOODS.findall(b):
                    x = m.decode()
                    if x in info and x not in goods:
                        goods.append(x)
                if goods:
                    out[a] = [[x, info[x].get('itemBuyingPrice')] for x in goods]
    return out


def _totk(folder):
    from fuse import Game
    from botw_inv import sarc
    import byml
    g = Game(folder)
    out = {}
    for p in g.files:
        if not (p.startswith('Pack/Actor/Npc_') and p.endswith('.pack.zs')):
            continue
        try:
            pk = sarc(g.file(p)[0])
        except Exception:  # noqa: BLE001
            continue
        k = next((k for k in pk if k.startswith('Component/ShopParam/')), None)
        if not k:
            continue
        try:
            goods = byml.parse(pk[k]).get('GoodsList') or []
        except Exception:  # noqa: BLE001
            continue
        items = []
        for it in goods:
            a = str(it.get('Actor', '')).split('/')[-1].split('.')[0]
            if a and a not in [x[0] for x in items]:
                items.append([a, None])
        if items:
            out[p.split('/')[-1].split('.')[0]] = items
    return out


def get(game):
    """[{npc, name, place, spots: [[x, z, layer]], goods: [[actor, price or None]]}]"""
    w = world_index.get(game)
    cfg = json.loads((HERE / 'config.json').read_text())
    stamp = f"{VERSION}|{w.get('stamp')}"
    cache = HERE / 'world-cache' / f'shops-{game}.json'
    try:
        c = json.loads(cache.read_text(encoding='utf-8'))
        if c.get('stamp') == stamp:
            return c['shops']
    except Exception:  # noqa: BLE001
        pass
    raw = _botw(cfg[game], None) if game == 'botw' else _totk(cfg[game])
    actors = {a[0]: i for i, a in enumerate(w['actors'])}
    spots = {}
    for o in w['objects']:
        a = w['actors'][o[4]][0]
        if a in raw:
            spots.setdefault(a, []).append([o[0], o[1], o[3]])
    places = [p for p in w['places'] if p[5] in (0, 2, 4, 8) and not str(p[4]).startswith(('MapArea', 'Tower'))]

    def near(x, z, li):
        """the village or landmark it's in: a big place close by wins over a small one right next to it"""
        best, bd = None, 1e18
        for p in places:
            pl = w['layers'].index(p[2]) if p[2] in w['layers'] else 0
            if pl != li:
                continue
            d = math.hypot(p[0] - x, p[1] - z) / {0: 2.5, 2: 1.5}.get(p[5], 1)  # map markers: villages, labs, stables
            if d < bd:
                best, bd = p[3], d
        return best if bd < 900 else None
    shops = []
    for npc, goods in raw.items():
        sp = spots.get(npc, [])
        place = near(*sp[0]) if sp else None
        name = next((a[1] for a in w['actors'] if a[0] == npc and a[1] and not a[1].startswith('Npc_')), '') if npc in actors else ''
        shops.append({'npc': npc, 'name': name, 'place': place or '', 'spots': sp[:12], 'goods': goods})
    shops.sort(key=lambda s: (not s['spots'], s['place'], s['name'], s['npc']))
    cache.write_text(json.dumps({'stamp': stamp, 'shops': shops}), encoding='utf-8')
    return shops


if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'botw').lower()
    s = get(game)
    print(f'{len(s)} shops, {sum(1 for x in s if x["spots"])} placed on the map')
    for x in s[:15]:
        print(' ', x['npc'], '|', x['name'], '|', x['place'], '|', len(x['goods']), 'goods:', ', '.join(g[0] for g in x['goods'][:6]))
