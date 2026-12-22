"""Photo journal: pick screenshots and write a short note about what happened. The pictures stay where your
screenshot tool saved them (full quality); the notes go in journal-<game>.json beside this file, on this PC only.

Where it looks: Videos\\Captures (Windows: Win + Alt + PrtScn grabs just the game window at full resolution),
Videos\\NVIDIA (NVIDIA overlay: Alt + F1) and Pictures\\Screenshots. The in-game camera only keeps a small, blurry
copy, so those other tools are the way to go. The app (hub.py) serves the pictures and saves the notes; this file
writes the page and does the file work.
usage: python -I journal.py botw|totk   (writes <game>-journal.html)"""
import base64
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXTS = {'.png', '.jpg', '.jpeg', '.webp'}
HINTS = ('zelda', 'breath', 'tears', 'totk', 'botw', 'savage', 'hyrule', 'kingdom', 'wild', 'recomp')


def roots():
    home = Path(os.environ.get('USERPROFILE') or Path.home())
    out = [home / 'Videos' / 'Captures', home / 'Videos' / 'NVIDIA', home / 'Pictures' / 'Screenshots']
    try:  # extra folders, if you keep screenshots somewhere else: "screenshot_folders": [...] in config.json
        out += [Path(p) for p in json.loads((HERE / 'config.json').read_text()).get('screenshot_folders', [])]
    except Exception:  # noqa: BLE001
        pass
    return [r for r in out if r.is_dir()]


def _id(root_i, rel):
    return base64.urlsafe_b64encode(f'{root_i}|{rel}'.encode()).decode().rstrip('=')


def path_of(sid):
    """the file a picture id points at, only if it's inside one of the screenshot folders"""
    try:
        i, rel = base64.urlsafe_b64decode(sid + '=' * (-len(sid) % 4)).decode().split('|', 1)
        root = roots()[int(i)]
        p = (root / rel).resolve()
        if root.resolve() in p.parents and p.suffix.lower() in EXTS and p.is_file():
            return p
    except Exception:  # noqa: BLE001
        pass
    return None


def shots(limit=400):
    """newest first: [{id, name, t, size, game: True when the name looks like one of the Zelda games}]"""
    found = []
    for i, r in enumerate(roots()):
        for p in r.rglob('*'):
            if p.suffix.lower() in EXTS:
                try:
                    st = p.stat()
                except OSError:
                    continue
                rel = p.relative_to(r).as_posix()
                found.append({'id': _id(i, rel), 'name': p.name, 'folder': r.name, 't': int(st.st_mtime), 'size': st.st_size,
                              'game': any(h in rel.lower() for h in HINTS)})
    found.sort(key=lambda s: -s['t'])
    return found[:limit]


def load(game):
    try:
        return json.loads((HERE / f'journal-{game}.json').read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return []


def save(game, entries):
    """entries: [{id, note, t, title}], checked and trimmed before it's written"""
    clean = []
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, dict) and isinstance(e.get('id'), str) and path_of(e['id']):
            clean.append({'id': e['id'], 'note': str(e.get('note', ''))[:4000], 'title': str(e.get('title', ''))[:120],
                          't': int(e.get('t') or time.time())})
    (HERE / f'journal-{game}.json').write_text(json.dumps(clean[:2000]), encoding='utf-8')
    return clean


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s journal</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:18px 28px 6px}h1{margin:0;font-size:22px}h2{font-size:16px;margin:18px 28px 8px}.sub{color:var(--dim);font-size:13px;max-width:900px}
kbd{background:#2a3237;border:1px solid #3a4349;border-radius:4px;padding:0 5px;font:12px system-ui}
.entries{display:flex;flex-direction:column;gap:12px;margin:0 28px}.ent{display:grid;grid-template-columns:minmax(260px,46%%) 1fr;gap:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px}
.ent img{width:100%%;border-radius:6px;cursor:zoom-in;display:block}.ent input,.ent textarea{width:100%%;background:var(--bg);border:1px solid var(--line);color:var(--text);border-radius:6px;padding:6px 8px;font:inherit}
.ent input{font-weight:600;margin-bottom:6px}.ent textarea{min-height:110px;resize:vertical;font-size:14px}.meta{color:var(--dim);font-size:12px;margin-top:6px;display:flex;gap:10px;align-items:center}
.rm{background:none;border:0;color:var(--dim);cursor:pointer;font:inherit;font-size:12px;margin-left:auto}.rm:hover{color:#e07a6a}
.tools{display:flex;gap:10px;align-items:center;margin:0 28px 8px;flex-wrap:wrap}.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{background:var(--card);color:var(--dim);border:0;padding:5px 11px;cursor:pointer;font:inherit;font-size:13px}.seg button.on{background:#2f3a40;color:var(--text)}
.shots{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:8px;margin:0 28px 28px}.shot{background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden;display:flex;flex-direction:column}
.shot img{width:100%%;aspect-ratio:16/9;object-fit:cover;background:#0f1214}.shot div{display:flex;gap:6px;align-items:center;padding:5px 8px;font-size:11.5px;color:var(--dim)}.shot div span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.add{background:#3a2f26;border:1px solid #7a5a44;color:#f3d9c8;border-radius:6px;padding:2px 9px;cursor:pointer;font:inherit;font-size:12px}.add:disabled{opacity:.5;cursor:default}
.empty{color:var(--dim);margin:6px 28px}.big{position:fixed;inset:0;background:rgba(0,0,0,.88);display:flex;align-items:center;justify-content:center;z-index:9;cursor:zoom-out}.big img{max-width:96vw;max-height:94vh}
button:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--focus);outline-offset:1px}
</style></head><body>
<header><h1>Photo journal</h1><div class="sub">Pick a screenshot and write what happened. For sharp pictures use <kbd>Win</kbd> + <kbd>Alt</kbd> + <kbd>PrtScn</kbd> (Windows saves the game window at full size to Videos\\Captures) or NVIDIA's <kbd>Alt</kbd> + <kbd>F1</kbd>. The in-game camera only keeps a small copy. Notes save on this PC; the pictures stay where they are.</div></header>
<h2 id="jh">Your journal</h2><div class="entries" id="entries"></div>
<h2>Add a screenshot</h2>
<div class="tools"><div class="seg" id="filt"><button data-v="game">Zelda screenshots</button><button data-v="all">All screenshots</button></div><span class="sub" id="where"></span></div>
<div class="shots" id="shots"></div>
<script>
const GAME='%(game)s',$=id=>document.getElementById(id),esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let J=[],S=[],filt=localStorage.getItem('journal_filter')||'game',saving=null;
const src=id=>'/api/shot?id='+encodeURIComponent(id),when=t=>new Date(t*1000).toLocaleString([], {dateStyle:'medium',timeStyle:'short'});
function store(){clearTimeout(saving);saving=setTimeout(()=>fetch('/api/journal?game='+GAME,{method:'POST',body:JSON.stringify(J)}),400)}
function drawJ(){$('jh').textContent=`Your journal (${J.length})`;
 $('entries').innerHTML=J.length?J.map((e,i)=>`<div class="ent"><img src="${src(e.id)}" alt="${esc(e.title||'screenshot')}" loading="lazy" data-big="${i}"><div><input value="${esc(e.title)}" placeholder="Title" data-i="${i}" data-k="title" aria-label="Title">`
  +`<textarea placeholder="What happened?" data-i="${i}" data-k="note" aria-label="Note">${esc(e.note)}</textarea><div class="meta"><span>${when(e.t)}</span><button class="rm" data-rm="${i}" type="button">Remove from journal</button></div></div></div>`).join('')
  :'<div class="empty">Nothing yet. Add a screenshot below.</div>'}
function drawS(){document.querySelectorAll('#filt button').forEach(b=>{b.classList.toggle('on',b.dataset.v===filt);b.setAttribute('aria-pressed',String(b.dataset.v===filt))});
 const used=new Set(J.map(e=>e.id)),list=S.filter(s=>filt==='all'||s.game).slice(0,120);
 $('shots').innerHTML=list.length?list.map(s=>`<div class="shot"><img src="${src(s.id)}" alt="" loading="lazy"><div><span title="${esc(s.name)}">${esc(when(s.t))}</span><button class="add" type="button" data-add="${s.id}"${used.has(s.id)?' disabled':''}>${used.has(s.id)?'in journal':'Add'}</button></div></div>`).join('')
  :`<div class="empty">${filt==='game'?'No screenshots with a Zelda game in the name. Try "All screenshots".':'No screenshots found yet.'}</div>`}
document.addEventListener('input',e=>{const t=e.target;if(t.dataset.i==null)return;J[+t.dataset.i][t.dataset.k]=t.value;store()});
document.addEventListener('click',e=>{const t=e.target;
 if(t.dataset.add){const s=S.find(x=>x.id===t.dataset.add);J.unshift({id:s.id,title:'',note:'',t:s.t});store();drawJ();drawS();const f=document.querySelector('[data-i="0"][data-k="note"]');if(f){f.scrollIntoView({block:'center'});f.focus()}}
 else if(t.dataset.rm!=null){J.splice(+t.dataset.rm,1);store();drawJ();drawS()}
 else if(t.dataset.big!=null){const d=document.createElement('div');d.className='big';d.innerHTML=`<img src="${t.src}" alt="">`;d.onclick=()=>d.remove();document.body.appendChild(d)}});
document.querySelectorAll('#filt button').forEach(b=>{b.type='button';b.onclick=()=>{filt=b.dataset.v;localStorage.setItem('journal_filter',filt);drawS()}});
Promise.all([fetch('/api/journal?game='+GAME).then(r=>r.json()),fetch('/api/shots').then(r=>r.json())]).then(([j,s])=>{J=j;S=s.shots;$('where').textContent='Looking in: '+s.folders.join(', ');
 if(filt==='game'&&!S.some(x=>x.game))filt='all';drawJ();drawS()}).catch(()=>{$('entries').innerHTML='<div class="empty">Open this inside the Zelda Tools app to see your screenshots.</div>'});
</script></body></html>
"""


if __name__ == '__main__':
    import html
    game = (sys.argv[1] if len(sys.argv) > 1 else 'botw').lower()
    title = 'Breath of the Wild' if game == 'botw' else 'Tears of the Kingdom'
    out = HERE / f'{game}-journal.html'
    out.write_text(PAGE % {'title': html.escape(title), 'game': game}, encoding='utf-8')
    print(f'{len(load(game))} journal entries, {len(shots())} screenshots found in {", ".join(str(r) for r in roots())}\n{out}')
