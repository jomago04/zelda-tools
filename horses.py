"""TotK horse upgrades: your registered horses, their stars, and the meals the horse god Malanya wants for the next one,
with what your bag can cook. Read from your newest save and the game's own tables (mods first: The Second Quest asks
for fewer meals than the base game). Writes totk-horses.html.
usage: python -I horses.py [--no-open]

How it works in the game (read from its code): each star needs every meal on its list; Strength is stored as health
and goes up by 50 per star, the other three go up one level. Malanya skips both kinds of giant horse."""
import html
import itertools
import json
import struct
import sys
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import byml  # noqa: E402
import recipes  # noqa: E402
from murmur import murmur3  # noqa: E402

TABLE = 'Game/HorseUpgrade/HorseUpgradeRequirementTable/Default.game__HorseUpgradeRequirementTable.bgyml'
# OwnedHorseList fields in the save (the last two under their hashes: HorsePower is what the game calls Pull)
NAME, ACTOR, BOND, TYPE = 0xd2ddb868, 0x7bde80e9, 0xdcd9f005, 0xcea848b6
HEALTH, SPEED, STAMINA, PULL = 0xafe462c3, 0xc0775abf, 0xc8454f7c, 0x10d564d7
GIANT = (2, 13)  # horse types Malanya won't upgrade: the giant horse and the giant white stallion
STATS = (('Toughness', 'Strength'), ('Speed', 'Speed'), ('Stamina', 'Stamina'), ('Power', 'Pull'))  # table key, in-game name
KIND = {'CookPlant': ('any vegetable or herb', 'different vegetables or herbs')}


def strength_stars(health):
    return 1 + sum(health > x for x in (100, 150, 200, 250))


def read_save(sav):
    """(horses, cooked meals in the bag {actor: count})"""
    d = Path(sav).read_bytes()
    by = {}
    for off in range(0x20, struct.unpack_from('<I', d, 8)[0], 8):
        h, v = struct.unpack_from('<II', d, off)
        if h:
            by[h] = v

    def arr(key, fmt, size):
        if key not in by:
            return []
        o = by[key]
        n = struct.unpack_from('<I', d, o)[0]
        if fmt == 's8':
            return [d[o + 4 + i * size: o + 4 + (i + 1) * size].split(b'\0')[0].decode() for i in range(n)]
        if fmt == 's16':
            return [d[o + 4 + i * size: o + 4 + (i + 1) * size].decode('utf-16-le', 'replace').split('\0')[0] for i in range(n)]
        return list(struct.unpack_from(f'<{n}{fmt}', d, o + 4))
    actors, names = arr(ACTOR, 's8', 64), arr(NAME, 's16', 32)
    bond, kind = arr(BOND, 'f', 4), arr(TYPE, 'i', 4)
    hp, speed, stamina, pull = (arr(k, 'i', 4) for k in (HEALTH, SPEED, STAMINA, PULL))
    horses = [{'name': names[i] or 'Horse', 'actor': a, 'bond': round(100 * bond[i]), 'health': hp[i], 'giant': kind[i] in GIANT,
               'stars': [strength_stars(hp[i]), min(5, speed[i] + 1), min(5, stamina[i]), min(5, pull[i] + 1)]}
              for i, a in enumerate(actors) if a]
    meals = {}
    for a in arr(murmur3(b'Pouch.Food.Content.Name'), 's8', 64):
        if a:
            meals[a] = meals.get(a, 0) + 1
    return horses, meals


def meal_table(g):
    """({stat: [[(meal, count)...] for 1->2, 2->3, 3->4, 4->5]}, what a revival costs, where the table came from)"""
    src = 'base game'
    for name, romfs in g.mods:
        if (romfs / TABLE).exists():
            b, src = (romfs / TABLE).read_bytes(), name
            break
    else:
        b = g.read(TABLE)
    t = byml.parse(g.unz(b) if b[:4] == b'\x28\xb5\x2f\xfd' else b)
    one = lambda r: (r['ActorName'].split('/')[-1].split('.')[0], r['Num'])
    return ({key: [[one(r) for r in t[f'{key}UpgradeRequirementsLv{i}']['RequirementList']] for i in range(1, 5)] for key, _ in STATS},
            one(t['ResuscitationRequiremants']), src)


def how_to_cook(d, meals):
    """{meal: [{'label', 'opts': [item, ...]}, ...]}: the simplest recipe of each meal, with only the things that
    really make it (a Swift Carrot in Cream of Vegetable Soup makes Veggie Cream Soup instead)"""
    tags_of, same, fits, cook = recipes.rules(d)
    names = d['names']
    items = []
    seen = set()
    for a in list(d['bag']) + sorted(d['tags']):  # the bag's own ids first; an item can go by two ids
        if a in names and names[a] not in seen and a.startswith(('Item_', 'BeeHome')) and not a.startswith(('Item_Cook_', 'Item_Roast_')) and tags_of(a):
            seen.add(names[a])
            items.append(a)
    out = {}
    for meal in meals:
        best = None
        for dish, grps, _ in d['singles'] + d['recipes']:
            if dish != meal or (best and len(best) <= len(grps)):
                continue
            pools = [[a for a in items if fits(a, grp)] for grp in grps]
            base = next((c for c in itertools.islice(itertools.product(*pools), 20000)
                         if len(set(c)) == len(c) and cook(list(c)) == meal), None)
            if not base:
                continue
            slots = []
            for i, (grp, pool) in enumerate(zip(grps, pools)):
                rest = [a for j, a in enumerate(base) if j != i]
                opts = sorted((a for a in pool if a in rest or cook(rest + [a]) == meal), key=lambda a: -d['bag'].get(a, 0))
                slots.append({'label': KIND.get(grp[0][1], ('',))[0] if grp[0][0] == 't' else ' or '.join(names[a] for a in opts), 'opts': opts})
            best = slots
        if best:
            out[meal] = best
    return out


def build(folder):
    d = recipes.totk(folder)
    g, names = d['game'], d['names']
    horses, bag_meals = read_save(d['save'])
    table, revive, src = meal_table(g)
    meals = sorted({m for lv in table.values() for reqs in lv for m, _ in reqs})
    cook = how_to_cook(d, meals)
    used = {a for slots in cook.values() for s in slots for a in s['opts']} | {revive[0]}
    try:  # what the armor page still needs, so the page doesn't cook it away
        keep = {k: v[1] for k, v in json.loads((HERE / 'keep-totk.json').read_text(encoding='utf-8')).items()}
    except Exception:  # noqa: BLE001
        keep = {}
    al = d['aliases']
    rev = {b: a for a, b in al.items()}
    either = lambda t, a: t.get(a) or t.get(al.get(a, '')) or t.get(rev.get(a, '')) or 0
    try:
        from icons_tex import icons
        pics = icons(g, list(used) + meals)
    except Exception:  # noqa: BLE001
        pics = {}
    sold, onmap = {}, set()
    try:
        import shops
        import world_index
        w = world_index.get('totk')
        onmap = {*w['item_names'].values(), *(a[1] for a in w['actors'] if a[1] and a[2] != 'enemy')}
        for s in shops.get('totk'):
            for a, price in s['goods']:
                if a in used and s['name'] and s['spots']:
                    sold.setdefault(a, []).append([s['name'], s['place'], *s['spots'][0]])
    except Exception:  # noqa: BLE001
        pass
    for h in horses:
        h['breed'] = names.get(h['actor'], 'Horse')
    return {'horses': horses, 'stats': [n for _, n in STATS], 'need': [table[k] for k, _ in STATS], 'src': src, 'cook': cook,
            'meals': {m: [names.get(m, m), pics.get(m, ''), bag_meals.get(m, 0)] for m in meals},
            'items': {a: [names.get(a, a), pics.get(a, ''), either(d['bag'], a), either(keep, a), names.get(a) in onmap, sold.get(a, [])[:2]] for a in used},
            'revive': [names.get(revive[0], revive[0]), revive[1]], 'save': str(d['save'])}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>TotK horse upgrades</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--short:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:20px 28px 6px}h1{margin:0;font-size:24px}h2{margin:0;font-size:17px}.sub,.d{color:var(--dim);font-size:13px}a{color:#8cc4ec}
.stats{display:flex;gap:10px;flex-wrap:wrap;padding:8px 28px}.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 14px}
.stat b{display:block;font-size:20px;font-variant-numeric:tabular-nums}.stat span{color:var(--dim);font-size:12px}.stat.go{border-color:#5fae67;background:#1c2b20}.stat.go b{color:var(--good)}
.horses{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));gap:12px;padding:8px 28px;align-items:start}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.hh{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;margin-bottom:6px}.hh .d{flex:1}
.row{display:grid;grid-template-columns:112px 1fr auto;gap:4px 12px;padding:9px 0;border-top:1px solid var(--line);align-items:start}
.row .st b{display:block;font-size:14px}.stars{color:var(--gold);letter-spacing:1px;white-space:nowrap}.stars i{color:#3a4348;font-style:normal}
.meal{display:flex;gap:8px;align-items:flex-start;margin-bottom:6px}.meal:last-child{margin-bottom:0}.meal>img{width:34px;height:34px;flex:none}
.meal .mn{font-weight:600;font-size:14px}.pill{font-size:11px;border-radius:10px;padding:1px 8px;margin-left:6px;white-space:nowrap;font-weight:400}
.pill.ok{background:#1f3324;color:var(--good)}.pill.cook{background:#33301f;color:var(--gold)}.pill.sh{background:#3a2a22;color:var(--short)}
.ex{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin-top:2px}.ing{display:inline-flex;align-items:center;gap:4px;background:#283036;border-radius:12px;padding:1px 8px 1px 3px;font-size:12.5px}
.ing img{width:20px;height:20px}.ing.sh{background:#3a2a22;color:var(--short)}.ing.keep{box-shadow:inset 0 0 0 1px #7a5a3a}.plus{color:var(--dim);font-size:12px}.ing em{font-style:normal;color:var(--dim);font-size:11px}
button{font:inherit}.add{background:#262d32;color:var(--dim);border:1px solid var(--line);border-radius:6px;padding:3px 9px;font-size:12px;cursor:pointer;white-space:nowrap}.add:hover{color:var(--text)}.add.on{background:#1f3324;color:var(--good);border-color:#34583c}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:5px 12px;cursor:pointer;font-size:13px}.seg button.on{background:#2f3a40;color:var(--text)}
.tools{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:6px 28px;position:sticky;top:0;background:var(--bg);z-index:2;border-bottom:1px solid var(--line)}
.list{margin:12px 28px 28px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;margin:8px 0 14px}
.card{background:#181c1f;border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:13.5px}.card.ok{opacity:.75}.card .ct{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.card img{width:28px;height:28px}.card .ct b{flex:1;font-weight:600}
.card .cn{display:flex;justify-content:space-between;font-variant-numeric:tabular-nums;margin-top:3px;align-items:center}.pbar{height:4px;background:var(--line);border-radius:2px;margin-top:5px;overflow:hidden}.pbar i{display:block;height:100%;background:var(--short)}.ok .pbar i{background:var(--good)}
h3{font-size:14px;margin:10px 0 0}.tier{color:var(--gold);font-size:12.5px;margin:2px 0 4px}.empty{padding:20px 28px;color:var(--dim)}
button:focus-visible,a:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
@media (max-width:560px){.row{grid-template-columns:1fr auto}.row .ms{grid-column:1/-1;grid-row:2}}
</style></head><body>
<header><h1>Horse upgrades</h1><div class="sub">@SUB@</div></header>
<div class="stats" id="stats"></div>
<div class="tools"><span class="d">Show</span><div class="seg" id="goal"><button type="button" data-v="next">Next star</button><button type="button" data-v="max">All the way to 5&#9733;</button></div>
<span class="d" id="ghelp"></span></div>
<div class="horses" id="horses"></div>
<section class="list" id="list"></section>
<script>
const D=@DATA@;
const $=id=>document.getElementById(id),esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const LS=(k,d)=>{try{return JSON.parse(localStorage.getItem(k))??d}catch(e){return d}};
let goal=LS('horses_goal','next')==='max'?'max':'next';
const PICK=new Set(LS('horses_pick',[]));   // "horse name|stat" rows on the list; none picked = all of them
const star=n=>`<span class="stars" title="${n} of 5 stars">${'&#9733;'.repeat(n)}<i>${'&#9733;'.repeat(5-n)}</i></span>`;
const pic=u=>u?`<img src="${u}" alt="">`:'';
const PLANT=(Object.values(D.cook).flat().find(s=>s.label&&s.opts.length>8)||{}).label;
// every upgrade still open: {h: horse, s: stat, from: its stars, tiers: meals per star}
const ROWS=[];D.horses.forEach((h,hi)=>{if(!h.giant)h.stars.forEach((n,s)=>{if(n>0&&n<5)ROWS.push({h,hi,s,n,id:h.name+'|'+D.stats[s],tiers:D.need[s].slice(n-1)})})});
const wants=(r,g)=>{const o={};(g==='next'?r.tiers.slice(0,1):r.tiers).flat().forEach(([m,q])=>o[m]=(o[m]||0)+q);return Object.entries(o)};
const add=(a,b)=>{b.forEach(([m,q])=>a[m]=(a[m]||0)+q);return a};

// fill a list of meals from the bag: ready-made ones first, then cook. Things only one recipe slot can use go first,
// and what your armor upgrades still need is used last.
function plan(list,stock){
 const food=Object.assign({},stock?stock.food:Object.fromEntries(Object.entries(D.meals).map(([m,x])=>[m,x[2]])));
 const inv=Object.assign({},stock?stock.inv:Object.fromEntries(Object.entries(D.items).map(([a,x])=>[a,x[2]])));
 const res={meals:{},units:[],short:{},need:{},food,inv};
 list.forEach(([m,q])=>{const r=res.meals[m]=res.meals[m]||{q:0,bag:0,units:[]};r.q+=q;const b=Math.min(q,food[m]||0);food[m]-=b;r.bag+=b;
  for(let i=b;i<q;i++){const u={m,got:[]};r.units.push(u);res.units.push(u)}});
 const jobs=res.units.flatMap(u=>(D.cook[u.m]||[]).map((s,i)=>({u,s,i,same:D.cook[u.m].filter(t=>t.label===s.label).length})));
 jobs.sort((a,b)=>a.s.opts.length-b.s.opts.length||b.same-a.same);
 jobs.forEach(({u,s,i})=>{const free=a=>inv[a]-D.items[a][3],inPot=u.got.filter(Boolean).map(x=>x.a);
  const o=s.opts.filter(a=>inv[a]>0&&!inPot.includes(a)).sort((a,b)=>free(b)-free(a))[0];
  const n=res.need[s.label]=res.need[s.label]||{s,q:0,short:0,used:{}};n.q++;
  if(o){u.got[i]={a:o,keep:free(o)<=0};inv[o]--;n.used[o]=(n.used[o]||0)+1}
  else{u.got[i]={miss:s};n.short++}});
 res.units.forEach(u=>u.ok=!!D.cook[u.m]&&u.got.every(x=>x.a));
 res.ok=res.units.every(u=>u.ok);return res}
const chip=x=>{if(x.miss)return`<span class="ing sh">need ${esc(x.miss.label)}</span>`;const [n,ic,c,k]=D.items[x.a];
 return`<span class="ing${x.keep?' keep':''}" title="You have ${c}${x.keep?`, but your armor upgrades still need ${k}`:''}">${pic(ic)}${esc(n)}${x.keep?'<em>armor needs it</em>':''}</span>`};
function meal(m,r){const [n,ic]=D.meals[m],all=r.bag>=r.q,ok=r.units.every(u=>u.ok),u=r.units.find(u=>!u.ok)||r.units[0];
 return`<div class="meal">${pic(ic)}<div><span class="mn">${esc(n)}${r.q>1?' &times;'+r.q:''}</span>`
  +(all?'<span class="pill ok">in your bag &#10003;</span>':ok?`<span class="pill cook">can cook${r.bag?` (${r.bag} in bag)`:''}</span>`:'<span class="pill sh">missing something</span>')
  +(u?`<div class="ex">${u.got.map(chip).join('<span class="plus">+</span>')}</div>`:'')+'</div></div>'}

function horse(h,hi){
 const rows=h.stars.map((n,s)=>{const r=ROWS.find(r=>r.hi===hi&&r.s===s);
  const st=`<div class="st"><b>${D.stats[s]}</b>${n?star(n):'<span class="d">none</span>'}${s===0?`<div class="d">${h.health} health</div>`:''}</div>`;
  if(!r)return`<div class="row">${st}<div class="d ms">${h.giant?'':n===5?'Maxed &#10003;':''}</div><span></span></div>`;
  const body=goal==='next'||r.tiers.length===1?tier(r.tiers[0],n):r.tiers.map((t,i)=>tier(t,n+i)).join('');
  const on=PICK.has(r.id);
  return`<div class="row">${st}<div class="ms">${body}</div><button type="button" class="add${on?' on':''}" data-id="${esc(r.id)}" aria-pressed="${on}">${on?'&#10003; on list':'+ list'}</button></div>`}).join('');
 return`<section><div class="hh"><h2>${esc(h.name)}</h2><span class="d">${esc(h.breed)} &middot; bond ${h.bond}%</span></div>`
  +(h.giant?'<div class="d" style="margin-bottom:8px">Malanya won\\'t upgrade giant horses, so these stars are final.</div>':'')+rows+'</section>'}
const tier=(t,n)=>{const p=plan(t);return`<div class="tier">${n}&#9733; to ${n+1}&#9733;</div>`+Object.entries(p.meals).map(([m,r])=>meal(m,r)).join('')};

function need(label,n){ // one ingredient of the shopping list
 const opts=n.s.opts,plant=label===PLANT,have=n.q-n.short,ok=!n.short,it=D.items[opts[0]];
 const find=plant?'Hyrule Herb':opts.map(a=>D.items[a]).find(x=>x[4]);const fname=plant?find:find&&find[0];
 const sold=opts.flatMap(a=>D.items[a][5]).slice(0,2);
 const using=Object.entries(n.used).map(([a,q])=>`${q} ${esc(D.items[a][0])}`).join(', ');
 const total=opts.reduce((t,a)=>t+D.items[a][2],0);
 return`<div class="card${ok?' ok':''}"><div class="ct">${plant?pic((D.items[Object.keys(n.used)[0]]||it)[1]):pic(it[1])}<b>${esc(label[0].toUpperCase()+label.slice(1))}</b></div>`
  +`<div class="cn"><span title="You have ${total}"><b>${have}</b> / ${n.q}</span>${ok?'<span class="pill ok">&#10003; enough</span>':`<span class="pill sh">need ${n.short}</span>`}</div><div class="pbar"><i style="width:${Math.round(100*have/n.q)}%"></i></div>`
  +(using&&opts.length>1?`<div class="d">using ${using}</div>`:'')
  +(!ok?`<div class="d">${sold.map(([w,p,x,z,l])=>`${esc(w)}${p?', '+esc(p):''} <a href="#" class="goto" data-x="${x}" data-z="${z}" data-l="${l}">on Map</a>`).join('<br>')}${sold.length&&fname?'<br>':''}${fname?`<a href="#" class="goto" data-r="${esc(JSON.stringify([[fname,n.short]]))}">find it on the Map</a>`:''}</div>`:'')+'</div>'}
function render(){
 document.querySelectorAll('#goal button').forEach(b=>{b.classList.toggle('on',b.dataset.v===goal);b.setAttribute('aria-pressed',String(b.dataset.v===goal))});
 $('ghelp').textContent=goal==='next'?'Each upgrade is checked on its own. The list at the bottom adds them up.':'Every star left, one at a time. The list at the bottom adds them up.';
 // how many next stars you can do one after another with what you have, cheapest first
 let stock=null,now=0,cooked=0;const todo=ROWS.map(r=>wants(r,'next')).sort((a,b)=>a.length-b.length);
 todo.forEach(w=>{const p=plan(w,stock);if(p.ok){now++;stock=p}});
 {let f=null;todo.forEach(w=>{const p=plan(w,f);if(!p.units.length){cooked++;f=p}})}
 const up=D.horses.filter(h=>!h.giant).length;
 $('stats').innerHTML=`<div class="stat"><b>${D.horses.length}</b><span>horses${up<D.horses.length?`, ${up} Malanya can upgrade`:''}</span></div>`
  +`<div class="stat${now?' go':''}"><b>${now} of ${ROWS.length}</b><span>next stars you can cook for right now, together</span></div>`
  +`<div class="stat${cooked?' go':''}"><b>${cooked}</b><span>already cooked and in your bag</span></div>`;
 $('horses').innerHTML=D.horses.length?D.horses.map(horse).join(''):'<div class="empty">No registered horses yet. Register one at a stable, save, and it shows up here.</div>';
 const rows=ROWS.filter(r=>PICK.has(r.id)),use=rows.length?rows:ROWS;
 if(!use.length){$('list').hidden=true;return}
 const p=plan(Object.entries(use.reduce((o,r)=>add(o,wants(r,goal)),{}))),N=Object.entries(p.need).sort((a,b)=>b[1].short-a[1].short||b[1].q-a[1].q);
 const sh=N.filter(([,n])=>n.short),cookN=p.units.length;
 const route=sh.map(([l,n])=>[l===PLANT?'Hyrule Herb':(n.s.opts.map(a=>D.items[a]).find(x=>x[4])||[])[0],n.short]).filter(x=>x[0]);
 $('list').innerHTML=`<div class="hh"><h2>Shopping list</h2><span class="d">${goal==='next'?'the next star':'every star to 5'} for ${rows.length?`the ${rows.length} upgrade${rows.length>1?'s':''} you picked`:'every upgrade above'}</span>${rows.length?'<button type="button" class="add" id="clear">clear picks</button>':''}</div>`
  +`<div class="d"><b style="color:var(--${sh.length?'short':'good'})">${sh.length?sh.length+' ingredient'+(sh.length>1?'s':'')+' short':'You have everything for this &#10003;'}</b> &middot; ${cookN} meal${cookN===1?'':'s'} to cook${route.length?` &middot; <a href="#" class="goto" data-r="${esc(JSON.stringify(route))}">route all ${route.length} short</a>`:''}</div>`
  +`<h3>Meals</h3><div class="grid">${Object.entries(p.meals).map(([m,r])=>{const c=r.units.filter(u=>u.ok).length+r.bag;return`<div class="card${c>=r.q?' ok':''}"><div class="ct">${pic(D.meals[m][1])}<b>${esc(D.meals[m][0])}</b></div><div class="cn"><span><b>${r.bag}</b> / ${r.q} in your bag</span>${r.bag>=r.q?'<span class="pill ok">&#10003; done</span>':c>=r.q?`<span class="pill cook">cook ${r.q-r.bag}</span>`:`<span class="pill sh">can cook ${c-r.bag} of ${r.q-r.bag}</span>`}</div><div class="d">${(D.cook[m]||[]).reduce((o,s)=>{const x=o.find(y=>y[0]===s.label);x?x[1]++:o.push([s.label,1]);return o},[]).map(([l,q])=>q>1?q+' '+(l===PLANT?'different vegetables or herbs':esc(l)):esc(l)).join(' + ')}</div></div>`}).join('')}</div>`
  +(N.length?`<h3>Ingredients</h3><div class="grid">${N.map(([l,n])=>need(l,n)).join('')}</div>`:'');
}
const save=()=>{localStorage.setItem('horses_goal',JSON.stringify(goal));localStorage.setItem('horses_pick',JSON.stringify([...PICK]))};
document.addEventListener('click',e=>{
 const g=e.target.closest('#goal button');if(g){goal=g.dataset.v;save();render();return}
 if(e.target.closest('#clear')){PICK.clear();save();render();return}
 const b=e.target.closest('button.add');if(b){PICK.has(b.dataset.id)?PICK.delete(b.dataset.id):PICK.add(b.dataset.id);save();render();[...document.querySelectorAll('button.add')].find(x=>x.dataset.id===b.dataset.id)?.focus();return}
 const a=e.target.closest('a.goto');if(!a)return;e.preventDefault();
 const t=a.dataset.r?{route:a.dataset.r}:{x:a.dataset.x,z:a.dataset.z,l:a.dataset.l};
 if(window.parent!==window)window.parent.postMessage({type:'zt-open',game:'totk',tab:'map',goto:t},'*');else location.href='totk-map.html#'+new URLSearchParams(t)});
render();
</script></body></html>
"""


if __name__ == '__main__':
    cfg = json.loads((HERE / 'config.json').read_text())
    if 'totk' not in cfg:
        raise SystemExit('TotK is not set up. Run setup.py.')
    p = build(Path(cfg['totk']))
    sav = Path(p.pop('save'))
    e = html.escape
    when = time.strftime('%b %d, %I:%M %p', time.localtime(sav.stat().st_mtime))
    sub = (f'Bring the horse god Malanya cooked meals and he raises a horse\'s stars, up to 5. A star needs every meal listed. '
           f'Meals from {e(p["src"])}, your save from {when}. Reviving a horse takes {p["revive"][1]} {e(p["revive"][0])}.')
    out = HERE / 'totk-horses.html'
    out.write_text(PAGE.replace('@SUB@', sub).replace('@DATA@', json.dumps(p).replace('</', '<\\/')), encoding='utf-8')
    print(f'{len(p["horses"])} horses, meals from {p["src"]}, {len(p["cook"])} of {len(p["meals"])} meals have a recipe\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
