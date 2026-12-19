"""Writes the completion checklist page (one self-contained HTML file, no internet needed)."""
import html, json, time
from pathlib import Path

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s progress</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--done:#7bc47f;--bar:#d4b45a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:24px 28px 8px}h1{margin:0;font-size:24px}.sub{color:var(--dim);font-size:13px;margin-top:4px}
.tools{display:flex;gap:14px;align-items:center;padding:10px 28px;position:sticky;top:0;background:var(--bg);z-index:2;border-bottom:1px solid var(--line)}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--text);padding:7px 10px;border-radius:6px;width:260px}
label{color:var(--dim);font-size:14px;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;padding:16px 28px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;cursor:pointer}
.tile b{display:block;font-size:14px}.tile span{color:var(--dim);font-size:13px}
.bar{height:6px;background:var(--line);border-radius:3px;margin-top:8px;overflow:hidden}.bar i{display:block;height:100%%;background:var(--bar)}
.tile.full .bar i{background:var(--done)}
.moon{display:flex;gap:16px;align-items:center;margin:16px 28px 0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.moon .disc{width:48px;height:48px;border-radius:50%%;background:#c8323c;flex:none}.moon .mt{flex:1;min-width:0}
.moon b{display:block;font-size:14px}.moon strong{display:block;font-size:20px}.moon span{display:block;color:var(--dim);font-size:13px;margin-top:6px}.moon .bar i{background:#c8323c}
section{margin:0 28px 14px;background:var(--card);border:1px solid var(--line);border-radius:8px}
section>h2{margin:0;padding:12px 14px;font-size:16px;cursor:pointer;display:flex;justify-content:space-between}
section>h2 span{color:var(--dim);font-weight:normal;font-size:14px}
ul{list-style:none;margin:0;padding:0 14px 12px;columns:2 320px}li{padding:3px 0;break-inside:avoid;font-size:14px}
li.done{color:var(--dim)}li.done .n{text-decoration:line-through}li .w{color:var(--dim);font-size:12px;margin-left:6px}
li .m{color:var(--bar);font-size:12px;margin-left:6px;text-decoration:none}
.ck{display:inline-block;width:14px;color:var(--done)}
section.closed ul{display:none}body.hide li.done{display:none}
</style></head><body>
<header><h1>%(title)s</h1><div class="sub">%(overall)s &middot; %(save)s &middot; saved %(when)s</div></header>
<div class="tools"><input type="search" id="q" placeholder="Search (name or place)"><label><input type="checkbox" id="hide" checked> Hide finished</label></div>
%(extra)s
<div class="grid">%(tiles)s</div>
%(sections)s
<script>
const q=document.getElementById('q'),hide=document.getElementById('hide');
document.body.classList.toggle('hide',hide.checked);
hide.onchange=()=>document.body.classList.toggle('hide',hide.checked);
q.oninput=()=>{const t=q.value.toLowerCase();document.querySelectorAll('li').forEach(li=>{li.style.display=(!t||li.textContent.toLowerCase().includes(t))?'':'none'});
 if(t)document.querySelectorAll('section').forEach(s=>s.classList.remove('closed'))};
document.querySelectorAll('section>h2').forEach(h=>h.onclick=()=>h.parentElement.classList.toggle('closed'));
document.querySelectorAll('.tile').forEach(t=>t.onclick=()=>{const s=document.getElementById(t.dataset.s);s.classList.remove('closed');s.scrollIntoView({behavior:'smooth'})});
</script></body></html>"""

def save_label(p):
    p = Path(p)
    return f'save slot {p.parent.name}' if p.parent.name.replace('slot_', '').isdigit() else p.parent.name

def write(out, title, cat, done, save_path, order, map_url=None, extra=''):
    # links come ready-made on each item: e['map'] (objmap) and e['guide'] (Zelda Wiki); map_url is unused

    cats = cat['categories']
    names = [c for c in order if c in cats] + [c for c in cats if c not in order]
    tiles, sections = [], []
    tot_d = tot_n = 0
    for i, c in enumerate(names):
        items = cats[c]
        n = len(items); d = sum(done.get(e['flag'], False) for e in items)
        if not n:
            continue
        tot_d += d; tot_n += n
        pct = 100 * d / n
        sid = f's{i}'
        tiles.append(f'<div class="tile{" full" if d == n else ""}" data-s="{sid}"><b>{html.escape(c)}</b>'
                     f'<span>{d} / {n} &middot; {pct:.0f}%</span><div class="bar"><i style="width:{pct:.1f}%"></i></div></div>')
        lis = []
        for e in sorted(items, key=lambda e: (done.get(e['flag'], False), e.get('where') or '', e['name'])):
            ok = done.get(e['flag'], False)
            w = f'<span class="w">{html.escape(e["where"])}</span>' if e.get('where') else ''
            m = ''
            for key, label in (('map', 'map'), ('guide', 'guide')):
                if e.get(key):
                    m += f'<a class="m" target="_blank" href="{html.escape(e[key])}">{label}</a>'
            lis.append(f'<li class="{"done" if ok else ""}"><span class="ck">{"&#10003;" if ok else ""}</span>'
                       f'<span class="n">{html.escape(e["name"])}</span>{w}{m}</li>')
        sections.append(f'<section id="{sid}" class="closed"><h2>{html.escape(c)} <span>{d} / {n} left: {n - d}</span></h2>'
                        f'<ul>{"".join(lis)}</ul></section>')
    overall = f'{tot_d} of {tot_n} tracked things done ({100 * tot_d / max(tot_n, 1):.1f}%)'
    when = time.strftime('%b %d, %I:%M %p', time.localtime(Path(save_path).stat().st_mtime))
    Path(out).write_text(PAGE % {'title': html.escape(title), 'overall': overall, 'save': html.escape(save_label(save_path)),
                                 'when': when, 'extra': extra, 'tiles': ''.join(tiles), 'sections': ''.join(sections)}, encoding='utf-8')
    return tot_d, tot_n
