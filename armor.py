"""TotK armor upgrade tracker: every armor piece you own, what its next Great Fairy upgrade costs, what you are short,
and the total shopping list (for your armor, or for every armor in the game). Reads your newest save.
usage: python -I armor.py [--no-open]   (game folder from config.json, written by setup.py)

Recipes come from the game's own EnhancementMaterialInfo table and upgrade chains from PouchActorInfo, read mod-first
(totk.ini [mods] order) exactly like fuse.py, so mods that change upgrade costs (The Second Quest) are respected.
Sets come from the game's PouchSort_ArmorSeries_* tags. Only reads; never changes the save or the game."""
import html, json, struct, sys, time, webbrowser
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from byml import parse  # noqa: E402
from fuse import Game, newest, read_save  # noqa: E402
from icons_tex import icons  # noqa: E402
from murmur import murmur3  # noqa: E402

SERIES = 'PouchSort_ArmorSeries_'
PARTS = {'Head': 'Head', 'Upper': 'Body', 'Lower': 'Legs'}
EFFECTS = {
    'SwimSpeedUp': 'Swim speed up', 'AttackUp': 'Attack up', 'QuietnessUp': 'Stealth up', 'ResistBurn': 'Flame guard',
    'AttackUpThunderstorm': 'Attack up in storms', 'MiasmaGuard': 'Gloom resistance', 'ClimbSpeedUp': 'Climb speed up',
    'DivingMobilityUp': 'Skydive mobility', 'ResistCold': 'Cold resistance', 'ResistHot': 'Heat resistance',
    'ResistElectric': 'Shock resistance', 'NotSlippy': 'Slip resistance', 'AttackUpHot': 'Attack up when hot',
    'AttackUpCold': 'Attack up when cold', 'DecreaseZonauEnergy': 'Zonai charge up', 'NightGlow': 'Glow in the dark',
    'LightEmission': 'Lights the way', 'RupeeGuard': 'Rupee padding', 'EnableUseSwordBeam': 'Sword beam',
    'SandMoveUp': 'Sand speed up', 'SnowMoveUp': 'Snow speed up', 'ResistFreeze': 'Freeze resistance',
    'ResitLightning': 'Lightning proof', 'ClimbSpeedUpOnlyHorizontaly': 'Sideways climb up',
    'MaskBokoblin': 'Bokoblin disguise', 'MaskHorablin': 'Horriblin disguise', 'MaskMoriblin': 'Moblin disguise',
    'MaskLizalfos': 'Lizalfos disguise', 'MaskLynel': 'Lynel disguise', 'MaskAll': 'Monster disguise',
}
SET_NAMES = {'Sage': 'Sage masks', 'NewHero': 'Champion / Memories', 'AncientHeroSoul': "Ancient Hero's Aspect",
             'Ancient': 'Divine Helms', 'EnemyMusk': 'Monster masks', 'None': 'Other', '?': 'Other',
             'Korok': 'Wild set', 'SkywardSword': 'Sky set', 'TwilightPrincess': 'Twilight set', 'WindWaker': 'Wind set',
             'OcarinaOfTime': 'Time set', 'Zelda1': 'Hero set', 'BlueOoT': 'Zora Tunic set', 'RedOoT': 'Goron Tunic set',
             'UnderGround': 'Depths set', 'Climb': "Climber's set", 'EarAcce': 'Earrings', 'HeadAcce': 'Circlets'}
actor_of = lambda path: path.split('/')[-1].split('.')[0]


def armor_tags(game):
    """actor -> its PouchSort_ArmorSeries_ suffix, from the Tag table's bit matrix (one bit per actor x tag)"""
    data, _ = game.file('RSDB/Tag.Product.143.rstbl.byml.zs')
    t = parse(data)
    paths, tags = t['PathList'], t['TagList']
    n = struct.unpack_from('<I', data, t['BitTable'])[0]
    bits = data[t['BitTable'] + 4: t['BitTable'] + 4 + n]
    want = [(j, tg[len(SERIES):]) for j, tg in enumerate(tags) if tg.startswith(SERIES)]
    out = {}
    for i in range(len(paths) // 3):
        a = paths[i * 3 + 1]
        if not a.startswith('Armor_'):
            continue
        for j, s in want:
            b = i * len(tags) + j
            if bits[b >> 3] >> (b & 7) & 1:
                out[a] = s
                break
    return out


def set_name(series, pieces):
    if series in SET_NAMES:
        return SET_NAMES[series]
    words = [pc.split() for pc in pieces if not pc.startswith('Armor_')]
    if len(words) > 1:
        pre = []
        for ws in zip(*words):
            if len(set(ws)) > 1:
                break
            pre.append(ws[0])
        suf = []
        for ws in zip(*[w[::-1] for w in words]):
            if len(set(ws)) > 1:
                break
            suf.insert(0, ws[0])
        while suf and suf[0] in ('of', 'the'):
            suf.pop(0)
        name = ' '.join(pre) or ' '.join(suf)
        if name:
            return name.strip() + ' set'
    if len(words) == 1:
        return ' '.join(words[0])
    return ''.join(' ' + c if c.isupper() else c for c in series).strip()


def rupees(sav):
    d = Path(sav).read_bytes()
    te, h = struct.unpack_from('<I', d, 8)[0], murmur3(b'PlayerStatus.CurrentRupee')
    for off in range(0x20, te, 8):
        k, v = struct.unpack_from('<II', d, off)
        if k == h:
            return v
    return None


def build(game, sav):
    pouch, pouch_src = game.table('PouchActorInfo')
    recipes, rec_src = game.table('EnhancementMaterialInfo')
    names, names_src = game.names()
    series = armor_tags(game)
    name = lambda a: names.get(a) or names.get(a.removesuffix('_B')) or f'{a} (no in-game name)'
    armor = {a: r for a, r in pouch.items() if a.startswith('Armor_') and 'ArmorRank' in r}
    nxt = {a: actor_of(r['ArmorNextRankActor']) for a, r in armor.items() if r.get('ArmorNextRankActor')}
    nxt = {a: b for a, b in nxt.items() if b in armor}  # the mod leaves one dangling link (Armor_022_Head -> _2)
    # hood-down copies (_B) have their own chain; don't let them hijack the normal one
    prev = {b: a for a, b in nxt.items() if a.endswith('_B') == b.endswith('_B')}

    def chain(a):
        """whole upgrade chain the piece belongs to, base first"""
        while a in prev:
            a = prev[a]
        out = [a]
        while out[-1] in nxt and nxt[out[-1]] not in out:
            out.append(nxt[out[-1]])
        return out

    def cost(a):
        r = recipes.get(f'Work/Actor/{a}.engine__actor__ActorParam.gyml')
        if not r:
            return None
        return {'items': [(actor_of(i['Actor']), i['Number']) for i in r.get('Items', [])], 'price': r.get('Price', 0)}

    s = read_save(sav)
    have = defaultdict(int)
    for a, c in s['materials']:
        have[a] += c
    # recipes can name the world copy of a material (Item_Plant_J, Animal_Fish_X) while the bag holds Item_PlantGet_J,
    # Item_FishGet_X: count the bag under both names. Lookup only, so nothing is counted twice.
    for world_a, bag_a in game.aliases().items():
        if bag_a in have and world_a not in have:
            have[world_a] = have[bag_a]
        elif world_a in have and bag_a not in have:
            have[bag_a] = have[world_a]
    owned_ids = [a for a in s_armor(sav) if a in armor]

    def piece(a, owned):
        ch = chain(a)
        pos = ch.index(a)
        steps = [cost(x) for x in ch[pos:-1]]
        part = next((v for k, v in PARTS.items() if f'_{k}' in a), '')
        r = armor[a]
        return {'id': a, 'name': name(a), 'part': part, 'owned': owned, 'stars': pos, 'max': len(ch) - 1,
                'def': r.get('EquipmentPerformance', 0), 'def_max': armor[ch[-1]].get('EquipmentPerformance', 0),
                'effect': EFFECTS.get(r.get('ArmorEffectType'), r.get('ArmorEffectType') or ''),
                'next': steps[0] if steps else None, 'rest': [st for st in steps if st],
                'series': series.get(a) or series.get(ch[0]) or '?', 'base': ch[0].removesuffix('_B'), 'chain': ch}

    owned = [piece(a, True) for a in owned_ids]
    owned_bases = {pc['base'] for pc in owned}
    # every piece in the game you don't have yet, upgradable or not (hood-down _B copies and dupes left out)
    missing = [piece(a, False) for a in armor if a not in prev and not a.endswith('_B')
               and a.removesuffix('_B') not in owned_bases]
    # alternate copies of the same piece (conversion targets, the mod's _2 versions) count as one piece
    seen = {(pc['name'], pc['part']) for pc in owned}
    uniq = []
    for pc in sorted(missing, key=lambda pc: -pc['max']):
        if (pc['name'], pc['part']) not in seen:
            seen.add((pc['name'], pc['part']))
            uniq.append(pc)
    missing = uniq
    # pieces with no in-game name that you don't own are unfinished leftovers in the game files (can't be obtained)
    missing = [pc for pc in missing if not pc['name'].endswith('(no in-game name)')]

    sets = defaultdict(list)
    for pc in owned + missing:
        sets[pc['series']].append(pc)
    out_sets = []
    for k, pcs in sets.items():
        order = {'Head': 0, 'Body': 1, 'Legs': 2}
        pcs.sort(key=lambda pc: (not pc['owned'], order.get(pc['part'], 3), pc['name']))
        out_sets.append({'key': k, 'name': set_name(k, sorted({pc['name'] for pc in pcs})), 'pieces': pcs})
    out_sets.sort(key=lambda st: (not any(pc['owned'] for pc in st['pieces']), st['name'].lower()))

    def total(pieces, steps):
        need, price = defaultdict(int), 0
        for pc in pieces:
            for st in steps(pc):
                price += st['price']
                for a, n in st['items']:
                    need[a] += n
        return need, price

    totals = {
        'next': total(owned, lambda pc: [pc['next']] if pc['next'] else []),
        'owned': total(owned, lambda pc: pc['rest']),
        'all': total(owned + missing, lambda pc: pc['rest']),
    }
    mats = {a for need, _ in totals.values() for a in need}

    def mat_name(a):
        """a recipe can name an item that doesn't exist (a typo in a mod): say so, with the closest real item"""
        if a in pouch or not name(a).endswith('(no in-game name)'):
            return name(a)
        import difflib
        near = difflib.get_close_matches(a, list(pouch), n=1, cutoff=0.8)
        guess = name(near[0]) if near and not name(near[0]).endswith(')') else a
        return f'{guess}? (the mod\'s recipe names an item that doesn\'t exist, so this upgrade may be impossible)'
    try:  # pictures from the game files (mod first); the page works without them
        pics = icons(game, [pc['id'] for pc in owned + missing] + [pc['base'] for pc in owned + missing] + list(mats))
    except Exception:  # noqa: BLE001
        pics = {}
    for pc in owned + missing:
        pc['icon'] = pics.get(pc['id']) or pics.get(pc['base'])
    return {'sets': out_sets, 'owned': owned, 'have': dict(have), 'totals': totals, 'rupees': rupees(sav), 'pics': pics,
            'mat_names': {a: mat_name(a) for a in mats | set(have)},
            'sources': {'recipes': rec_src, 'upgrade chains': pouch_src, 'names': names_src},
            'mods': [n for n, _ in game.mods]}


def s_armor(sav):
    d = Path(sav).read_bytes()
    te, h = struct.unpack_from('<I', d, 8)[0], murmur3(b'Pouch.Armor.Content.Name')
    for off in range(0x20, te, 8):
        k, v = struct.unpack_from('<II', d, off)
        if k == h:
            n = struct.unpack_from('<I', d, v)[0]
            return [x for x in (d[v + 4 + i * 64: v + 68 + i * 64].split(b'\0')[0].decode() for i in range(n)) if x]
    return []


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--short:#e7a07f;--accent:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:24px 28px 8px}h1{margin:0;font-size:24px}.sub{color:var(--dim);font-size:13px;margin-top:4px}
.stats{display:flex;gap:10px;flex-wrap:wrap;padding:6px 28px 4px}.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 14px}
.stat b{display:block;font-size:20px}.stat span{color:var(--dim);font-size:12px}
.stat.glow{border-color:#5fae67;background:#1c2b20;cursor:pointer;animation:glow 2.4s ease-in-out infinite}
.stat.glow b{color:var(--good)}.stat.glow span{color:#a9d8ad}
@keyframes glow{0%%,100%%{box-shadow:0 0 6px 1px rgba(123,196,127,.35)}50%%{box-shadow:0 0 16px 4px rgba(123,196,127,.7)}}
.tools{display:flex;gap:14px;align-items:center;flex-wrap:wrap;padding:10px 28px;position:sticky;top:0;background:var(--bg);z-index:2;border-bottom:1px solid var(--line)}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);padding:7px 10px;border-radius:6px;width:280px}
.seg{display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:6px 12px;cursor:pointer;font:inherit;font-size:14px}
.seg button.on{background:#2f3a40;color:var(--text)}.seg button.none{opacity:.45}
section{margin:14px 28px;background:var(--card);border:1px solid var(--line);border-radius:8px}
section>h2{margin:0;padding:12px 14px;font-size:16px;cursor:pointer;display:flex;justify-content:space-between;gap:12px}
section>h2 .sr{color:var(--dim);font-weight:normal;font-size:14px;white-space:nowrap;align-self:center}.setrow{display:flex;gap:12px;align-items:center;min-width:0}.spics{display:flex;gap:4px;flex:none}.spics img{width:40px;height:40px;border-radius:6px;background:#161a1d}.spics img.dim{opacity:.4}.sn{font-size:16px;font-weight:700;color:var(--accent)}.sd{display:block;color:var(--dim);font-weight:normal;font-size:13px;margin-top:3px}.sd b.stars{font-weight:normal;color:var(--gold)}.sd b.stars i{font-style:normal;color:#3a4348}section.set:not(.closed) .sd,section.set:not(.closed) .spics{display:none}body.hide-noup section.noup{display:none}section.closed .body{display:none}
.body{padding:0 14px 12px;overflow-x:auto}.note{color:var(--dim);font-size:13px;margin:0 0 8px}
table{border-collapse:collapse;width:100%%;font-size:14px}th{text-align:left;color:var(--dim);font-weight:normal;font-size:12px;padding:4px 8px;border-bottom:1px solid var(--line)}
td{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}
.n{font-weight:600}.d{color:var(--dim);font-size:12px}.ok{color:var(--good)}.sh{color:var(--short)}.num{text-align:right;white-space:nowrap}
.stars{color:var(--gold);letter-spacing:1px;white-space:nowrap}.stars i{color:#3a4348;font-style:normal}
.m{display:inline-block;border-radius:4px;padding:1px 6px;margin:1px 3px 2px 0;font-size:12px;background:#283036;white-space:nowrap}
.m.ok{background:#1f3324}.m.sh{background:#3a2a22}
td>.m{display:flex;align-items:center;width:fit-content;margin:0 0 3px}td>.m:last-child{margin-bottom:0}.rp{display:block;margin-top:1px}
.m .c{margin-left:8px;font-variant-numeric:tabular-nums;opacity:.9}
img.mi{width:18px;height:18px;vertical-align:-4px;margin-right:4px}img.li{width:26px;height:26px;vertical-align:-8px;margin-right:8px}
.pc{display:flex;gap:10px;align-items:center}.pi{width:44px;height:44px;flex:none;border-radius:6px;background:#161a1d}
.badge{display:inline-block;font-size:11px;border-radius:4px;padding:0 6px;margin-left:6px;vertical-align:1px}
.badge.ready{background:#1f3324;color:var(--good)}.badge.maxed{background:#33301f;color:var(--gold)}.badge.no{background:#283036;color:var(--dim)}
section.hide-next .c-next,section.hide-max .c-max{display:none}.setcols{display:flex;justify-content:flex-end;gap:6px;align-items:center;margin:0 0 6px}.setcols .seg button{padding:3px 10px;font-size:12px}tr.missing td{opacity:.55}tr.tot td{border-top:1px solid #3a4348;border-bottom:0;background:#191d20;padding-top:9px}table.fixed{table-layout:fixed}.setbar{display:inline-block;width:70px;height:5px;background:var(--line);border-radius:3px;vertical-align:middle;margin-left:6px;overflow:hidden}
.setbar b{display:block;height:100%%;background:var(--gold)}
tr.tier td{background:#16191b;padding:10px 12px;border-bottom:0}section.hide-tiers tr.tier{display:none}
.tgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.tc{display:flex;flex-direction:column;align-items:flex-start;gap:3px;padding:8px 10px;background:#1b2024;border-radius:6px;min-width:0}
.tc.all{background:#20262a;box-shadow:inset 0 0 0 1px #3a4348}.tc .th{width:100%%;padding-bottom:6px;margin-bottom:3px;border-bottom:1px solid #2c3438}
.tc .th .n{color:var(--gold)}.tc.next{box-shadow:inset 0 0 0 1px #2f4a36}.tc .th i{font-style:normal;letter-spacing:1px}.tc>.m{margin:0}

body[data-show=owned] tr.missing,body[data-show=ready] tr.notready{display:none}
body[data-show=owned] section.noowned,body[data-show=ready] section.noready,section.nomatch{display:none}
button:focus-visible,section>h2:focus-visible,input:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
@media (prefers-reduced-motion:reduce){.stat.glow{animation:none}}
.num,.stat b,.card .cn,.sr{font-variant-numeric:tabular-nums}
</style></head><body>
<header><h1>%(title)s</h1><div class="sub">%(sub)s</div></header>
<div class="stats">%(stats)s</div>
<div class="tools"><input type="search" id="q" placeholder="Search a set, piece or material">
<span class="d">Show</span><div class="seg" id="show"><button data-v="owned">My armor</button><button data-v="ready">Ready now</button><button data-v="all">Every set</button></div>
<div class="seg" id="noup"><button>Hide sets with nothing to upgrade</button></div>
</div>
%(sections)s
<script>
const q=document.getElementById('q');
// search filters the set cards by set name, piece names and effects; it doesn't open them or touch the shopping list
q.placeholder='Search sets, pieces or effects';
q.oninput=()=>{const words=q.value.toLowerCase().split(' ').filter(Boolean);
 document.querySelectorAll('section.set').forEach(s=>{const hay=s.dataset.search||'';s.classList.toggle('nomatch',!words.every(w=>hay.includes(w)))})};
// remember which sections you opened or closed (kept across refreshes)
const OPEN=JSON.parse(localStorage.getItem('armorOpen')||'{}');const title=h=>(h.querySelector('.sn')||h.firstChild).textContent.trim();
document.querySelectorAll('section>h2').forEach(h=>{const k=title(h),sec=h.parentElement;if(k in OPEN)sec.classList.toggle('closed',!OPEN[k]);
 h.tabIndex=0;h.setAttribute('role','button');const sync=()=>h.setAttribute('aria-expanded',String(!sec.classList.contains('closed')));sync();
 const flip=()=>{const c=sec.classList.toggle('closed');OPEN[k]=!c;localStorage.setItem('armorOpen',JSON.stringify(OPEN));sync()};
 h.onclick=flip;h.onkeydown=e=>{if((e.key==='Enter'||e.key===' ')&&e.target===h){e.preventDefault();flip()}}});
document.querySelectorAll('button').forEach(b=>b.type='button');
new MutationObserver(ms=>ms.forEach(m=>{const b=m.target;if(b.tagName==='BUTTON')b.setAttribute('aria-pressed',String(b.classList.contains('on')))}))
 .observe(document.body,{subtree:true,attributes:true,attributeFilter:['class']});
function seg(id,key,def){const el=document.getElementById(id);const set=v=>{document.body.dataset[key]=v;localStorage.setItem('armor_'+key,v);
 el.querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.dataset.v===v))};
 el.querySelectorAll('button').forEach(b=>b.onclick=()=>set(b.dataset.v));set(localStorage.getItem('armor_'+key)||def)}
seg('show','show','owned');
// shopping list, worked out live: mode (next / my armor to max / everything to max / a run of star tiers) and an optional pick
const SB=[...document.querySelectorAll('#scope button')],TB=[...document.querySelectorAll('#tiers button')];
const PK='armor_pick_'+document.title,PICK=new Set(JSON.parse(localStorage.getItem(PK)||'[]'));
// materials picked for a route (+ route on a card); the amount is always what you're still short
const RK='armor_rpick_'+document.title,RP=new Set(JSON.parse(localStorage.getItem(RK)||'[]'));
document.addEventListener('click',e=>{const b=e.target.closest('button.rp,a.rpclear');if(!b)return;e.preventDefault();
 if(b.classList.contains('rpclear'))RP.clear();else if(RP.has(b.dataset.m))RP.delete(b.dataset.m);else RP.add(b.dataset.m);
 localStorage.setItem(RK,JSON.stringify([...RP]));render()});
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function pool(v){const p=SHOP.pieces;if(PICK.size)return p.filter(x=>PICK.has(x.id));return v==='all'?p:p.filter(x=>x.own)}
function steps(x,v){if(v==='next')return x.steps.slice(0,1);if(v[0]==='r')return x.steps.filter(s=>s.s>=+v[1]&&s.s<=+v[2]);return x.steps}
function render(){const v=document.body.dataset.scope;if(!v)return;const ps=pool(v),need={};let price=0;
 ps.forEach(x=>steps(x,v).forEach(s=>{price+=s.p;s.i.forEach(([m,n])=>need[m]=(need[m]||0)+n)}));
 const have=m=>SHOP.mats[m]?SHOP.mats[m][1]:0,rows=Object.entries(need).sort((a,b)=>(have(a[0])>=a[1])-(have(b[0])>=b[1])||(b[1]-have(b[0]))-(a[1]-have(a[0]))||SHOP.mats[a[0]][0].localeCompare(SHOP.mats[b[0]][0]));
 const row=(nm,h,n,cls)=>{const ok=h!=null&&h>=n,pct=ok?100:n?Math.round(100*(h||0)/n):0;
  return `<div class="card ${ok?'okrow':'shrow'} ${cls||''}"><div class="ct">${nm}</div>`+
   `<div class="cn"><span><b>${h==null?'?':h}</b> / ${n}</span>`+(ok?'<span class="pill ok">&#10003; enough</span>':`<span class="pill sh">need ${n-(h||0)}</span>`)+'</div>'+
   `<div class="pbar"><b class="${ok?'ok':'sh'}" style="width:${pct}%%"></b></div></div>`};
 const what=v==='next'?'do the next upgrade of':v==='owned'||v==='all'?'max':(v[1]===v[2]?`do the ${v[1]}&#9733; upgrade of`:`do the ${v[1]}&#9733; through ${v[2]}&#9733; upgrades of`);
 const whom=PICK.size?`the ${ps.length} piece${ps.length===1?'':'s'} you picked`:v==='all'?'every upgradable piece in the game (yours plus the ones you haven\u2019t found)':'every piece you own';
 document.getElementById('listdesc').innerHTML=`Everything needed to ${what} ${whom}.`;let h='';
 const short=rows.filter(([m,n])=>have(m)<n).length;
 if(price)h+=row('<span class="rupee">&#9670;</span><span>Rupees</span>',SHOP.rupees,price,'money');
 if(rows.length&&!short)h+='<div class="note allset">You have everything for this. &#10003;</div>';
 h+=rows.map(([m,n])=>{const [nm,,ic]=SHOP.mats[m];return row((ic?`<img src="${ic}" alt="">`:'')+`<span title="${esc(nm)}">${esc(nm)}</span><a href="#" class="where" data-r="${esc(JSON.stringify([[nm,Math.max(1,n-have(m))]]))}" title="Make the best farming route for it on the Map">where?</a>`+(have(m)<n?`<button type="button" class="rp${RP.has(m)?' on':''}" data-m="${esc(m)}" aria-pressed="${RP.has(m)}" title="${RP.has(m)?'Take it off the route':'Add it to a route with other picks'}">${RP.has(m)?'&#10003; on route':'+ route'}</button>`:''),have(m),n)}).join('');
 const picked=rows.filter(([m,n])=>RP.has(m)&&have(m)<n);
 if(!rows.length&&!price)h+='<div class="note d">Nothing here: '+(ps.length?'these pieces are already past this.':'no pieces match.')+'</div>';
 document.getElementById('listbody').innerHTML=h;
 document.getElementById('listsum').innerHTML=`<b class="${short?'lsh':'lok'}">${short} short</b> &middot; ${rows.length-short} covered`+(price?` &middot; ${price} rupees`:'')+(PICK.size?` &middot; ${ps.length} picked`:'')
  +(short?` &middot; <a href="#" class="routeshort" title="Make a route on the Map that gathers everything you're short of" data-r="${esc(JSON.stringify(rows.filter(([m,n])=>have(m)<n).map(([m,n])=>[SHOP.mats[m][0],n-have(m)])))}">route all ${short} short</a>`:'')
  +(picked.length?` &middot; <a href="#" class="routeshort" title="Make the best route on the Map for the materials you picked, as many as you're short" data-r="${esc(JSON.stringify(picked.map(([m,n])=>[SHOP.mats[m][0],n-have(m)])))}">route the ${picked.length} marked</a> <a href="#" class="rpclear" title="Unmark them all">clear</a>`:'');
 // star buttons with nothing in them for this pick are dimmed
 TB.forEach(b=>{const n=+b.dataset.n;b.classList.toggle('none',!pool('owned').some(x=>x.steps.some(s=>s.s===n)))});
 chips()}
function setScope(v){if(!/^(next|owned|all|r[1-9][1-9])$/.test(v))v='next';document.body.dataset.scope=v;localStorage.setItem('armor_scope',v);
 SB.forEach(b=>b.classList.toggle('on',b.dataset.v===v));const r=v[0]==='r'?[+v[1],+v[2]]:null;
 TB.forEach(b=>{const n=+b.dataset.n;b.classList.toggle('on',!!r&&n>=r[0]&&n<=r[1])});render()}
SB.forEach(b=>b.onclick=()=>setScope(b.dataset.v));
TB.forEach(b=>b.onclick=()=>{const n=+b.dataset.n,v=document.body.dataset.scope;let a=n,z=n;
 if(v[0]==='r'){a=+v[1];z=+v[2];
  if(n<a)a=n;else if(n>z)z=n;          // outside the run: grow it to reach n (fills any gap)
  else if(a===z){setScope('next');return}
  else if(n===a)a++;else if(n===z)z--; // an end: drop it
  else z=n}                            // inside: cut back to n
 setScope('r'+a+z)});
// picking happens on the sets themselves: "+ shopping list" on a set card, "+ list" on a piece row
const SETS={};SHOP.pieces.forEach(x=>(SETS[x.set]=SETS[x.set]||[]).push(x));
function savePick(){localStorage.setItem(PK,JSON.stringify([...PICK]));document.body.classList.toggle('haspick',PICK.size>0);
 document.querySelectorAll('.setadd').forEach(b=>{const ids=b.dataset.ids.split(',').filter(Boolean),all=ids.length&&ids.every(i=>PICK.has(i)),some=ids.some(i=>PICK.has(i));
  b.classList.toggle('on',!!all);b.textContent=all?'\u2713 in shopping list':some?'+ rest of set':'+ shopping list';b.closest('section').classList.toggle('picked',some)});
 document.querySelectorAll('.pcadd').forEach(b=>{const on=PICK.has(b.dataset.id);b.classList.toggle('on',on);b.textContent=on?'\u2713 list':'+ list'});render()}
document.getElementById('pclear').onclick=()=>{PICK.clear();savePick()};
document.querySelectorAll('.setadd').forEach(b=>b.onclick=e=>{e.stopPropagation();const ids=b.dataset.ids.split(',').filter(Boolean),on=ids.every(i=>PICK.has(i));
 ids.forEach(i=>on?PICK.delete(i):PICK.add(i));savePick()});
document.querySelectorAll('.pcadd').forEach(b=>b.onclick=e=>{e.stopPropagation();const i=b.dataset.id;PICK.has(i)?PICK.delete(i):PICK.add(i);savePick()});
// what's picked, as chips above the list (click one to drop it)
function chips(){const el=document.getElementById('pchips');if(!PICK.size){el.innerHTML='';return}
 el.innerHTML=Object.entries(SETS).map(([n,ps])=>{const p=ps.filter(x=>PICK.has(x.id));if(!p.length)return'';
  return p.length===ps.length?`<span data-ids="${p.map(x=>esc(x.id)).join(',')}" title="remove">${esc(n)} &times;</span>`:
   p.map(x=>`<span data-ids="${esc(x.id)}" title="remove">${esc(x.n)} &times;</span>`).join('')}).join('')}
document.getElementById('pchips').onclick=e=>{const ids=e.target.dataset&&e.target.dataset.ids;if(ids){ids.split(',').forEach(i=>PICK.delete(i));savePick()}};
setScope(localStorage.getItem('armor_scope')||'next');savePick();
{const b=document.querySelector('#showok button');if(b){const set=on=>{document.body.classList.toggle('show-ok',on);b.classList.toggle('on',on);localStorage.setItem('armor_showok',on?'1':'0')};
 set(localStorage.getItem('armor_showok')==='1');b.onclick=e=>{e.stopPropagation();set(!document.body.classList.contains('show-ok'))}}}
{const b=document.querySelector('#noup button'),set=on=>{document.body.classList.toggle('hide-noup',on);b.classList.toggle('on',on);localStorage.setItem('armor_hideNoup',on?'1':'0')};
 set(localStorage.getItem('armor_hideNoup')==='1');b.onclick=()=>set(!document.body.classList.contains('hide-noup'))}
const g=document.querySelector('.stat.glow');if(g)g.onclick=()=>document.querySelector('#show button[data-v=ready]').click();
// column buttons per set (Next upgrade, To max, Set totals), remembered per set across refreshes
const COLS=JSON.parse(localStorage.getItem('armorCols')||'{}');
function fitTiers(s){const v=['next','max'].filter(c=>!s.classList.contains('hide-'+c)).length;  // the totals panel spans the columns showing
 s.querySelectorAll('tr.tier').forEach(r=>{r.cells[0].colSpan=3+v})}
// the Set totals tab each set is on, remembered per game and set (a star tier you've since finished has no tab: that set shows Next upgrade)
const TK='armor_totals_'+document.title,TOT=JSON.parse(localStorage.getItem(TK)||'{}');
document.querySelectorAll('.ttabs').forEach(tb=>{const k=title(tb.closest('section').querySelector('h2')),bs=[...tb.querySelectorAll('button')];
 const show=b=>{bs.forEach(x=>x.classList.toggle('on',x===b));tb.closest('.totals').querySelectorAll('.tpane').forEach(p=>p.hidden=p.dataset.t!==b.dataset.t)};
 const was=bs.find(b=>b.dataset.t===TOT[k]);if(was)show(was);
 bs.forEach(b=>b.onclick=()=>{show(b);TOT[k]=b.dataset.t;localStorage.setItem(TK,JSON.stringify(TOT))})});
document.querySelectorAll('section.set').forEach(s=>{const k=title(s.querySelector('h2')),st=COLS[k]||{};
 s.querySelectorAll('.setcols button').forEach(b=>{const c=b.dataset.c,set=on=>{s.classList.toggle('hide-'+c,!on);b.classList.toggle('on',on)};
  set(st[c]!==false);b.onclick=()=>{const on=s.classList.contains('hide-'+c);set(on);(COLS[k]=COLS[k]||{})[c]=on;
   localStorage.setItem('armorCols',JSON.stringify(COLS));fitTiers(s)}});fitTiers(s)});
</script></body></html>
"""

e = html.escape


def stars(n, mx):
    if not mx:
        return '<span class="d">no upgrades</span>'
    return f'<span class="stars">{"&#9733;" * n}<i>{"&#9733;" * (mx - n)}</i></span>'


def build_page(p, sav):
    have, mname, pics = p['have'], p['mat_names'], p['pics']
    gtag = 'botw' if str(p.get('title', '')).startswith('BotW') else 'totk'
    # where to get the pieces you don't have: shops and chests from the game files, else Zelda Wiki
    try:
        import armor_where
        wsrc = armor_where.sources(gtag, {pc['id']: pc.get('chain') or [pc['id']] for st in p['sets'] for pc in st['pieces'] if not pc['owned']})
    except Exception:  # noqa: BLE001
        wsrc = {}

    def where_html(pc):
        import links
        out = []
        for s in wsrc.get(pc['id'], []):
            at = f' data-x="{s["x"]:.1f}" data-z="{s["z"]:.1f}" data-l="{s["l"]}"' if s['x'] is not None else ''
            go = f' <a href="#" class="goto"{at}>on Map</a>' if at else ''
            if s['t'] == 'shop':
                txt = f'Sold by {e(s["who"])}' + (f' in {e(s["place"])}' if s['place'] else '') + (f' &middot; {s["price"]}' if s['price'] else '') + (' (mostly pieces you&#39;ve had before)' if s['who'] == 'Granté' else '')
            elif s['t'] == 'chest':
                txt = 'In a chest' + (f' near {e(s["place"])}' if s['place'] else '')
            else:
                txt = 'Lying' + (f' near {e(s["place"])}' if s['place'] else ' out in the world')
            out.append(f'<div>{txt}{go}</div>')
        if not out:
            out.append(f'<div>Not in a shop or overworld chest (shrine, quest or DLC): <a target="_blank" href="{e(links.wiki(pc["name"]))}">how to get it</a></div>')
        return '<div class="wh">' + ''.join(out) + '</div>'
    img = lambda a, cls='': f'<img class="{cls}" src="{pics[a]}" alt="" loading="lazy">' if a and a in pics else ''

    def chip(a, n):
        h = have.get(a, 0)
        cls = 'ok' if h >= n else 'sh'
        return f'<span class="m {cls}">{img(a, "mi")}{e(mname.get(a, a))}<span class="c">{h}/{n}</span></span>'

    def chips(items):
        """materials you're short on first (orange), then the ones you have enough of (green), each by name"""
        return ''.join(chip(a, n) for a, n in sorted(items, key=lambda x: (have.get(x[0], 0) >= x[1], mname.get(x[0], x[0]))))

    def can(st):
        return st and all(have.get(a, 0) >= n for a, n in st['items'])

    rupees_have = p['rupees'] if p['rupees'] is not None else float('inf')

    def affordable(steps):
        """can all these upgrades be done together with what's in the bag (materials and rupees shared)?"""
        need, price = {}, 0
        for st in steps:
            price += st['price']
            for a, n in st['items']:
                need[a] = need.get(a, 0) + n
        return price <= rupees_have and all(have.get(a, 0) >= n for a, n in need.items())

    def together(pieces):
        """how many of these pieces' next upgrades you can actually do at once (exact for a set's few pieces)"""
        from itertools import combinations
        steps = [pc['next'] for pc in pieces if can(pc['next'])]
        for k in range(len(steps), 0, -1):
            if any(affordable(c) for c in combinations(steps, k)):
                return k, len(steps)
        return 0, len(steps)

    def together_all(pieces):
        """across all your armor: cheapest upgrades first, keep each one that still fits (a good, honest count)"""
        steps = sorted((pc['next'] for pc in pieces if can(pc['next'])),
                       key=lambda st: (sum(n for _, n in st['items']), st['price']))
        chosen = []
        for st in steps:
            if affordable(chosen + [st]):
                chosen.append(st)
        return len(chosen), len(steps)

    sections = []
    # shopping list, one tbody per scope
    labels = {'next': 'the next upgrade of every piece you own', 'owned': 'maxing every piece you own',
              'all': 'maxing every upgradable piece in the game (yours plus the ones you haven\'t found)'}
    # shopping list: built live in the page from every upgradable piece's remaining upgrades, so it can follow a
    # mode (next / to max / star tiers) and an optional pick of sets or pieces
    pieces, mats = [], set()
    for st in p['sets']:
        for pc in st['pieces']:
            if not pc['max']:
                continue
            steps = []
            for i, st_ in enumerate(pc['rest']):
                steps.append({'s': pc['stars'] + 1 + i, 'p': st_['price'], 'i': [[m, n] for m, n in st_['items']]})
                mats.update(m for m, _ in st_['items'])
            pieces.append({'id': pc['id'], 'n': pc['name'], 'pt': pc['part'], 'set': st['name'], 'own': pc['owned'],
                           'st': pc['stars'], 'mx': pc['max'], 'ic': pc.get('icon') or '', 'steps': steps})
    top = max((x['s'] for pc in pieces for x in pc['steps']), default=0)
    # don't sell: everything still needed to max the armor you own (saved for the Recipes tab too)
    keep = {}
    for pc in pieces:
        if pc['own']:
            for st_ in pc['steps']:
                for m, n in st_['i']:
                    keep[m] = keep.get(m, 0) + n
    gtag = 'botw' if str(p.get('title', '')).startswith('BotW') else 'totk'
    try:
        (HERE / f'keep-{gtag}.json').write_text(json.dumps({m: [mname.get(m, m), n, have.get(m, 0)] for m, n in keep.items()}), encoding='utf-8')
    except OSError:
        pass
    try:  # how complete each set is, for "closest to done" on the Stats page
        (HERE / f'sets-{gtag}.json').write_text(json.dumps([[st['name'], sum(pc['owned'] for pc in st['pieces']), len(st['pieces']),
                                                            [pc['name'] for pc in st['pieces'] if not pc['owned']]] for st in p['sets']]), encoding='utf-8')
    except OSError:
        pass
    krows = sorted(keep.items(), key=lambda x: (have.get(x[0], 0) <= x[1], mname.get(x[0], x[0])))
    keepsec = ('<section class="list keep"><h2>Don\'t sell <span class="sr">' + f'{len(keep)} materials still needed to max the armor you own</span></h2>'
               '<div class="body"><div class="d">Keep at least this many. Anything over is spare and fine to sell or cook. '
               'Quest items aren\'t listed: the game doesn\'t keep them in one table.</div><div class="kgrid">'
               + ''.join(f'<div class="kc{" spare" if have.get(m, 0) > n else ""}">{img(m, "ki")}<span class="kn">{e(mname.get(m, m))}</span>'
                         f'<span class="kq">keep <b>{n}</b>' + (f' &middot; spare {have.get(m, 0) - n}' if have.get(m, 0) > n else f' &middot; have {have.get(m, 0)}') + '</span></div>'
                         for m, n in krows)
               + '</div></div></section>') if keep else ''
    data = {'pieces': pieces, 'rupees': p['rupees'],
            'mats': {m: [mname.get(m, m), have.get(m, 0), pics.get(m, '')] for m in mats}}
    tierbtns = ('<span class="d">or stars</span><div class="seg" id="tiers">'
                + ''.join(f'<button data-n="{n}">{n}&#9733;</button>' for n in range(1, top + 1)) + '</div>') if top else ''
    css = ('section.list .listbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:0 0 10px}'
           'section.list .listbar .grow{flex:1}section.list table{table-layout:fixed}'
           '.kgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:6px;margin-top:8px}.kc{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:0 8px;background:#1b2024;border:1px solid var(--line);border-left:3px solid var(--short);border-radius:7px;padding:5px 8px}'
           '.wh{font-size:12px;color:#b9c3c8;margin-top:3px}.wh a{color:var(--gold);text-decoration:none}.wh a:hover{text-decoration:underline}.kc.spare{border-left-color:var(--good)}.kc .ki{width:26px;height:26px;grid-row:span 2}.kc .kn{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.kc .kq{font-size:12px;color:var(--dim)}.kc .kq b{color:var(--text)}'
           'section.list td{vertical-align:middle}section.list tr.desc td{padding:2px 8px 8px;border-bottom:1px solid var(--line)}'
           '.pbar{height:7px;background:#283036;border-radius:4px;overflow:hidden}.pbar b{display:block;height:100%}'
           '.pbar b.sh{background:var(--short)}.pbar b.ok{background:var(--good)}'
           '.pill{display:inline-block;min-width:74px;text-align:center;border-radius:10px;padding:1px 10px;font-size:12px}'
           '.pill.sh{background:#3a2a22;color:var(--short)}.pill.ok{background:#1f3324;color:var(--good)}'
           '#listdesc{margin:0 0 8px}.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}'
           '.card{background:#1b2024;border:1px solid var(--line);border-left:3px solid var(--short);border-radius:8px;padding:8px 10px;display:flex;flex-direction:column;gap:6px;min-width:0}'
           '#listsum a.routeshort{color:var(--gold);text-decoration:none}#listsum a.routeshort:hover{text-decoration:underline}'
           '#listsum a.rpclear{color:var(--dim);font-size:12px}.card .rp{flex:none;margin-left:6px;background:#2a3237;border:1px solid var(--line);color:var(--dim);border-radius:10px;font:inherit;font-size:11px;padding:1px 8px;cursor:pointer}'
           '.card .rp:hover{color:var(--text)}.card .rp.on{background:#3a3220;border-color:#7a6a34;color:var(--gold)}'
           '.card a.where{margin-left:auto;flex:none;font-size:11px;font-weight:normal;color:var(--gold);text-decoration:none;opacity:.8}.card a.where:hover{opacity:1;text-decoration:underline}.mc a.where{font-size:11px;color:var(--gold);text-decoration:none;opacity:.8}.mc a.where:hover{opacity:1;text-decoration:underline}'
           '.card .ct{display:flex;align-items:center;gap:8px;font-weight:600;min-width:0}.card .ct span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}'
           '.card .ct img,.card .ct .rupee{width:30px;height:30px;flex:none}.card .cn{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:var(--dim)}'
           '.card .cn b{color:var(--text);font-size:15px}.card.okrow{border-left-color:var(--good);opacity:.65}.card.okrow:not(.money){display:none}body.show-ok .card.okrow{display:flex}'
           '.card.money{background:#1d2226}.rupee{display:inline-flex;align-items:center;justify-content:center;color:var(--good);font-size:18px}'
           '.cards .note{grid-column:1/-1;padding:10px 4px}.cards .note.allset{color:var(--good)}'
           'section.list>h2 .sr b{font-weight:600}section.list>h2 .sr b.lsh{color:var(--short)}section.list>h2 .sr b.lok{color:var(--good)}'
           '.setgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:10px;margin:14px 28px}'
           '.setgrid>section{margin:0}.setgrid>section:not(.closed){grid-column:1/-1}'
           '.setgrid>section.closed>h2{flex-direction:column;gap:8px;height:100%;box-sizing:border-box}'
           '.setgrid>section.closed>h2 .sr{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:auto}'
           '.setgrid>section.picked{box-shadow:inset 0 0 0 1px var(--gold)}.sd .sp{display:block;line-height:1.5}'
           '.shead{display:flex;align-items:baseline;gap:6px}.shead .badge{vertical-align:baseline;position:relative;top:-1px}.setgrid>section.ring{border:2px solid transparent;background:linear-gradient(var(--card),var(--card)) padding-box,conic-gradient(from 0deg,var(--ringc,#b8963d) var(--p),#2c3338 0) border-box}.setgrid>section.ring.readyset{--ringc:#5fae67}.setgrid>section.ring.full{box-shadow:0 0 12px rgba(123,196,127,.22)}.fillpct{font-size:12px;color:var(--dim)}.readyset .fillpct{color:var(--good)}.totals{margin:12px 0 4px;border-top:1px solid var(--line);padding-top:10px}.thead{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px}.thead .ttabs{margin-left:auto}.ttabs button{padding:4px 11px;font-size:13px}.tsum{font-size:13px;color:var(--dim);margin-bottom:8px}.tsum b.lsh{color:var(--short)}.tsum b.lok{color:var(--good)}.mgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:6px}.mc{display:grid;grid-template-columns:auto 1fr auto auto;align-items:center;gap:2px 8px;background:#1b2024;border:1px solid var(--line);border-left:3px solid var(--short);border-radius:7px;padding:5px 8px}.mc.ok{border-left-color:var(--good);opacity:.7}.mc .mn{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.mc .mq{font-size:12px;color:var(--dim)}.mc .mq b{color:var(--text)}.mc .mb{grid-column:1/-1;height:4px;background:#283036;border-radius:2px;overflow:hidden}.mc .mb b{display:block;height:100%;background:var(--short)}.mc.ok .mb b{background:var(--good)}.tpane[hidden]{display:none}.setgrid>section.closed .setrow{align-items:flex-start}.setgrid>section.closed .sd{margin-top:0}'
           '.setadd,.pcadd{background:#232a2e;border:1px solid var(--line);color:var(--dim);border-radius:10px;padding:1px 9px;font:inherit;font-size:12px;cursor:pointer;margin-left:auto}'
           '.pcadd{margin-left:8px}.setadd.on,.pcadd.on{background:#33301f;border-color:var(--gold);color:var(--gold)}'
           '#pclearwrap{display:none}body.haspick #pclearwrap{display:flex}'
           '.chips2{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px}.chips2 span{background:#2f3a40;border-radius:10px;padding:2px 10px;font-size:12px;cursor:pointer}'
           '.chips2 span:hover{background:#3a2a22}.setadd.on{background:#2f3a40;color:var(--text)}')
    shop = (f'<style>{css}</style>' + keepsec + '<section class="list"><h2>Shopping list <span class="sr" id="listsum"></span></h2>'
            '<div class="body"><div class="listbar"><span class="d">For</span><div class="seg" id="scope">'
            '<button data-v="next">Next upgrade</button><button data-v="owned">Max my armor</button><button data-v="all">Max everything</button></div>'
            + tierbtns +
            '<div class="seg" id="pclearwrap"><button id="pclear">Clear pick</button></div>'
            '<span class="grow"></span><div class="seg" id="showok"><button>Show what you already have</button></div></div>'
            '<div class="chips2" id="pchips"></div>'
            '<div class="d" id="listdesc"></div><div class="cards" id="listbody"></div></div></section>'
            '<script>const SHOP=' + json.dumps(data).replace('</', '<\\/') + ';'
            f'window.ZTGAME={json.dumps("botw" if str(p.get("title", "")).startswith("BotW") else "totk")};'
            # "where?" on a material: ask the app to search the Map for it (where it grows, and who drops it)
            "document.addEventListener('click',ev=>{const a=ev.target.closest('a.where,a.routeshort,a.goto');if(!a)return;ev.preventDefault();ev.stopPropagation();"
            "const g=a.dataset.r?{route:a.dataset.r}:a.dataset.q?{q:a.dataset.q}:{x:a.dataset.x,z:a.dataset.z,l:a.dataset.l};if(window.parent!==window)window.parent.postMessage({type:'zt-open',game:ZTGAME,tab:'map',goto:g},'*');"
            "else location.href=ZTGAME+'-map.html#'+new URLSearchParams(g)});"
            '</script>')  # goes last, after the sets

    for st in p['sets']:
        pcs = st['pieces']
        own = [pc for pc in pcs if pc['owned']]
        rows, ready_any = [], False
        for pc in pcs:
            ready = pc['owned'] and can(pc['next'])
            ready_any |= bool(ready)
            if not pc['max']:
                badge, nxt = '<span class="badge no">can\'t upgrade</span>', '<span class="d">&mdash;</span>'
            elif not pc['next']:
                badge, nxt = '<span class="badge maxed">maxed</span>', '<span class="d">&mdash;</span>'
            else:
                badge = '<span class="badge ready">ready</span>' if ready else ''
                nxt = chips(pc['next']['items'])
                if pc['next']['price']:
                    nxt += f'<span class="d rp">{pc["next"]["price"]} rupees</span>'
                if pc['next'].get('fairy'):  # BotW: the nth star needs n Great Fairies freed
                    f = pc['next']['fairy']
                    nxt += f'<span class="d rp">needs {f} Great Fair{"y" if f == 1 else "ies"} freed</span>'
            if not pc['owned']:
                badge = '<span class="badge no">not found yet</span>'
            cls = ('' if pc['owned'] else 'missing') + ('' if ready else ' notready')
            eff = f' &middot; {e(pc["effect"])}' if pc['effect'] else ''
            pic = f'<img class="pi" src="{pc["icon"]}" alt="" loading="lazy">' if pc.get('icon') else '<span class="pi"></span>'
            add = f'<button class="pcadd" data-id="{e(pc["id"])}" title="add this piece to the shopping list">+ list</button>' if pc['max'] else ''
            rows.append(f'<tr class="{cls.strip()}"><td><div class="pc">{pic}<div><span class="n">{e(pc["name"])}</span>{badge}{add}'
                        f'<div class="d">{e(pc["part"])}{eff}</div>' + ('' if pc['owned'] else where_html(pc)) + '</div></div></td>'
                        f'<td>{stars(pc["stars"], pc["max"])}</td>'
                        f'<td class="num">{pc["def"]}<span class="d"> / {pc["def_max"]}</span></td>'
                        f'<td class="c-next">{nxt}</td></tr>')
        # set total: what the next upgrade of every piece you own in this set adds up to (and everything to max)
        ups = [pc for pc in own if pc['next']]
        foot = ''
        if ups:
            nxt_sum, max_sum, price, max_price = defaultdict(int), defaultdict(int), 0, 0
            for pc in ups:
                price += pc['next']['price']
                for a, n in pc['next']['items']:
                    nxt_sum[a] += n
                for s2 in pc['rest']:
                    max_price += s2['price']
                    for a, n in s2['items']:
                        max_sum[a] += n
            rp = lambda n: f'<span class="d rp">{n} rupees</span>' if n else ''
            # the same totals split by star tier: everything that takes your pieces to 1 star, to 2 stars, ... then all of it
            tiers = defaultdict(lambda: {'need': defaultdict(int), 'price': 0, 'pieces': [], 'fairy': 0})
            for pc in ups:
                for i, s2 in enumerate(pc['rest']):
                    t = tiers[pc['stars'] + 1 + i]
                    t['price'] += s2['price']
                    t['pieces'].append(pc['name'])
                    t['fairy'] = max(t['fairy'], s2.get('fairy') or 0)
                    for a, n in s2['items']:
                        t['need'][a] += n
            # set totals: one panel with tabs (next upgrade, each star tier, to max); one material grid at a time
            def mcards(need, tp, note=''):
                rows_ = sorted(need.items(), key=lambda x: (have.get(x[0], 0) >= x[1], -(x[1] - have.get(x[0], 0)), mname.get(x[0], x[0])))
                short = sum(1 for a, n in rows_ if have.get(a, 0) < n)
                cards = []
                for a, n in rows_:
                    h = have.get(a, 0)
                    ok = h >= n
                    cards.append(f'<div class="mc{" ok" if ok else ""}">{img(a, "mi")}<span class="mn" title="{e(mname.get(a, a))}">{e(mname.get(a, a))}</span>'
                                 f'<span class="mq"><b>{h}</b>/{n}</span><a href="#" class="where" data-r="{e(json.dumps([[mname.get(a, a), max(1, n - h) if not ok else n]]))}" title="Make the best farming route for it on the Map">where?</a><i class="mb"><b style="width:{100 if ok else round(100 * h / n) if n else 0}%"></b></i></div>')
                r_ = p['rupees']
                head = (f'<div class="tsum"><b class="{"lsh" if short else "lok"}">{"all covered" if not short else f"{short} short"}</b>'
                        f' &middot; {len(rows_) - short} covered' + (f' &middot; {tp} rupees' + ('' if r_ is None or r_ >= tp else ' (not enough)') if tp else '')
                        + (f' &middot; {note}' if note else '') + '</div>')
                return head + f'<div class="mgrid">{"".join(cards)}</div>'
            tabs = [('next', 'Next upgrade', nxt_sum, price, '')]
            for star in sorted(tiers):
                t = tiers[star]
                note = e(', '.join(sorted(set(t['pieces']))))
                if t['fairy']:
                    note += f' &middot; needs {t["fairy"]} Great Fair{"y" if t["fairy"] == 1 else "ies"} freed'
                tabs.append((f's{star}', f'{star}&#9733;', t['need'], t['price'], note))
            tabs.append(('max', 'To max', max_sum, max_price, ''))
            btns = ''.join(f'<button type="button" data-t="{k}"{" class=on" if k == "next" else ""}>{label}</button>' for k, label, *_ in tabs)
            panes_ = ''.join(f'<div class="tpane" data-t="{k}"{"" if k == "next" else " hidden"}>{mcards(need, tp, note)}</div>' for k, label, need, tp, note in tabs)
            foot = (f'<div class="totals"><div class="thead"><b>Set totals</b><span class="d">for the {len(ups)} piece{"s" if len(ups) > 1 else ""} you own</span>'
                    f'<div class="seg ttabs" role="tablist">{btns}</div></div>{panes_}</div>')
        total_stars = sum(pc['max'] for pc in pcs) or 1
        done_stars = sum(pc['stars'] for pc in own)
        pct = round(100 * done_stars / total_stars)
        upgradable = any(pc['max'] for pc in pcs)
        cls = ('set closed' + ('' if own else ' noowned') + ('' if ready_any else ' noready') + (' readyset' if any(can(pc['next']) for pc in own) else '')
               + (' noup' if own and not any(pc['next'] for pc in own) else ''))  # nothing left to upgrade on what you own
        # collapsed header: the pieces' pictures and a one-line summary
        shown = own or pcs
        pics = ''.join(f'<img src="{pc["icon"]}" alt="" loading="lazy" class="{"" if pc["owned"] else "dim"}">'
                       for pc in shown[:4] if pc.get('icon'))
        bits = []
        for pc in sorted(own, key=lambda pc: {'Head': 0, 'Body': 1, 'Legs': 2}.get(pc['part'], 3)):
            st_ = (' <b class="stars">' + '&#9733;' * pc['stars'] + '<i>' + '&#9733;' * (pc['max'] - pc['stars']) + '</i></b>'
                   if pc['max'] else ' (can\'t upgrade)')
            bits.append(f'{e(pc["part"] or pc["name"])}{st_}')
        nready, nsolo = together(own)  # shared materials: three pieces that each need the same 9 Octo Balloons aren't 3 ready
        # one line per piece you own; the effect stays in the open view (each piece's row)
        summary = ''.join(f'<span class="sp">{b}</span>' for b in bits) if bits else 'none owned yet'
        tags = ''
        if nready:
            tags += (f'<span class="badge ready">{nready} ready</span>' if nready == nsolo else
                     f'<span class="badge ready" title="{nsolo} pieces each have enough on their own, but they share materials: '
                     f'you can do {nready} at once">{nready} of {nsolo} ready</span>')
        elif any(pc['max'] for pc in own) and not any(pc['next'] for pc in own):
            tags += '<span class="badge maxed">maxed</span>'
        elif own and not any(pc['max'] for pc in own):
            tags += '<span class="badge no">can\'t upgrade</span>'
        ids = ','.join(pc['id'] for pc in pcs if pc['max'])
        addset = f'<button class="setadd" data-ids="{e(ids)}">+ shopping list</button>' if ids else ''
        terms = ' '.join([st['name']] + [pc['name'] for pc in pcs] + [pc['effect'] for pc in pcs if pc['effect']]).lower()
        ring = ''
        fill = 0
        if ups:
            tot = sum(nxt_sum.values())
            got = sum(min(have.get(a, 0), n) for a, n in nxt_sum.items())
            fill = 100 if not tot else round(100 * got / tot)
            ring = (f' style="--p:{fill}%" data-fill="{fill}" title="You have {fill}% of the materials for this set\'s next upgrades"')
            cls += ' ring' + (' full' if fill >= 100 else '')
        sections.append(f'<section class="{cls}" data-search="{e(terms)}"{ring}><h2><span class="shead"><span class="sn">{e(st["name"])}</span>{tags}</span>'
                        f'<span class="setrow"><span class="spics">{pics}</span><span class="sd">{summary}</span></span>'
                        f'<span class="sr">{len(own)}/{len(pcs)} pieces &middot; '
                        f'{done_stars}/{total_stars} stars<i class="setbar"><b style="width:{pct}%"></b></i>'
                        + (f'<span class="fillpct">{fill}% of next</span>' if ups else '') + f'{addset}</span></h2>'
                        '<div class="body"><table class="fixed"><thead><tr><th style="width:30%">Piece</th><th style="width:10%">Stars</th><th class="num" style="width:9%">Defense</th>'
                        '<th class="c-next">Next upgrade (have/need)</th></tr></thead><tbody>'
                        + ''.join(rows) + '</tbody></table>' + foot + '</div></section>')

    owned = p['owned']
    ready, ready_solo = together_all(owned)  # upgrades you can do together, not each one on its own
    maxed = sum(1 for pc in owned if pc['max'] and not pc['next'])
    glow = lambda k, v: (' glow" title="You can do ' + str(ready) + ' upgrades together with what you have'
                         + (f' ({ready_solo} pieces each have enough on their own, but some share materials)' if ready_solo != ready else '')
                         + '. Visit a Great Fairy. Click to show only those.') if k == 'ready to upgrade' and v else ''
    stats = ''.join(f'<div class="stat{glow(k, v)}"><b>{v}</b><span>{k}</span></div>' for k, v in (
        ('pieces owned', len(owned)), ('ready to upgrade', ready), ('maxed', maxed),
        ('rupees', p['rupees'] if p['rupees'] is not None else '?')))
    mods = ', '.join(p['mods']) or 'none'
    src = ', '.join(f'{k} from {v}' for k, v in p['sources'].items())
    when = time.strftime('%Y-%m-%d %H:%M', time.localtime(Path(sav).stat().st_mtime))
    note = p.get('note', 'Each star also needs its Great Fairy freed (one fairy per star).')
    sub = (f'Mods: {e(mods)} &middot; {e(src)} &middot; {e(Path(sav).parent.name)} saved {when}. '
           f'{note} "Ready" checks each piece on its own, so two ready pieces can need the same materials.')
    return PAGE % {'title': p.get('title', 'TotK armor upgrades'), 'sub': sub, 'stats': stats,
                   'sections': '<div class="setgrid">' + '\n'.join(sections) + '</div>' + shop}


if __name__ == '__main__':
    cfg = json.loads((HERE / 'config.json').read_text())
    if 'totk' not in cfg:
        raise SystemExit('TotK is not set up. Run setup.py.')
    folder = Path(cfg['totk'])
    sav = newest(folder)
    p = build(Game(folder), sav)
    out = HERE / 'totk-armor.html'
    out.write_text(build_page(p, sav), encoding='utf-8')
    ready = sum(1 for pc in p['owned'] if pc['next'] and all(p['have'].get(a, 0) >= n for a, n in pc['next']['items']))
    print(f'Read {sav}\nMods: {", ".join(p["mods"]) or "none"}\n{len(p["owned"])} pieces owned, {ready} could be upgraded on their own (the page counts what you can do together), '
          f'{len(p["sets"])} sets\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
