"""TotK fuse planner: your weapons, bows and fuse materials (from your newest save), ranked by attack.
usage: python -I fuse.py [totk] [--no-open]   (game folder from config.json, written by setup.py)

Stats come from the game's own tables (PouchActorInfo for weapons, AttachmentActorInfo for fuse materials).
Mods are respected: each table and the item names are read from the first enabled mod (totk.ini [mods] order)
that has the file, else from the base game. Only reads; never changes the save or the game."""
import configparser, html, json, struct, sys, time, webbrowser
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from botw_inv import sarc, msbt  # noqa: E402
from byml import parse  # noqa: E402
from murmur import murmur3  # noqa: E402
from totk_inv import romfs_reader, save as material_pouch  # noqa: E402

# save arrays found by layout (their field names aren't known); same slot order as Pouch.<X>.Content.Name
WEAPON_FUSE = 0x80707cad
SHIELD_FUSE = 0xc95833d9
CAPSULE_COUNT = 0x60d16ab0  # Zonai capsule counts (Pouch.SpecialParts)

EFFECTS = {  # AttachmentAdditionalSubType -> label shown on the page (unlisted tags are not shown)
    'ChemicalAttackFire': 'fire', 'ChemicalAttackIce': 'ice', 'ChemicalAttackElectric': 'shock',
    'ChemicalExplosionFire': 'fire burst', 'ChemicalExplosionIce': 'ice burst',
    'ChemicalExplosionElectric': 'shock burst', 'ChemicalExplosionWater': 'water burst',
    'ChemicalExplosionBomb': 'explodes', 'ChemicalExplosionLight': 'light burst',
    'ChemicalFireInf': 'fire', 'ChemicalIceInf': 'ice', 'ChemicalElectricInf': 'shock',
    'Miasma': 'gloom', 'WaterDamageUp': '2x when wet', 'WaterDamageUpElement': '2x when wet',
    'ShatterWeapon': 'shatters rock', 'ShatterWeaponLv2': 'shatters rock+', 'ShatterWeaponLv3': 'shatters rock++',
    'Homing': 'homing', 'Fan': 'wind', 'ConfuseEffect': 'confuses', 'LifeHeal': 'heals',
    'Beehive': 'bees', 'RushDamageUp': 'flurry rush up', 'StealthAttackUp': 'sneakstrike up',
    'FinishBlowUp': 'finisher up', 'LongThrow': 'long throw', 'TreeCutter': 'cuts trees',
    'AtExpandSmall': 'longer reach', 'AtExpandLarge': 'longer reach+', 'AtExpandExLarge': 'longer reach++',
    'ExpandShockWave': 'shockwave', 'Cold': 'cold resist', 'Warm': 'heat resist',
    'GuardJustEnhance': 'perfect guard up', 'GuardEnhance': 'guard up', 'ShieldCounter': 'counter',
    'Spring': 'spring', 'RocketBooster': 'rocket', 'BalloonFloat': 'floats', 'Torch': 'torch',
}


# sort modes: (weapon, attack) -> score. Balance = attack x durability left = damage it can still deal before breaking.
SCORES = {
    'dmg': lambda w, atk: (atk, w['life']),
    'dur': lambda w, atk: (w['life'], atk),
    'bal': lambda w, atk: (atk * w['life'], atk),
}
MODES = (('dmg', 'Damage'), ('dur', 'Durability'), ('bal', 'Balance'))


class Game:
    """Reads files the way the game does with mods: first enabled mod that has the file, else the base romfs."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.read, self.unz, self.files = romfs_reader(self.folder / 'romfs')
        self.mods = self._mods()

    def _mods(self):
        ini = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=None)
        p = self.folder / 'totk.ini'
        if p.exists():
            ini.read_string(p.read_text(encoding='utf-8', errors='replace'))
        sec = ini['mods'] if ini.has_section('mods') else {}
        root = Path(sec.get('mods_dir', '').strip() or self.folder / 'mods')
        split = lambda s: [x.strip() for x in (s or '').split('|') if x.strip()]
        order, off = split(sec.get('mods_order')), set(split(sec.get('mods_disabled')))
        if root.is_dir():
            order += sorted(d.name for d in root.iterdir() if d.is_dir() and d.name not in order)
        return [(n, root / n / 'romfs') for n in order if n not in off and (root / n / 'romfs').is_dir()]

    def file(self, path):
        for name, romfs in self.mods:
            p = romfs / path
            if p.exists():
                return self.unz(p.read_bytes()), name
        return self.unz(self.read(path)), 'base game'

    def table(self, name):
        data, src = self.file(f'RSDB/{name}.Product.143.rstbl.byml.zs')
        return {r['__RowId']: r for r in parse(data)}, src

    def names(self):
        path = next(p for p in self.files if p.startswith('Mals/USen.Product'))
        data, src = self.file(path)
        out = {}
        for p, d in sarc(data).items():
            if p.endswith('.msbt') and 'Actor' in p:
                for label, text in msbt(d).items():
                    if label.endswith('_Name'):
                        out.setdefault(label[:-5], text)
        # some items carry their name under the world version of the actor (ActorInfo.ActorName),
        # e.g. Item_Plant_O (bag) is named as Item_PlantGet_O "Swift Violet"
        for a, other in self.aliases().items():
            if a not in out and other in out:
                out[a] = out[other]
        return out, src

    def aliases(self):
        """bag actor -> its ActorInfo.ActorName when that differs (names and icons may live under either)"""
        if not hasattr(self, '_aliases'):
            info, _ = self.table('ActorInfo')
            self._aliases = {}
            for rid, r in info.items():
                a = rid.split('/')[-1].split('.')[0]
                if r.get('ActorName') and r['ActorName'] != a:
                    self._aliases[a] = r['ActorName']
        return self._aliases


def read_save(sav):
    d = Path(sav).read_bytes()
    te = struct.unpack_from('<I', d, 8)[0]
    by = {}
    cur = None
    for off in range(0x20, te, 8):
        h, v = struct.unpack_from('<II', d, off)
        if h == 0:
            cur = v
            continue
        by[h] = (cur, v)

    def at(key):
        h = murmur3(key.encode()) if isinstance(key, str) else key
        return by[h][1] if h in by else None

    def strs(key):
        off = at(key)
        if off is None:
            return []
        n = struct.unpack_from('<I', d, off)[0]
        return [d[off + 4 + i * 64: off + 4 + (i + 1) * 64].split(b'\0')[0].decode() for i in range(n)]

    def ints(key):
        off = at(key)
        if off is None:
            return []
        n = struct.unpack_from('<I', d, off)[0]
        return [struct.unpack_from('<i', d, off + 4 + i * 4)[0] for i in range(n)]

    def pouch(kind, fuse_key=None):
        names, life = strs(f'Pouch.{kind}.Content.Name'), ints(f'Pouch.{kind}.Content.Life')
        fuses = strs(fuse_key) if fuse_key else []
        return [{'id': n, 'life': life[i] if i < len(life) else None, 'fuse': fuses[i] if i < len(fuses) else ''}
                for i, n in enumerate(names) if n]

    parts = strs('Pouch.SpecialParts.Content.Name')
    counts = ints('Pouch.SpecialParts.Content.Value') or ints(CAPSULE_COUNT)
    capsules = [(n, counts[i] if i < len(counts) else 1) for i, n in enumerate(parts) if n]
    materials, _, _ = material_pouch(sav)
    return {'weapons': pouch('Weapon', WEAPON_FUSE), 'bows': pouch('Bow'), 'shields': pouch('Shield', SHIELD_FUSE),
            'materials': materials, 'capsules': capsules}


def tags(row):
    seen = []
    for t in (row.get('AttachmentAdditionalSubType') or '').split(','):
        e = EFFECTS.get(t)
        if e and e not in seen:
            seen.append(e)
    return seen


def plan(game, sav):
    att, att_src = game.table('AttachmentActorInfo')
    pouch, pouch_src = game.table('PouchActorInfo')
    actor, _ = game.table('GameActorInfo')
    names, names_src = game.names()
    s = read_save(sav)
    def name(a):
        if names.get(a):
            return names[a]
        common = att.get(a, {}).get('AttachmentCommonName')  # unnamed world objects (rocks, planks...)
        return common.replace('_', ' ').lower().capitalize() if common else a
    # a capsule in the bag fuses as its device: device row says PushToPouchSpecialParts = Work/Actor/<capsule>...
    capsule_device = {}
    for rid, r in att.items():
        p = r.get('PushToPouchSpecialParts')
        if p:
            capsule_device[p.split('/')[-1].split('.')[0]] = rid

    # everything in the bag that can be fused onto a weapon, with how many you have
    owned = {}

    def add(actor, count, kind):
        row_id = capsule_device.get(actor, actor)
        r = att.get(row_id)
        if not r or 'AttachmentAdditionalDamage' not in r or count <= 0:
            return
        o = owned.setdefault(row_id, {'id': row_id, 'bag': actor, 'name': name(actor), 'count': 0, 'kind': kind,
                                      'power': r['AttachmentAdditionalDamage'], 'arrow': r.get('AttachmentMulValueArrow'),
                                      'zonai': 'Zonau' in (r.get('AttachmentAdditionalSubType') or ''),
                                      'tags': tags(r)})
        o['count'] += count

    for a, c in s['materials']:
        add(a, c, 'material')
    for a, c in s['capsules']:
        add(a, c, 'zonai device')
    for w in s['weapons']:
        add(w['id'], 1, 'spare weapon')
    for w in s['shields']:
        add(w['id'], 1, 'spare shield')
    mats = sorted(owned.values(), key=lambda m: (-m['power'], m['name']))

    weapons = []
    for slot, w in enumerate(s['weapons']):
        p = pouch.get(w['id'], {})
        base = p.get('EquipmentPerformance', 0)
        mul = p.get('AttachMulAttackValue', 1.0) or 1.0
        zon = p.get('AttachAddAttackValueWithZonau', 0) or 0

        def total(row_id, power, zonai):
            return round(base + power * mul + (zon if zonai else 0))

        cur = None
        if w['fuse']:
            r = att.get(w['fuse'], {})
            pw = r.get('AttachmentAdditionalDamage', 0)
            cur = {'name': name(w['fuse']), 'total': total(w['fuse'], pw, 'Zonau' in (r.get('AttachmentAdditionalSubType') or '')),
                   'tags': tags(r)}
        options = []
        for m in mats:
            if m['kind'] == 'spare weapon' and m['id'] == w['id'] and m['count'] <= 1:
                continue  # can't fuse a weapon onto itself
            options.append({'m': m, 'total': total(m['id'], m['power'], m['zonai'])})
        options.sort(key=lambda o: (-o['total'], o['m']['kind'] != 'material', o['m']['name']))
        weapons.append({'slot': slot, 'id': w['id'], 'name': name(w['id']), 'type': p.get('WeaponType', ''),
                        'base': base, 'mul': mul, 'zon': zon, 'life': max(w['life'] or 0, 0),
                        'max': actor.get(w['id'], {}).get('MaxLife') or 0, 'cur': cur, 'options': options[:5],
                        'all': options, 'recharges': 'Weapon_Sword_070' in w['id']})

    # fuse plans: hand out bag materials (not spare weapons/shields), one per weapon, in the order of each sort mode
    def make_plan(score):
        left = {m['id']: m['count'] for m in mats if m['kind'] in ('material', 'zonai device')}
        todo, fused = {w['slot']: w for w in weapons}, []
        while todo:
            best = None
            for w in todo.values():
                now = w['cur']['total'] if w['cur'] else w['base']
                o = next((o for o in w['all'] if left.get(o['m']['id'], 0) > 0), None)
                if o and o['total'] > now and (best is None or score(w, o['total']) > score(best[0], best[1]['total'])):
                    best = (w, o, now)
            if not best:
                break
            w, o, now = best
            left[o['m']['id']] -= 1
            fused.append({'w': w, 'o': o, 'now': now})
            del todo[w['slot']]
        return fused

    plans = {k: make_plan(f) for k, f in SCORES.items()}

    bows = []
    for b in s['bows']:
        p = pouch.get(b['id'], {})
        bows.append({'id': b['id'], 'name': name(b['id']), 'base': p.get('EquipmentPerformance', 0), 'shots': p.get('BowShotNum', 1),
                     'life': max(b['life'] or 0, 0), 'max': actor.get(b['id'], {}).get('MaxLife') or 0})
    arrow_mats = [m for m in mats if m['kind'] == 'material' and m['arrow']]
    try:  # pictures from the game files (mod first); the page works without them
        from icons_tex import icons
        PICS.update(icons(game, [w['id'] for w in s['weapons']] + [b['id'] for b in s['bows']] + [m['bag'] for m in mats]))
    except Exception:  # noqa: BLE001
        pass
    return {'weapons': weapons, 'plans': plans, 'bows': bows, 'mats': mats, 'arrow_mats': arrow_mats,
            'sources': {'weapon stats': pouch_src, 'fuse stats': att_src, 'names': names_src},
            'mods': [n for n, _ in game.mods]}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>TotK fuse planner</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:24px 28px 8px}h1{margin:0;font-size:24px}.sub{color:var(--dim);font-size:13px;margin-top:4px}
.tools{display:flex;gap:14px;align-items:center;padding:10px 28px;position:sticky;top:0;background:var(--bg);z-index:2;border-bottom:1px solid var(--line)}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);padding:7px 10px;border-radius:6px;width:280px}
section{margin:14px 28px;background:var(--card);border:1px solid var(--line);border-radius:8px}
section>h2{margin:0;padding:12px 14px;font-size:16px;cursor:pointer;display:flex;justify-content:space-between}
section>h2 span{color:var(--dim);font-weight:normal;font-size:14px}section.closed .body{display:none}
.body{padding:0 14px 12px;overflow-x:auto}.note{color:var(--dim);font-size:13px;margin:0 0 8px}
table{border-collapse:collapse;width:100%%;font-size:14px}th{text-align:left;color:var(--dim);font-weight:normal;font-size:12px;padding:4px 8px;border-bottom:1px solid var(--line)}
td{padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}
.n{font-weight:600}.d{color:var(--dim);font-size:12px}.atk{color:var(--gold);font-weight:600}.up{color:var(--good);font-size:12px}
.t{display:inline-block;background:#283036;border-radius:4px;padding:0 5px;margin:1px 2px 0 0;font-size:11px;color:var(--dim)}
.alt{color:var(--dim);font-size:12px}
img.mi{width:22px;height:22px;vertical-align:-6px;margin-right:5px}img.wi{width:28px;height:28px;vertical-align:-9px;margin-right:8px}
.pc{display:flex;gap:10px;align-items:center}img.pi{width:44px;height:44px;flex:none;border-radius:6px;background:#161a1d}
.seg{display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:6px 12px;cursor:pointer;font:inherit;font-size:14px}
.seg button.on{background:#2f3a40;color:var(--text)}
.dur{white-space:nowrap}.dur i{display:inline-block;width:48px;height:5px;background:var(--line);border-radius:3px;margin-left:6px;vertical-align:middle;overflow:hidden}
.dur i b{display:block;height:100%%;background:var(--good)}.dur.low i b{background:#d9774b}.dur.low{color:#e7a07f}
body[data-mode=dmg] .m-dur,body[data-mode=dmg] .m-bal,body[data-mode=dur] .m-dmg,body[data-mode=dur] .m-bal,body[data-mode=bal] .m-dmg,body[data-mode=bal] .m-dur{display:none}
</style></head><body>
<header><h1>TotK fuse planner</h1><div class="sub">%(sub)s</div></header>
<div class="tools"><input type="search" id="q" placeholder="Search (weapon, material, effect)">
<span class="d">Sort by</span><div class="seg">%(modes)s</div><span class="d" id="mhelp"></span></div>
%(sections)s
<script>
const q=document.getElementById('q');
q.oninput=()=>{const t=q.value.toLowerCase();document.querySelectorAll('tbody tr').forEach(r=>{r.style.display=(!t||r.textContent.toLowerCase().includes(t))?'':'none'});
 if(t)document.querySelectorAll('section').forEach(s=>s.classList.remove('closed'))};
// remember which sections you opened or closed (kept across refreshes)
const OPEN=JSON.parse(localStorage.getItem('fuseOpen')||'{}');const title=h=>h.firstChild.textContent.trim();
document.querySelectorAll('section>h2').forEach(h=>{const k=title(h);if(k in OPEN)h.parentElement.classList.toggle('closed',!OPEN[k]);
 h.onclick=()=>{const c=h.parentElement.classList.toggle('closed');OPEN[k]=!c;localStorage.setItem('fuseOpen',JSON.stringify(OPEN))}});
const help={dmg:'Hardest hitting first',dur:'Most durability left first',bal:'Attack x durability left: most total damage before it breaks'};
function mode(m){document.body.dataset.mode=m;localStorage.setItem('fuseMode',m);document.getElementById('mhelp').textContent=help[m];
 document.querySelectorAll('.seg button').forEach(b=>b.classList.toggle('on',b.dataset.m===m))}
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>mode(b.dataset.m));
mode(localStorage.getItem('fuseMode')||'dmg');
</script></body></html>
"""

e = html.escape
PICS = {}  # actor -> icon-cache/<actor>.png (filled by plan)
pic = lambda a, cls='mi': f'<img class="{cls}" src="{PICS[a]}" alt="" loading="lazy">' if a in PICS else ''
TYPES = {'SmallSword': 'one-handed', 'LargeSword': 'two-handed', 'Spear': 'spear'}


def chips(ts):
    return ''.join(f'<span class="t">{e(t)}</span>' for t in ts)


def section(title, count, body, note='', closed=False):
    n = f'<p class="note">{note}</p>' if note else ''
    return (f'<section{" class=closed" if closed else ""}><h2>{e(title)} <span>{count}</span></h2>'
            f'<div class="body">{n}{body}</div></section>')


def mat_cell(m):
    return (f'{pic(m["bag"])}<span class="n">{e(m["name"])}</span> <span class="d">x{m["count"]}'
            f'{" &middot; " + e(m["kind"]) if m["kind"] != "material" else ""}</span> {chips(m["tags"])}')


def dur(life, mx, recharges=False):
    if not mx:
        return f'<span class="dur">{life}</span>'
    pct = max(0, min(100, round(100 * life / mx)))
    low = ' low' if pct <= 33 else ''
    note = ' <span class="d">recharges</span>' if recharges else ''
    return f'<span class="dur{low}">{life}/{mx}<i><b style="width:{pct}%"></b></i></span>{note}'


def by_mode(items, attack, cell):
    """one tbody per sort mode (the page shows the chosen one)"""
    return ''.join(f'<tbody class="m-{k}">' + ''.join(cell(x) for x in sorted(items, key=lambda x: SCORES[k](*attack(x)), reverse=True))
                   + '</tbody>' for k in SCORES)


def render(p, sav):
    out = []
    # 1. best per weapon
    rows = []
    best_atk = lambda w: w['options'][0]['total'] if w['options'] else w['base']
    for w in p['weapons']:
        extra = []
        if w['mul'] != 1:
            extra.append(f'fuse x{w["mul"]:g}')
        if w['zon']:
            extra.append(f'+{w["zon"]} with Zonai')
        info = f'{TYPES.get(w["type"], w["type"])} &middot; base {w["base"]}' + ''.join(f' &middot; {x}' for x in extra)
        cur = w['cur']
        now_total = cur['total'] if cur else w['base']
        now = (f'<span class="atk">{now_total}</span> <span class="d">with {e(cur["name"])}</span> {chips(cur["tags"])}'
               if cur else f'<span class="atk">{now_total}</span> <span class="d">nothing fused</span>')
        if w['options']:
            b = w['options'][0]
            gain = b['total'] - now_total
            g = f' <span class="up">+{gain} vs now</span>' if gain > 0 else (' <span class="d">(what you have is as good)</span>' if gain == 0 else '')
            best = f'<span class="atk">{b["total"]}</span> {mat_cell(b["m"])}{g}'
            alts = ' &middot; '.join(f'{o["total"]} {e(o["m"]["name"])}' for o in w['options'][1:4])
            if alts:
                best += f'<div class="alt">next: {alts}</div>'
        else:
            best = '<span class="d">nothing in your bag can fuse</span>'
        w['row'] = (f'<tr><td><div class="pc">{pic(w["id"], "pi")}<div><span class="n">{e(w["name"])}</span><div class="d">{info}</div></div></div></td>'
                    f'<td>{dur(w["life"], w["max"], w["recharges"])}</td><td>{now}</td><td>{best}</td></tr>')
        rows.append(w)
    out.append(section('Best fuse for each weapon', len(rows),
                       '<table><thead><tr><th>Weapon</th><th>Durability</th><th>Now</th><th>Best you can make (attack, material)</th></tr></thead>'
                       + by_mode(rows, lambda w: (w, best_atk(w)), lambda w: w['row']) + '</table>',
                       'Attack = weapon base + material fuse power (x the weapon\'s fuse multiplier, + its Zonai bonus with '
                       'Zonai parts). Not counted: weapon bonuses like Attack Up, armor set bonuses, the 2x from being wet, '
                       'and extra elemental damage. One item is used up per fuse.'))

    # 1b. fuse plan
    cell = lambda f: (f'<tr><td>{pic(f["w"]["id"], "wi")}<span class="n">{e(f["w"]["name"])}</span></td><td>{dur(f["w"]["life"], f["w"]["max"], f["w"]["recharges"])}</td>'
                      f'<td>{mat_cell(f["o"]["m"])}</td>'
                      f'<td><span class="atk">{f["o"]["total"]}</span> <span class="up">+{f["o"]["total"] - f["now"]}</span></td></tr>')
    tb = ''.join(f'<tbody class="m-{k}">' + ''.join(cell(f) for f in pl) + '</tbody>' for k, pl in p['plans'].items())
    out.insert(0, section('Fuse plan (shares out what you have)', len(p['plans']['dmg']),
                          '<table><thead><tr><th>Weapon</th><th>Durability</th><th>Fuse this</th><th>Attack (gain vs now)</th></tr></thead>'
                          + tb + '</table>',
                          'The table below shows the best pick for every weapon on its own, so the same rare item can show up '
                          'many times. This plan only uses what is in your bag, one item per weapon, never more than you own. '
                          'The sort switch decides who gets the best items first: Damage gives them to the hardest hitters, '
                          'Durability to the sturdiest weapons, Balance to the ones that will deal the most before breaking. Spare weapons and shields are left out so you keep them. '
                          'Weapons that already have something as good fused are skipped.'))

    # 2. strongest combos overall
    combos = [(o['total'], w, o) for w in p['weapons'] for o in w['options']]
    cell = lambda c: (f'<tr><td class="atk">{c[0]}</td><td>{pic(c[1]["id"], "wi")}<span class="n">{e(c[1]["name"])}</span></td>'
                      f'<td>{dur(c[1]["life"], c[1]["max"], c[1]["recharges"])}</td><td>{mat_cell(c[2]["m"])}</td></tr>')
    tb = ''.join(f'<tbody class="m-{k}">' + ''.join(cell(c) for c in sorted(combos, key=lambda c: f(c[1], c[0]), reverse=True)[:20])
                 + '</tbody>' for k, f in SCORES.items())
    out.append(section('Top combos you can make right now', 20,
                       '<table><thead><tr><th>Attack</th><th>Weapon</th><th>Durability</th><th>Fuse</th></tr></thead>' + tb + '</table>'))

    # 3. arrows
    def bow_row(b):
        shots = f' x {b["shots"]} arrows' if b['shots'] > 1 else ''
        return (f'<tr><td>{pic(b["id"], "wi")}<span class="n">{e(b["name"])}</span></td><td>{dur(b["life"], b["max"])}</td>'
                f'<td class="atk">{b["base"]}{shots}</td><td class="atk">{b["base"] * 2}{shots}</td></tr>')
    brows = p['bows']
    doubles = [m for m in p['arrow_mats'] if m['arrow'] and m['arrow'] > 1]
    effect = [m for m in p['arrow_mats'] if m['tags']]
    body = ('<table><thead><tr><th>Bow</th><th>Durability</th><th>Arrow damage</th><th>With a 2x arrow material</th></tr></thead>'
            + by_mode(brows, lambda b: (b, b['base'] * b['shots']), bow_row) + '</table>')
    body += '<p class="note" style="margin-top:12px">2x arrow materials you have:</p>'
    body += ('<table><tbody>' + ''.join(f'<tr><td>{mat_cell(m)}</td><td class="atk">x{m["arrow"]:g}</td></tr>' for m in doubles)
             + '</tbody></table>') if doubles else '<p class="note">none right now</p>'
    body += '<p class="note" style="margin-top:12px">Arrow materials with an effect:</p>'
    body += ('<table><tbody>' + ''.join(f'<tr><td>{mat_cell(m)}</td></tr>' for m in sorted(effect, key=lambda m: (m['tags'][0], -m['count'])))
             + '</tbody></table>')
    out.append(section('Arrows', len(brows), body,
                       'Arrow damage = the bow\'s attack (x 2 with a 2x material). Elemental and other effects add on top.'))

    # 4. all fuse materials
    rows = [f'<tr><td class="atk">{m["power"]}</td><td>{mat_cell(m)}</td>'
            f'<td class="d">{"Zonai" if m["zonai"] else ""}</td></tr>' for m in p['mats']]
    out.append(section('Everything in your bag you can fuse', len(rows),
                       f'<table><thead><tr><th>Fuse power</th><th>Item</th><th></th></tr></thead><tbody>{"".join(rows)}</tbody></table>',
                       closed=True))

    mods = ', '.join(p['mods']) or 'none'
    src = ', '.join(f'{k} from {v}' for k, v in p['sources'].items())
    when = time.strftime('%Y-%m-%d %H:%M', time.localtime(Path(sav).stat().st_mtime))
    sub = f'Mods: {e(mods)} &middot; {e(src)} &middot; {e(Path(sav).parent.name)} saved {when}'
    modes = ''.join(f'<button data-m="{k}">{t}</button>' for k, t in MODES)
    return PAGE % {'sub': sub, 'sections': '\n'.join(out), 'modes': modes}


def newest(folder):
    found = list((Path(folder) / 'profile' / 'save').rglob('progress.sav'))
    if not found:
        raise SystemExit('No progress.sav found. Save in the game first.')
    return max(found, key=lambda p: p.stat().st_mtime)


if __name__ == '__main__':
    cfg = json.loads((HERE / 'config.json').read_text())
    if 'totk' not in cfg:
        raise SystemExit('TotK is not set up. Run setup.py.')
    folder = Path(cfg['totk'])
    sav = newest(folder)
    p = plan(Game(folder), sav)
    out = HERE / 'totk-fuse.html'
    out.write_text(render(p, sav), encoding='utf-8')
    top = max((o['total'] for w in p['weapons'] for o in w['options']), default=0)
    print(f'Read {sav}\nMods: {", ".join(p["mods"]) or "none"}\n{len(p["weapons"])} weapons, {len(p["mats"])} fusable items, '
          f'best combo {top} attack\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
