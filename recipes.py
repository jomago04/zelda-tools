"""Recipes you can cook: every dish your bag can make right now (not just the best one), and which dishes you've
never cooked. Read from the game's own cooking table (BotW Cooking/CookData, TotK Cooking/CookingTable, mods
first) and your newest save. Writes <game>-recipes.html.
usage: python -I recipes.py botw|totk [--no-open]

How the game picks a dish (as the cooking table is laid out): recipes are tried in order; one matches when every
slot of it is filled by its own, different thing in the pot (4 different plants for Copious Fried Wild Greens; the
same herb four times isn't enough) and everything in the pot fits one of its slots. One kind of thing on its own
tries the single-ingredient recipes first. Nothing matches: Dubious Food."""
import html
import itertools
import json
import struct
import sys
import webbrowser
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import byml  # noqa: E402

crc = lambda s: zlib.crc32(s.encode()) & 0xffffffff
# how a tag reads in "needs ..."
TAG_LABEL = {
    'CookFruit': 'a fruit', 'CookMushroom': 'a mushroom', 'CookMeat': 'meat', 'CookFish': 'a fish or snail',
    'CookPlant': 'a vegetable or herb', 'CookEnemy': 'a monster part', 'CookInsect': 'a critter', 'CookOre': 'a gem or ore',
    'CookSpice': 'a spice', 'CookGolem': 'a construct part', 'CookForeign': 'a Zonai part', 'CookEMedicine': 'a medicine',
    'CookLowPrice': 'a cheap ingredient', 'CookFailure': 'something inedible', 'CookFairy': 'a fairy',
}


# ---------------- reading each game
def botw(folder):
    from botw_armor import BotW
    from botw_inv import yaz0, save_flags, porch
    g = BotW(folder)
    info, _ = g.actor_info()
    names, _ = g.names()
    cd = byml.parse(yaz0(g.pack('Pack/Bootup.pack')['Cooking/CookData.sbyml']))
    by_crc = {crc(a): a for a in info}
    tag_name = {crc(t): t for t in TAG_LABEL}
    tags = {a: {tag_name.get(t, t) for t in (v.get('tags') or {}).values()} for a, v in info.items()}

    def groups(r):
        acts = r.get('Actors') or []
        tg = r.get('Tags') or []
        if acts and not isinstance(acts[0], list):  # single recipes: one flat slot
            return [[('a', by_crc.get(x, str(x))) for x in acts] + [('t', tag_name.get(x, x)) for x in tg]]
        as_groups = lambda xs: [x if isinstance(x, list) else [x] for x in xs]
        return ([[('a', by_crc.get(x, str(x))) for x in grp] for grp in as_groups(acts)]
                + [[('t', tag_name.get(x, x)) for x in grp] for grp in as_groups(tg)])
    recipes = [(by_crc.get(r['Recipe'], str(r['Recipe'])), groups(r), False) for r in cd['Recipes']]
    singles = [(by_crc.get(r['Recipe'], str(r['Recipe'])), groups(r), True) for r in cd['SingleRecipes']]
    fail = cd['System'].get('FA', 'Item_Cook_O_01')
    sav = sorted((g.folder / 'save').rglob('game_data.sav'), key=lambda p: p.stat().st_mtime)[-1]
    by = save_flags(sav)
    bag = {}
    for a, c in porch(by):
        if c > 0 and a in tags and not a.startswith(('Weapon_', 'Armor_', 'Item_Cook_', 'Obj_DLC', 'Obj_KorokNuts')):
            bag[a] = bag.get(a, 0) + c
    cooked = {a for a in names if a.startswith('Item_Cook_') and (by.get(crc('IsGet_' + a)) or [0])[0]}
    return dict(game=g, names=names, tags=tags, recipes=recipes, singles=singles, fail=fail, bag=bag, cooked=cooked,
                save=sav, aliases={})


def totk(folder):
    from fuse import Game, newest
    from totk_inv import save as material_pouch
    import totk_track as T
    g = Game(folder)
    names, _ = g.names()
    def raw(path):  # mods first; .zs files come compressed
        for _, romfs in g.mods:
            if (romfs / path).exists():
                b = (romfs / path).read_bytes()
                break
        else:
            b = g.read(path)
        return g.unz(b) if b[:4] == b'\x28\xb5\x2f\xfd' else b
    t = byml.parse(raw('Cooking/CookingTable.game__cooking__Table.bgyml'))
    tdata, _ = g.file('RSDB/Tag.Product.143.rstbl.byml.zs')
    tt = byml.parse(tdata)
    paths, taglist = tt['PathList'], tt['TagList']
    n = struct.unpack_from('<I', tdata, tt['BitTable'])[0]
    bits = tdata[tt['BitTable'] + 4: tt['BitTable'] + 4 + n]
    cook_tags = [(j, tg) for j, tg in enumerate(taglist) if tg.startswith('Cook')]
    tags = {}
    for i in range(len(paths) // 3):
        a = paths[i * 3 + 1]
        s = set()
        for j, tg in cook_tags:
            b = i * len(taglist) + j
            if bits[b >> 3] >> (b & 7) & 1:
                s.add(tg)
        if s:
            tags[a] = s

    def groups(r):
        return [[('a' if x['Type'] == 'Actor' else 't', x['Name']) for x in m['TargetList']] for m in r['MaterialList']]
    recipes = [(r['ResultActorName'], groups(r), False) for r in t['RecipeList']]
    singles = [(r['ResultActorName'], groups(r), True) for r in t['SingleRecipeList']]
    fail = t['SystemData'].get('FailActorName', 'Item_Cook_O_01')
    sav = newest(Path(folder))
    aliases = g.aliases()
    bag = {}
    for a, c in material_pouch(sav)[0]:
        bag[a] = bag.get(a, 0) + c
    status, _ = T.read_save(sav)
    from murmur import murmur3
    cooked = {a for a in names if a.startswith('Item_Cook_') and status.get(murmur3(f'IsGet.{a}'.encode()))}
    return dict(game=g, names=names, tags=tags, recipes=recipes, singles=singles, fail=fail, bag=bag, cooked=cooked,
                save=sav, aliases=aliases)


# ---------------- cooking
def rules(d):
    """(tags_of, same, fits, cook) for one game's tables; the Horses page cooks with these too"""
    tags, aliases = d['tags'], d['aliases']
    rev = {}
    for a, b in aliases.items():
        rev.setdefault(b, a)
    tags_of = lambda a: tags.get(a) or tags.get(aliases.get(a, '')) or tags.get(rev.get(a, '')) or set()
    same = lambda a, x: a == x or aliases.get(a) == x or aliases.get(x) == a
    fits = lambda a, grp: any(same(a, v) if k == 'a' else v in tags_of(a) for k, v in grp)
    recipes, singles = d['recipes'], d['singles']

    def filled(kinds, grps):
        """every slot gets a different kind of thing"""
        owner = {}

        def place(i, seen):
            for a in kinds:
                if a not in seen and fits(a, grps[i]):
                    seen.add(a)
                    if a not in owner or place(owner[a], seen):
                        owner[a] = i
                        return True
            return False
        return len(grps) <= len(kinds) and all(place(i, set()) for i in range(len(grps)))

    def cook(pot):
        """the dish this pot makes"""
        kinds = set(pot)
        order = singles + recipes if len(kinds) == 1 else recipes + singles
        for dish, grps, _ in order:
            if all(any(fits(a, grp) for grp in grps) for a in kinds) and filled(kinds, grps):
                return dish
        return d['fail']
    return tags_of, same, fits, cook


def build(game, folder):
    d = botw(folder) if game == 'botw' else totk(folder)
    tags, aliases, names = d['tags'], d['aliases'], d['names']
    recipes, singles = d['recipes'], d['singles']
    tags_of, same, fits, cook = rules(d)
    rev = {b: a for a, b in reversed(list(aliases.items()))}

    bag = {a: c for a, c in d['bag'].items() if tags_of(a)}
    # don't sell: what the armor page says you still need (keep-<game>.json); examples spend spare stock first
    try:
        keep = {k: v[1] for k, v in json.loads((HERE / f'keep-{game}.json').read_text(encoding='utf-8')).items()}
    except Exception:  # noqa: BLE001
        keep = {}
    need = lambda a: keep.get(a) or keep.get(aliases.get(a, '')) or keep.get(rev.get(a, '')) or 0
    all_dishes = []
    for dish, _, _ in recipes + singles:
        if dish not in all_dishes:
            all_dishes.append(dish)
    if d['fail'] not in all_dishes:
        all_dishes.append(d['fail'])
    # every cookable thing in the game, for "needs ..." examples
    ingredient_names = {a: names[a] for a in tags if a in names and (a.startswith(('Item_', 'Animal_Insect', 'BeeHome')))}
    out = {}
    for dish, grps, single in recipes + singles:
        if dish in out and out[dish]['can']:
            continue
        # what you have most of first, so the example doesn't spend your rare stuff
        opts = [sorted((a for a in bag if fits(a, grp)), key=lambda a: -(bag[a] - need(a))) for grp in grps]
        example = None
        if all(opts):
            tries = 0
            for combo in itertools.product(*[o[:10] for o in opts]):
                tries += 1
                if tries > 3000:
                    break
                use = {}
                for a in combo:
                    use[a] = use.get(a, 0) + 1
                if len(combo) > 5 or any(bag[a] < n for a, n in use.items()):
                    continue
                if cook(list(combo)) == dish:
                    example = list(combo)
                    break
        def label(grp):
            ts = [TAG_LABEL.get(v, '') for k, v in grp if k == 't']
            acts = [names.get(v, v) for k, v in grp if k == 'a']
            parts = [x for x in ts if x] + acts
            if not parts:  # a tag without a nice label: name a few things that have it
                ex = sorted({nm for a, nm in ingredient_names.items() if fits(a, grp)})[:3]
                parts = [' or '.join(ex) if ex else 'a special ingredient']
            return ' or '.join(dict.fromkeys(parts))
        rec = {'can': bool(example), 'example': example, 'slots': [label(g_) for g_ in grps],
               'opts': [[a for a in o][:12] for o in opts], 'missing': [label(g_) for g_, o in zip(grps, opts) if not o]}
        if dish not in out or (rec['can'] and not out[dish]['can']):
            out[dish] = rec
    # dubious food: always possible with two things that don't go together
    out.setdefault(d['fail'], {'can': len(bag) >= 2, 'example': None, 'slots': ['anything that fits no recipe'], 'opts': [], 'missing': []})
    out[d['fail']]['can'] = len(bag) >= 2
    out[d['fail']]['note'] = 'Any mix that fits no recipe.'
    used = set(bag) | {a for r in out.values() for o in r['opts'] for a in o}
    from icons_tex import icons
    try:
        pics = icons(d['game'], list(used) + all_dishes)
    except Exception:  # noqa: BLE001
        pics = {}
    dishes = [{'id': a, 'name': names.get(a, a), 'icon': pics.get(a, ''), 'cooked': a in d['cooked'], **out.get(a, {'can': False})}
              for a in all_dishes]
    return {'game': game, 'dishes': dishes, 'save': str(d['save']),
            'items': {a: [names.get(a, a), pics.get(a, ''), d['bag'].get(a, 0), need(a)] for a in used}}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s recipes</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--warn:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:18px 28px 6px}h1{margin:0;font-size:22px}.sub{color:var(--dim);font-size:13px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin:12px 28px}.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:170px}
.stat b{display:block;font-size:22px}.stat span{color:var(--dim);font-size:12.5px}.bar{height:6px;background:var(--line);border-radius:3px;margin-top:6px;overflow:hidden}.bar i{display:block;height:100%%;background:var(--gold)}
.tools{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 28px 10px}
.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:5px 11px;cursor:pointer;font:inherit;font-size:13px}
.seg button.on{background:#2f3a40;color:var(--text)}input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);border-radius:7px;padding:6px 10px;font:inherit;font-size:13px;min-width:240px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px;margin:0 28px 28px}
.dish{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:6px}
.dish.no{opacity:.62}.dh{display:flex;align-items:center;gap:10px}.dh img{width:40px;height:40px}.dh b{flex:1;font-size:14.5px}
.pill{font-size:11px;border-radius:10px;padding:1px 8px;white-space:nowrap}.pill.new{background:#3a3220;color:var(--gold)}.pill.done{background:#22301f;color:var(--good)}
.ex{display:flex;flex-wrap:wrap;gap:4px;align-items:center}.ing{display:inline-flex;align-items:center;gap:4px;background:#232a2e;border-radius:12px;padding:1px 8px 1px 2px;font-size:12.5px}
.ing img{width:20px;height:20px}.ing.keep{background:#3a2622}.ing .kp{color:#e7a07f}.ing em{font-style:normal;color:var(--dim);font-size:11px}.plus{color:var(--dim);font-size:12px}
.need{font-size:12.5px;color:var(--warn)}.alt{font-size:12px;color:var(--dim)}.alt summary{cursor:pointer}.alt ul{margin:4px 0 0;padding-left:18px}
.empty{color:var(--dim);margin:20px 28px}button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--focus);outline-offset:1px}
</style></head><body>
<header><h1>Recipes you can cook</h1><div class="sub">From your %(title)s save (%(when)s) and the game's own cooking table. Every dish your bag can make right now, not just the best one.</div></header>
<div class="stats" id="stats"></div>
<div class="tools"><div class="seg" id="show"><button data-v="can">I can cook now</button><button data-v="new">Can cook, never made</button><button data-v="all">All recipes</button></div>
<input type="search" id="q" placeholder="Search dishes or ingredients" aria-label="Search recipes"></div>
<div class="grid" id="grid"></div>
<script>
const D=%(data)s;
const $=id=>document.getElementById(id),esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const it=a=>D.items[a]||[a,'',0];
const chip=a=>{const [n,ic,c,k]=it(a);return `<span class="ing${k&&c<=k?' keep':''}"${k?` title="Your armor upgrades still need ${k}${c>k?` (${c-k} spare)`:': don&#39;t cook these'}"`:''}>${ic?`<img src="${ic}" alt="">`:''}${esc(n)}<em>x${c}</em>${k?`<em class="kp">${c>k?'armor &middot; '+(c-k)+' spare':'keep for armor'}</em>`:''}</span>`};
const can=D.dishes.filter(d=>d.can).length,done=D.dishes.filter(d=>d.cooked).length,fresh=D.dishes.filter(d=>d.can&&!d.cooked).length,N=D.dishes.length;
$('stats').innerHTML=`<div class="stat"><b>${can}</b><span>dishes you can cook right now</span></div>`
 +`<div class="stat"><b>${done} / ${N}</b><span>different dishes you've ever cooked</span><div class="bar"><i style="width:${Math.min(100,100*done/100)}%%"></i></div><span>${done>=100?'100 reached':(100-done)+' to go for 100'}</span></div>`
 +`<div class="stat"><b>${fresh}</b><span>new ones you could make now</span></div>`;
let show=localStorage.getItem('recipes_show')||'can';
function card(d){
 const head=`<div class="dh">${d.icon?`<img src="${d.icon}" alt="">`:''}<b>${esc(d.name)}</b>${d.cooked?'<span class="pill done">cooked &#10003;</span>':'<span class="pill new">never made</span>'}</div>`;
 let body='';
 if(d.note)body+=`<div class="alt">${esc(d.note)}</div>`;
 if(d.can&&d.example)body+=`<div class="ex">${d.example.map(chip).join('<span class="plus">+</span>')}</div>`;
 if(d.can&&d.opts&&d.opts.some(o=>o.length>1))body+=`<details class="alt"><summary>Other things that work</summary><ul>${d.slots.map((s,i)=>`<li>${esc(s)}: ${d.opts[i].map(a=>esc(it(a)[0])).join(', ')}</li>`).join('')}</ul></details>`;
 if(!d.can&&d.slots)body+=`<div class="alt">Takes: ${d.slots.map(esc).join(' + ')}</div>`+(d.missing&&d.missing.length?`<div class="need">You have no ${d.missing.map(esc).join(', no ')}</div>`:(d.slots.length?'<div class="need">You have the right kinds, just not enough of them</div>':''));
 return `<div class="dish${d.can?'':' no'}">${head}${body}</div>`}
function render(){
 document.querySelectorAll('#show button').forEach(b=>{b.classList.toggle('on',b.dataset.v===show);b.setAttribute('aria-pressed',String(b.dataset.v===show))});
 const q=$('q').value.trim().toLowerCase();
 const list=D.dishes.filter(d=>(show==='all'||d.can)&&(show!=='new'||!d.cooked)).filter(d=>!q||d.name.toLowerCase().includes(q)||(d.slots||[]).join(' ').toLowerCase().includes(q)||(d.example||[]).some(a=>it(a)[0].toLowerCase().includes(q)))
  .sort((a,b)=>(b.can-a.can)||(a.cooked-b.cooked)||a.name.localeCompare(b.name));
 $('grid').innerHTML=list.length?list.map(card).join(''):'<div class="empty">Nothing here. Try "All recipes".</div>'}
document.querySelectorAll('#show button').forEach(b=>{b.type='button';b.onclick=()=>{show=b.dataset.v;localStorage.setItem('recipes_show',show);render()}});
$('q').oninput=render;render();
</script></body></html>
"""


if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'botw').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    import time
    data = build(game, cfg[game])
    title = 'Breath of the Wild' if game == 'botw' else 'Tears of the Kingdom'
    when = time.strftime('%b %d, %I:%M %p', time.localtime(Path(data['save']).stat().st_mtime))
    data.pop('save')
    out = HERE / f'{game}-recipes.html'
    out.write_text(PAGE % {'title': html.escape(title), 'when': when, 'data': json.dumps(data).replace('</', '<\\/')}, encoding='utf-8')
    d = data['dishes']
    print(f"{sum(x['can'] for x in d)} of {len(d)} dishes cookable now, {sum(x['cooked'] for x in d)} cooked before\n{out}")
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
