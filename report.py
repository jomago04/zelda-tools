"""Writes the completion checklist page (one self-contained HTML file, no internet needed)."""
import html, json, re, time
from pathlib import Path

e = html.escape

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s progress</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="web/leaflet/leaflet.css?v=%(v)s"><link rel="stylesheet" href="web/progress-map.css?v=%(v)s">
<style>
:root{--bg:#14171a;--card:#1d2226;--card2:#1b2024;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--done:#7bc47f;--bar:#d4b45a;--accent:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:24px 28px 8px}h1{margin:0;font-size:24px}.sub{color:var(--dim);font-size:13px;margin-top:4px}
.hero{margin:14px 28px 0;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.hero .top{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}.hero .pct{font-size:40px;font-weight:700;line-height:1;color:var(--bar)}
.hero .of{color:var(--dim);font-size:15px}.hero .of b{color:var(--text)}
.hero .bigbar{height:16px;background:#283036;border-radius:8px;overflow:hidden;margin-top:12px}.hero .bigbar i{display:block;height:100%%;background:linear-gradient(90deg,#b8963d,var(--bar))}
.hero .split{display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;color:var(--dim);font-size:13px}.hero .split b{color:var(--text)}
.tools{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:10px 28px;position:sticky;top:0;background:var(--bg);z-index:2;border-bottom:1px solid var(--line);margin-top:14px}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);padding:7px 10px;border-radius:6px;width:280px}
.seg{display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}.seg button{background:var(--card);color:var(--dim);border:0;padding:6px 12px;cursor:pointer;font:inherit;font-size:14px}
.seg button.on{background:#2f3a40;color:var(--text)}
.moon{display:flex;gap:16px;align-items:center;margin:14px 28px 0;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.moon .disc{width:48px;height:48px;border-radius:50%%;background:#c8323c;flex:none}.moon .mt{flex:1;min-width:0}
.moon b{display:block;font-size:14px}.moon strong{display:block;font-size:20px}.moon span{display:block;color:var(--dim);font-size:13px;margin-top:6px}
.moon .bar{height:6px;background:var(--line);border-radius:3px;margin-top:8px;overflow:hidden}.moon .bar i{display:block;height:100%%;background:#c8323c}
.cats{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;margin:14px 28px}
.cat{background:var(--card);border:1px solid var(--line);border-radius:10px}
.cat>h2{margin:0;padding:12px 14px;font-size:15px;cursor:pointer;display:flex;flex-direction:column;gap:6px;font-weight:normal}
.cat .cn{display:flex;align-items:center;gap:8px;font-weight:700;font-size:16px;color:var(--accent)}
.cat .cs{display:flex;justify-content:space-between;color:var(--dim);font-size:13px}.cat .cs b{color:var(--text)}
.bar{height:7px;background:#283036;border-radius:4px;overflow:hidden}.bar i{display:block;height:100%%;background:var(--bar)}
.cat.full .bar i{background:var(--done)}.cat.full .cn::after{content:"\\2713 complete";font-size:11px;font-weight:600;color:var(--done);background:#1f3324;border-radius:4px;padding:0 6px}
.cat .hits{display:none;font-size:11px;background:#2f3a40;color:var(--text);border-radius:8px;padding:0 7px}body.searching .cat .hits{display:inline-block}
.cat:not(.closed){grid-column:1/-1}.cat.closed .items,.cat.closed .ibar{display:none}
.ibar{display:flex;justify-content:space-between;align-items:center;padding:0 14px 8px;color:var(--dim);font-size:13px}
.items{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:6px;padding:0 14px 14px}
.it{background:var(--card2);border:1px solid var(--line);border-left:3px solid var(--bar);border-radius:8px;padding:7px 10px;display:flex;flex-direction:column;gap:2px;min-width:0}
.it .n{font-size:14px;font-weight:600}.it .w{color:var(--dim);font-size:12px}
.it .lk{display:flex;gap:10px;margin-top:2px}.it .lk a{color:var(--bar);font-size:12px;text-decoration:none}.it .lk a:hover{text-decoration:underline}
.it.done{border-left-color:var(--done);opacity:.55}.it.done .n::before{content:"\\2713  ";color:var(--done)}
body.hidedone .it.done,.it.nomatch,.cat.nomatch,body.hidefull .cat.full{display:none}
.empty{grid-column:1/-1;color:var(--dim);font-size:13px;padding:4px 2px}
.ch{display:flex;gap:12px;align-items:center}.cmain{flex:1;min-width:0;display:flex;flex-direction:column;gap:6px}
.ci{width:52px;height:52px;flex:none;border-radius:8px;background:#161a1d}
.it.pic{flex-direction:row;align-items:center;gap:10px}.it.pic img{width:36px;height:36px;flex:none}.it .tx{display:flex;flex-direction:column;gap:2px;min-width:0}
button:focus-visible,.cat>h2:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.cs,.hero .of,.hero .pct,.ibar{font-variant-numeric:tabular-nums}
</style></head><body>
<header><h1>%(title)s</h1><div class="sub">%(save)s &middot; saved %(when)s</div></header>
<div class="hero"><div class="top"><span class="pct">%(pct)s%%</span><span class="of"><b>%(done)s</b> of <b>%(total)s</b> tracked things done &middot; %(left)s left</span></div>
<div class="bigbar"><i style="width:%(pct)s%%"></i></div><div class="split">%(split)s</div></div>
%(extra)s
<div class="tools"><input type="search" id="q" placeholder="Search places, names or areas">
<div class="seg" id="hidedone"><button type="button">Hide finished items</button></div>
<div class="seg" id="hidefull"><button type="button">Hide completed categories</button></div></div>
<div class="cats">%(cats)s</div>
<script>
// toggles, remembered across refreshes
function tog(id,cls,def){const b=document.querySelector('#'+id+' button'),k='prog_'+id,set=on=>{document.body.classList.toggle(cls,on);b.classList.toggle('on',on);b.setAttribute('aria-pressed',String(on));localStorage.setItem(k,on?'1':'0')};
 const v=localStorage.getItem(k);set(v===null?def:v==='1');b.onclick=()=>set(!document.body.classList.contains(cls))}
tog('hidedone','hidedone',true);tog('hidefull','hidefull',false);
// categories open and close (kept across refreshes); headers work from the keyboard too
const OPEN=JSON.parse(localStorage.getItem('progOpen_'+document.title)||'{}');
document.querySelectorAll('.cat').forEach(c=>{const h=c.querySelector('h2'),k=c.dataset.k;if(OPEN[k])c.classList.remove('closed');
 h.tabIndex=0;h.setAttribute('role','button');const sync=()=>h.setAttribute('aria-expanded',String(!c.classList.contains('closed')));sync();
 const flip=()=>{const shut=c.classList.toggle('closed');OPEN[k]=!shut;localStorage.setItem('progOpen_'+document.title,JSON.stringify(OPEN));sync()};
 h.onclick=flip;h.onkeydown=ev=>{if((ev.key==='Enter'||ev.key===' ')&&ev.target===h){ev.preventDefault();flip()}}});
// search: every word must match an item's name or place; categories with no match hide, nothing opens by itself
const q=document.getElementById('q');
q.oninput=()=>{const words=q.value.toLowerCase().split(' ').filter(Boolean);document.body.classList.toggle('searching',words.length>0);
 document.querySelectorAll('.cat').forEach(c=>{let n=0;const catHit=words.length&&words.every(w=>c.dataset.k.toLowerCase().includes(w));
  c.querySelectorAll('.it').forEach(it=>{const m=!words.length||catHit||words.every(w=>it.dataset.s.includes(w));it.classList.toggle('nomatch',!m);if(m&&words.length)n++});
  c.classList.toggle('nomatch',words.length>0&&!n);c.querySelector('.hits').textContent=n+' match'+(n===1?'':'es')});
 if(window.mapSync)mapSync()};
document.querySelectorAll('#hidedone button').forEach(b=>b.addEventListener('click',()=>window.mapSync&&mapSync()));
// "on Map": ask the app to show this spot on the Map tab (or open the map page directly outside the app)
document.addEventListener('click',ev=>{const a=ev.target.closest('a.onmap');if(!a)return;ev.preventDefault();ev.stopPropagation();
 const g=a.dataset.q?{q:a.dataset.q}:{x:a.dataset.x,z:a.dataset.z,l:a.dataset.l};
 if(window.parent!==window)window.parent.postMessage({type:'zt-open',game:(window.MAP||{}).game,tab:'map',goto:g},'*');
 else location.href=(window.MAP||{}).game+'-map.html#'+new URLSearchParams(g)});
</script>
<script>window.MAP=%(map)s;</script><script src="web/leaflet/leaflet.js?v=%(v)s"></script><script src="web/zt-tiles.js?v=%(v)s"></script><script src="web/progress-map.js?v=%(v)s"></script>
</body></html>"""


def save_label(p):
    p = Path(p)
    return f'save slot {p.parent.name}' if p.parent.name.replace('slot_', '').isdigit() else p.parent.name


SPOT = re.compile(r'#/map/z(\d+),(-?[\d.]+),(-?[\d.]+)(?:,([A-Za-z]+))?')


def spot(x):
    """(x, z, layer) from the item's objmap link, or None (compendium links are searches, not places)"""
    m = SPOT.search(x.get('map') or '')
    if not m or int(m.group(1)) < 5:
        return None
    return float(m.group(2)), float(m.group(3)), (m.group(4) or 'surface').lower()


def write(out, title, cat, done, save_path, order, map_url=None, extra='', pics=None, game=None, map_ok=False):
    # links come ready-made on each item: e['map'] (objmap) and e['guide'] (Zelda Wiki); map_url is unused
    pics = pics or {'cat': {}, 'item': {}}
    cats = cat['categories']
    names = [c for c in order if c in cats] + [c for c in cats if c not in order]
    cards, split = [], []
    _found = []

    def findable():
        """names the Map can find: things placed in the world and things that drop (from the world index cache)"""
        if not _found:
            try:
                w = json.loads((Path(__file__).resolve().parent / 'world-cache' / f'{game}.json').read_text(encoding='utf-8'))
                _found.append({a[1].lower() for a in w['actors'] if a[1]} | {v.lower() for v in w['item_names'].values()})
            except Exception:  # noqa: BLE001
                _found.append(set())
        return _found[0]
    tot_d = tot_n = 0
    for c in names:
        items = cats[c]
        n = len(items)
        if not n:
            continue
        d = sum(done.get(x['flag'], False) for x in items)
        tot_d += d
        tot_n += n
        pct = 100 * d / n
        its, located = [], 0
        for x in sorted(items, key=lambda x: (done.get(x['flag'], False), x.get('where') or '', x['name'])):
            ok = done.get(x['flag'], False)
            links = ''.join(f'<a target="_blank" href="{e(x[k])}">{label}</a>' for k, label in (('map', 'map'), ('guide', 'guide')) if x.get(k))
            where = f'<span class="w">{e(x["where"])}</span>' if x.get('where') else ''
            search = f'{x["name"]} {x.get("where") or ""}'.lower()
            ic = pics['item'].get(x['flag'])
            sp = spot(x) if map_ok else None
            if sp:  # open this spot on the Map tab (inside the app); objmap stays as the outside link
                links = f'<a href="#" class="onmap" data-x="{sp[0]:.1f}" data-z="{sp[1]:.1f}" data-l="{sp[2]}">on Map</a>' + links
            elif map_ok and c == 'Compendium' and not ok and x['name'].lower() in findable():  # the Map's search: where it lives, what drops it
                links = f'<a href="#" class="onmap" data-q="{e(x["name"])}" title="Search the Map: where it lives, and what drops it">find on Map</a>' + links
            body = (f'<span class="n">{e(x["name"])}</span>{where}' + (f'<span class="lk">{links}</span>' if links else ''))
            loc = f' data-x="{sp[0]:.1f}" data-z="{sp[1]:.1f}" data-l="{sp[2]}"' if sp else ''
            located += bool(sp)
            its.append(f'<div class="it{" done" if ok else ""}{" pic" if ic else ""}" data-s="{e(search)}"{loc}>'
                       + (f'<img src="{ic}" alt="" loading="lazy"><span class="tx">{body}</span>' if ic else body) + '</div>')
        left = n - d
        # card pictures: the category's own icon, or a few of the items still to do
        icon = pics['cat'].get(c)
        art = f'<img class="ci" src="{icon}" alt="" loading="lazy">' if icon else '<span class="ci"></span>'
        mapbox = ('<div class="mapbox"><div class="mapbar"><span class="mapcount"></span><span class="grow"></span>'
                  '<span>click a card to find it here</span><button type="button" class="mapfit">Fit pins</button></div>'
                  '<div class="map" role="application" aria-label="Map"></div></div>') if located else ''
        cards.append(f'<section class="cat closed{" full" if d == n else ""}" data-k="{e(c)}"'
                     + (f' data-icon="{icon}"' if icon else '') + '><h2>'
                     f'<span class="cn">{e(c)}<span class="hits"></span></span>'
                     f'<span class="ch">{art}<span class="cmain">'
                     f'<span class="cs"><span><b>{d}</b> / {n}</span><span>{"all done" if not left else f"{left} left"} &middot; {pct:.0f}%</span></span>'
                     f'<span class="bar"><i style="width:{pct:.1f}%"></i></span></span></span></h2>'
                     f'<div class="ibar"><span>{left} to go, {d} finished</span></div>'
                     f'<div class="items">{"".join(its)}'
                     + ('<div class="empty">Everything here is finished. Turn off "Hide finished items" to see them.</div>' if not left else '')
                     + '</div>' + mapbox + '</section>')
        split.append((c, d, n))
    pct_all = 100 * tot_d / max(tot_n, 1)
    full = sum(1 for _, d, n in split if d == n)
    split_html = (f'<span><b>{full}</b> of {len(split)} categories complete</span>'
                  + ''.join(f'<span>{e(c)} <b>{100 * d / n:.0f}%</b></span>' for c, d, n in split[:4]))
    when = time.strftime('%b %d, %I:%M %p', time.localtime(Path(save_path).stat().st_mtime))
    Path(out).write_text(PAGE % {'title': e(title), 'save': e(save_label(save_path)), 'when': when, 'extra': extra,
                                 'pct': f'{pct_all:.1f}', 'done': tot_d, 'total': tot_n, 'left': tot_n - tot_d,
                                 'split': split_html, 'cats': ''.join(cards),
                                 'v': max(int(f.stat().st_mtime) for f in (Path(__file__).parent / 'web').rglob('*.*')),
                                 'map': json.dumps({'ok': bool(map_ok), 'game': game,
                                                    'layers': ['surface', 'depths', 'sky'] if game == 'totk' else ['surface']})},
                         encoding='utf-8')
    return tot_d, tot_n
