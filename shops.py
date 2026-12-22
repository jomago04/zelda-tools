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

VERSION = 5


def _botw(folder):
    import aamp
    from botw_armor import BotW
    from botw_inv import sarc
    g = BotW(folder)
    info, _ = g.actor_info()
    out = {}
    seen = set()
    keys = ['Header', 'TableNum', 'ColumnNum', 'Normal', 'Ancient'] + [f'{k}{i:03d}' for k in ('ItemName', 'ItemAdjustPrice') for i in range(1, 256)]

    def price(x, table, adjust, npc):
        """what the shop asks: Kilton takes mon; Robbie's crafting list has its own price and wants parts too"""
        r = info[x]
        if table == 'Ancient' and (r.get('itemCreatingPrice') or 0) > 0:
            return f"{r['itemCreatingPrice']} rupees + parts"
        p = (r.get('itemBuyingPrice') or 0) + (adjust or 0)
        return f"{p} {'mon' if 'Mamono' in npc else 'rupees'}" if p > 0 else None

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
                goods = {}
                for table, rows in aamp.parse(b, keys)['objects'].items():
                    for i in range(1, 256):
                        x = isinstance(rows, dict) and rows.get(f'ItemName{i:03d}')
                        if x and x in info and x not in goods:
                            goods[x] = price(x, table, rows.get(f'ItemAdjustPrice{i:03d}'), a)
                if goods:
                    out[a] = [[x, p] for x, p in goods.items()]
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
    """[{npc, name, place, spots: [[x, z, layer]], goods: [[actor, price in words or None]]}]"""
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
    raw = _botw(cfg[game]) if game == 'botw' else _totk(cfg[game])
    actors = {a[0]: i for i, a in enumerate(w['actors'])}
    spots = {}
    for o in w['objects']:
        a = w['actors'][o[4]][0]
        if a in raw:
            spots.setdefault(a, []).append([o[0], o[1], o[3]])
    places = [p for p in w['places'] if p[5] in (0, 2, 4, 8) and not str(p[4]).startswith(('MapArea', 'Tower')) and not p[3].endswith(' Shrine')]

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


def roams(npc):
    """merchants who walk or ride the roads instead of standing in one place"""
    return 'Road' in npc or npc.startswith('Npc_HorseBuyer')


def place_of(w, x, z, li):
    """the village or landmark a spot is in"""
    best, bd = '', 1e18
    for p in w['places']:
        if p[5] not in (0, 2, 4, 8) or str(p[4]).startswith(('MapArea', 'Tower')) or p[3].endswith(' Shrine'):
            continue
        if (w['layers'].index(p[2]) if p[2] in w['layers'] else 0) != li:
            continue
        d = math.hypot(p[0] - x, p[1] - z) / {0: 2.5, 2: 1.5}.get(p[5], 1)
        if d < bd:
            best, bd = p[3], d
    return best if bd < 900 else ''


def people(game, w):
    """BotW: the townsfolk the game remembers talking to (its Npc_..._Talk flags), with where they stand"""
    if game != 'botw':
        return []
    import byml
    import botw_track as B
    from botw_armor import BotW
    from botw_inv import sarc
    cfg = json.loads((HERE / 'config.json').read_text())
    g = BotW(cfg['botw'])
    gd = sarc(g.pack('Pack/Bootup.pack')['GameData/gamedata.ssarc'])
    flags = {}
    for data in gd.values():
        for lst in byml.parse(data).values():
            for f in lst:
                m = re.match(r'^(Npc_[A-Za-z0-9_]+?)_[Tt]alk(?:ed)?(?:_Day|_Night|01)?$', f['DataName'])
                if m:
                    flags.setdefault(m.group(1), []).append(f['DataName'])
    by = B.save_flags(B.newest_save(Path(cfg['botw'])))
    names = {a[0]: a[1] for a in w['actors']}
    spots = {}
    for o in w['objects']:
        a = w['actors'][o[4]][0]
        if a in flags:
            spots.setdefault(a, []).append([o[0], o[1], o[3]])
    out = []
    for a, fl in flags.items():
        nm = names.get(a)
        if not nm or nm.startswith('Npc_'):
            continue
        sp = spots.get(a, [])
        talked = any((by.get(B.crc(f)) or [0])[0] for f in fl)
        out.append({'npc': a, 'name': nm, 'place': place_of(w, *sp[0]) if sp else '', 'spot': sp[0] if sp else None, 'talked': bool(talked)})
    out.sort(key=lambda p: (p['place'] or '~', p['name']))
    return out


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s shops</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--warn:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:18px 28px 6px}h1{margin:0;font-size:22px}h2{font-size:16px;margin:18px 28px 8px;display:flex;gap:10px;align-items:baseline}h2 span{font-size:13px;color:var(--dim);font-weight:normal}
.sub{color:var(--dim);font-size:13px}.tools{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:8px 28px}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);border-radius:7px;padding:6px 10px;font:inherit;font-size:13px;min-width:280px}
.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:5px 11px;cursor:pointer;font:inherit;font-size:13px}.seg button.on{background:#2f3a40;color:var(--text)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px;margin:0 28px}
.shop{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.sh{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.sh b{font-size:14.5px}.sh .pl{color:var(--dim);font-size:12.5px;flex:1}
a{color:var(--gold);text-decoration:none;font-size:12px}a:hover{text-decoration:underline}
.goods{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}.g{display:inline-flex;align-items:center;gap:4px;background:#232a2e;border-radius:12px;padding:1px 8px 1px 2px;font-size:12.5px}.g img{width:20px;height:20px}.g em{font-style:normal;color:var(--dim);font-size:11px}.g.hit{outline:1px solid var(--gold)}
.ppl{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:6px;margin:0 28px 28px}.p{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--warn);border-radius:8px;padding:6px 10px;display:flex;gap:8px;align-items:baseline}
.p.ok{border-left-color:var(--good);opacity:.7}.p b{font-size:13.5px}.p span{color:var(--dim);font-size:12px;flex:1}.empty{color:var(--dim);margin:8px 28px}
button:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid var(--focus);outline-offset:1px}
</style></head><body>
<header><h1>Shops and people</h1><div class="sub">What every shop and traveling merchant sells, from the game files, and where they are.</div></header>
<div class="tools"><input type="search" id="q" placeholder="Who sells... (Hylian Rice, arrows, a town)" aria-label="Search shops"></div>
<h2>Shops <span id="sc"></span></h2><div class="grid" id="shops"></div>
<div id="pwrap"></div>
<script>
const D=%(data)s;
const $=id=>document.getElementById(id),esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const nm=a=>(D.items[a]||[a])[0],ic=a=>(D.items[a]||[])[1];
const go=s=>s?`<a href="#" class="goto" data-x="${s[0]}" data-z="${s[1]}" data-l="${s[2]}">on Map</a>`:'';
let pshow=localStorage.getItem('people_show')||'not';
function render(){const q=$('q').value.trim().toLowerCase();
 const list=D.shops.filter(s=>!q||(s.name+' '+s.place).toLowerCase().includes(q)||s.goods.some(g=>nm(g[0]).toLowerCase().includes(q)));
 $('sc').textContent=`${list.length} of ${D.shops.length}`;
 $('shops').innerHTML=list.map(s=>`<div class="shop"><div class="sh"><b>${esc(s.name||(s.roams?'Traveling merchant':'Shop'))}</b><span class="pl">${esc(s.place||(s.spots.length?'':s.roams?'travels the roads':'spot not found'))}${s.spots.length>1?' &middot; '+s.spots.length+' spots':''}</span>${go(s.spots[0])}</div>`
  +`<div class="goods">${s.goods.map(([a,p])=>`<span class="g${q&&nm(a).toLowerCase().includes(q)?' hit':''}">${ic(a)?`<img src="${ic(a)}" alt="">`:''}${esc(nm(a))}${p?`<em>${esc(p.replace(' rupees',''))}</em>`:''}</span>`).join('')}</div></div>`).join('')||'<div class="empty">No shop sells that.</div>';
 if(!D.people.length){$('pwrap').innerHTML=D.game==='botw'?'':'<h2>People <span>TotK saves don&#39;t record who you&#39;ve talked to, so this is BotW only.</span></h2>';return}
 const talked=D.people.filter(p=>p.talked).length;
 const pl=D.people.filter(p=>(pshow==='all'||!p.talked)&&(!q||(p.name+' '+p.place).toLowerCase().includes(q)));
 $('pwrap').innerHTML=`<h2>People <span>${talked} of ${D.people.length} talked to (townsfolk the game keeps track of)</span></h2>`
  +`<div class="tools"><div class="seg" id="pshow"><button data-v="not" class="${pshow==='not'?'on':''}">Not talked to yet</button><button data-v="all" class="${pshow==='all'?'on':''}">Everyone</button></div></div>`
  +`<div class="ppl">${pl.map(p=>`<div class="p${p.talked?' ok':''}"><b>${esc(p.name)}</b><span>${esc(p.place)}${p.talked?' &middot; talked &#10003;':''}</span>${go(p.spot)}</div>`).join('')||'<div class="empty">Nobody left.</div>'}</div>`;
 document.querySelectorAll('#pshow button').forEach(b=>{b.type='button';b.onclick=()=>{pshow=b.dataset.v;localStorage.setItem('people_show',pshow);render()}})}
$('q').oninput=render;render();
document.addEventListener('click',ev=>{const a=ev.target.closest('a.goto');if(!a)return;ev.preventDefault();
 const g={x:a.dataset.x,z:a.dataset.z,l:a.dataset.l};
 if(window.parent!==window)window.parent.postMessage({type:'zt-open',game:D.game,tab:'map',goto:g},'*');else location.href=D.game+'-map.html#'+new URLSearchParams(g)});
</script></body></html>
"""


def page(game):
    import html
    from icons_tex import icons
    w = world_index.get(game)
    sh = get(game)
    cfg = json.loads((HERE / 'config.json').read_text())
    if game == 'botw':
        from botw_armor import BotW
        g = BotW(cfg['botw'])
    else:
        from fuse import Game
        g = Game(cfg['totk'])
    names, _ = g.names()
    # Great Fairies upgrade armor rather than sell it; leave out things with no in-game name
    sh = [dict(s, name=s['name'] or names.get(s['npc'], ''), roams=roams(s['npc']), goods=[x for x in s['goods'] if names.get(x[0])]) for s in sh if not s['npc'].startswith('Npc_DressFairy')]
    sh = [s for s in sh if s['goods']]
    goods = {a for s in sh for a, _ in s['goods']}
    try:
        pics = icons(g, list(goods))
    except Exception:  # noqa: BLE001
        pics = {}
    data = {'game': game, 'shops': sh, 'people': people(game, w),
            'items': {a: [names.get(a, a), pics.get(a, '')] for a in goods}}
    title = 'Breath of the Wild' if game == 'botw' else 'Tears of the Kingdom'
    out = HERE / f'{game}-shops.html'
    out.write_text(PAGE % {'title': html.escape(title), 'data': json.dumps(data).replace('</', '<\\/')}, encoding='utf-8')
    return out, data


if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'botw').lower()
    if '--page' in sys.argv:
        out, d = page(game)
        print(f"{len(d['shops'])} shops, {sum(p['talked'] for p in d['people'])} of {len(d['people'])} people talked to\n{out}")
        sys.exit()
    s = get(game)
    print(f'{len(s)} shops, {sum(1 for x in s if x["spots"])} placed on the map')
    for x in s[:15]:
        print(' ', x['npc'], '|', x['name'], '|', x['place'], '|', len(x['goods']), 'goods:', ', '.join(g[0] for g in x['goods'][:6]))
