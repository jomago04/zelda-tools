"""Zelda Tools: every page (progress, fuse planner, armor upgrades, cooking) in one browser window with tabs.
usage: python -I hub.py [--no-open]   (game folders come from config.json, written by setup.py)

Runs a small web server on this PC only (127.0.0.1, nothing outside can reach it) and opens it in your browser.
Refresh rebuilds the pages from your newest save. With Auto on, it does that by itself a few seconds after the game
saves. It stops by itself about two minutes after you close the browser tab. Only reads saves; never changes them."""
import json, subprocess, sys, threading, time, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
PORT = 8737
LOG = HERE / 'hub.log'
PY = Path(sys.executable)
if PY.name.lower() == 'pythonw.exe' and (PY.parent / 'python.exe').exists():
    PY = PY.parent / 'python.exe'  # child scripts print; run them with the console build (no window: CREATE_NO_WINDOW)

# (key, label, page, script, the tab it lives inside if it isn't one of its own)
GAMES = {
    'totk': {'title': 'Tears of the Kingdom', 'saves': ('profile/save', 'progress.sav'), 'tabs': [
        ('progress', 'Progress', 'totk-progress.html', ['progress.py', 'totk', '--no-open']),
        ('map', 'Map', 'totk-map.html', ['worldmap.py', 'totk', '--no-open']),
        ('fuse', 'Fuse planner', 'totk-fuse.html', ['fuse.py', '--no-open']),
        ('armor', 'Armor upgrades', 'totk-armor.html', ['armor.py', '--no-open']),
        ('horses', 'Horses', 'totk-horses.html', ['horses.py', '--no-open']),
        ('cooking', 'Cooking', 'cooking-totk.html', ['export.py', 'totk', '--no-open']),
        ('recipes', 'Recipes', 'totk-recipes.html', ['recipes.py', 'totk', '--no-open'], 'cooking'),
        ('shops', 'Shops', 'totk-shops.html', ['shops.py', 'totk', '--page']),
        ('stats', 'Stats', 'totk-stats.html', ['stats.py', 'totk', '--no-open']),
        ('journal', 'Journal', 'totk-journal.html', ['journal.py', 'totk'], 'stats'),
    ]},
    'botw': {'title': 'Breath of the Wild', 'saves': ('save', 'game_data.sav'), 'tabs': [
        ('progress', 'Progress', 'botw-progress.html', ['progress.py', 'botw', '--no-open']),
        ('map', 'Map', 'botw-map.html', ['worldmap.py', 'botw', '--no-open']),
        ('armor', 'Armor upgrades', 'botw-armor.html', ['botw_armor.py', '--no-open']),
        ('cooking', 'Cooking', 'cooking-botw.html', ['export.py', 'botw', '--no-open']),
        ('recipes', 'Recipes', 'botw-recipes.html', ['recipes.py', 'botw', '--no-open'], 'cooking'),
        ('shops', 'Shops', 'botw-shops.html', ['shops.py', 'botw', '--page']),
        ('stats', 'Stats', 'botw-stats.html', ['stats.py', 'botw', '--no-open']),
        ('journal', 'Journal', 'botw-journal.html', ['journal.py', 'botw'], 'stats'),
    ]},
}
LATE = {'recipes', 'stats', 'horses'}  # these read what the Armor page works out, so they build after it
PAGES = {t[2] for g in GAMES.values() for t in g['tabs']}

sys.path.insert(0, str(HERE))  # local modules (map_tiles); -I leaves the script folder off the path
cfg = json.loads((HERE / 'config.json').read_text()) if (HERE / 'config.json').exists() else {}
games = {k: v for k, v in GAMES.items() if k in cfg}
state = {k: {'building': False, 'built_for': 0.0, 'built_at': 0.0, 'errors': {}, 'save': None} for k in games}
lock = threading.Lock()
last_seen = time.time()
# the app's own code version: a newer copy replaces an older one still running (see already_running)
CODE = int(max(f.stat().st_mtime for f in Path(__file__).resolve().parent.glob('*.py')))
STARTED = time.time()  # the window reloads itself when this changes (the app was restarted or updated)


def log(msg):
    with LOG.open('a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')


def newest_save(game):
    sub, name = GAMES[game]['saves']
    found = list((Path(cfg[game]) / sub).rglob(name))
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def build(game):
    """rebuild every page of one game, each from the newest save: shared data first, then the pages side by side"""
    with lock:
        if state[game]['building']:
            return
        state[game]['building'] = True
    sav = newest_save(game)
    for_mtime = sav.stat().st_mtime if sav else 0.0
    errors = {}

    def run(tab, args):
        try:
            r = subprocess.run([str(PY), '-I', str(HERE / args[0]), *args[1:]], cwd=HERE, capture_output=True,
                               text=True, timeout=300, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if r.returncode:
                errors[tab] = (r.stderr or r.stdout).strip().splitlines()[-1:] or ['failed']
                log(f'{game}/{tab} failed:\n{r.stderr}')
        except Exception as ex:  # noqa: BLE001
            errors[tab] = [str(ex)]
            log(f'{game}/{tab} failed: {ex}')

    run('prep', ['prep.py', game])
    errors.pop('prep', None)  # logged; a page that really needs it reports its own error
    for late in (False, True):
        threads = [threading.Thread(target=run, args=(t[0], t[3])) for t in GAMES[game]['tabs'] if (t[0] in LATE) == late]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    with lock:
        st = state[game]
        st.update(building=False, built_for=for_mtime, built_at=time.time(), errors={k: v[0] for k, v in errors.items()})
    log(f'{game} built from {sav} ({len(errors)} errors)')


def status():
    out = {}
    for g in games:
        sav = newest_save(g)
        m = sav.stat().st_mtime if sav else 0.0
        st = state[g]
        out[g] = {'building': st['building'], 'built_at': st['built_at'], 'errors': st['errors'],
                  'save_mtime': m, 'stale': m > st['built_for'] + 0.5,
                  'save_age': time.time() - m if m else None,
                  'slot': sav.parent.name if sav else None,
                  'saved': time.strftime('%b %d, %H:%M', time.localtime(m)) if m else 'no save yet'}
    return out


SHELL = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Zelda Tools</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--warn:#e7a07f;--focus:#6cb2e8}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif;display:flex;flex-direction:column}
.bar{display:flex;align-items:center;gap:14px;padding:8px 16px;border-bottom:1px solid var(--line);background:#171b1e;flex-wrap:wrap}
.brand{font-weight:700;font-size:17px;letter-spacing:.2px;margin-right:4px}
.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{background:var(--card);color:var(--dim);border:0;padding:5px 11px;cursor:pointer;font:inherit;font-size:13px}
.seg button.on{background:#2f3a40;color:var(--text)}.seg button:hover{color:var(--text)}
.layouts button{padding:5px 8px;display:flex;align-items:center}
.lay{display:grid;gap:2px;width:26px;height:18px}.lay i{background:#4a545a;border-radius:2px}.on .lay i{background:var(--gold)}
.right{margin-left:auto;display:flex;align-items:center;gap:12px}
.saves{display:flex;gap:14px;color:var(--dim);font-size:12px}.saves b{color:var(--text);font-weight:600}
.dot{width:8px;height:8px;border-radius:50%;background:var(--good);display:inline-block;margin-right:5px;vertical-align:1px}
.dot.stale{background:var(--gold)}.dot.busy{background:var(--gold);animation:p 1s infinite}@keyframes p{50%{opacity:.3}}
.btn{background:#2f3a40;color:var(--text);border:1px solid var(--line);border-radius:7px;padding:5px 13px;cursor:pointer;font:inherit;font-size:14px}
.btn:hover{background:#38454c}.btn.hot{background:#4a4228;border-color:#7a6a34}.btn:disabled{opacity:.6;cursor:default}
label.auto{color:var(--dim);font-size:13px;display:flex;align-items:center;gap:5px;cursor:pointer;user-select:none}
.msg{padding:6px 16px;font-size:13px;color:var(--warn);background:#2a211d;border-bottom:1px solid var(--line);display:none}
main{flex:1;min-height:0;display:flex;padding:0}
.box{display:flex;flex:1 1 0;min-width:0;min-height:0}.box.row{flex-direction:row}.box.col{flex-direction:column}
.pane{display:flex;flex-direction:column;flex:1 1 0;min-width:180px;min-height:120px;background:var(--bg)}
.phead{display:flex;align-items:flex-end;padding:3px 4px 0;background:#171b1e;border-bottom:1px solid var(--line);min-height:34px}
.tabs{display:flex;align-items:stretch;gap:1px;flex-wrap:wrap;min-width:0}
.tab{display:flex;align-items:center;border-bottom:2px solid transparent;border-radius:6px 6px 0 0;cursor:grab;user-select:none}
.tab:hover{background:#1d2327}.tab.on{background:var(--bg);border-bottom-color:var(--gold)}
.tab .tl{background:none;border:0;color:var(--dim);padding:5px 2px 5px 10px;cursor:inherit;font:inherit;font-size:13px;white-space:nowrap}
.tab:hover .tl,.tab.on .tl{color:var(--text)}.tab.err .tl{color:var(--warn)}
.tab .tl .g{font-size:10.5px;font-weight:700;letter-spacing:.04em;color:#7d878c;margin-right:5px}
.tab .tx{background:none;border:0;color:var(--dim);width:20px;height:20px;margin:0 4px 0 2px;border-radius:4px;cursor:pointer;opacity:0;font-size:15px;line-height:1;padding:0}
.tab:hover .tx,.tab.on .tx,.tab .tx:focus-visible{opacity:.7}.tab .tx:hover{opacity:1;background:#2f3a40;color:var(--text)}
.tadd{background:none;border:0;color:var(--dim);font-size:18px;line-height:1;width:28px;margin-bottom:2px;cursor:pointer;border-radius:6px}.tadd:hover{color:var(--text);background:#232a2e}
.psub{display:flex;gap:4px;padding:5px 8px;background:var(--bg);border-bottom:1px solid var(--line)}.psub[hidden]{display:none}
.psub button{background:none;border:1px solid transparent;color:var(--dim);border-radius:14px;padding:2px 12px;cursor:pointer;font:inherit;font-size:12.5px}.psub button:hover{color:var(--text)}
.psub button.on{background:#2f3a40;border-color:var(--line);color:var(--text)}
.ghost{position:fixed;z-index:50;pointer-events:none;background:#2f3a40;border:1px solid var(--gold);color:var(--text);padding:3px 10px;border-radius:6px;font-size:13px;box-shadow:0 4px 14px #0008}
.dockhint{position:fixed;z-index:40;pointer-events:none;background:rgba(212,180,90,.14);border:2px solid var(--gold);border-radius:6px;display:none}
.menu{position:fixed;z-index:60;background:#1d2226;border:1px solid var(--line);border-radius:8px;padding:6px;box-shadow:0 8px 24px #000a;min-width:190px;max-height:70vh;overflow:auto}
.menu h4{margin:6px 6px 3px;font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:.06em;font-weight:600}
.menu button{display:flex;width:100%;justify-content:space-between;gap:12px;background:none;border:0;color:var(--text);padding:5px 8px;border-radius:5px;cursor:pointer;font:inherit;font-size:13px;text-align:left}
.menu button:hover,.menu button:focus-visible{background:#2a3237}.menu button em{font-style:normal;color:var(--dim);font-size:11px}
body.dragging iframe,body.resizing iframe{pointer-events:none}body.dragging,body.resizing{user-select:none}body.dragging,body.dragging .tab{cursor:grabbing}
*{scrollbar-width:thin;scrollbar-color:#3d474d transparent}
.pbody{flex:1;position:relative;min-height:0}.pbody iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:var(--bg)}
.pbody .empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--dim);font-size:14px;text-align:center;padding:20px}
.split{flex:none;background:var(--line);position:relative;z-index:2}.split:hover,.split.drag{background:var(--gold)}
.box.row>.split{width:5px;cursor:col-resize}.box.col>.split{height:5px;cursor:row-resize}
.split::before{content:'';position:absolute}.box.row>.split::before{inset:0 -4px}.box.col>.split::before{inset:-4px 0}
button:focus-visible,label:focus-within{outline:2px solid var(--focus);outline-offset:2px}
</style></head><body>
<div class="bar"><span class="brand">Zelda Tools</span>
<div class="seg layouts" id="layouts" role="group" aria-label="Layout"></div>
<div class="right"><div class="saves" id="saves"></div>
<label class="auto" title="Rebuild by itself a few seconds after a game saves"><input type="checkbox" id="auto"> Auto</label>
<button class="btn" id="refresh" title="Reread the newest save of every game that's open">Refresh</button></div></div>
<div class="msg" id="msg"></div>
<main id="main"></main>
<script>
const GAMES=%(games)s;
const $=id=>document.getElementById(id);
const SHORT=g=>g==='totk'?'TotK':g==='botw'?'BotW':g.toUpperCase();
const gameList=Object.keys(GAMES),multi=gameList.length>1;
// quick arrangements (the buttons in the top bar); numbers are panes
const LAYOUTS={
 '1':{name:'One',tree:0,grid:'"a"'},
 '2c':{name:'Side by side',tree:{d:'row',k:[0,1]},grid:'"a b"'},
 '2r':{name:'Stacked',tree:{d:'col',k:[0,1]},grid:'"a" "b"'},
 '3l':{name:'Big left',tree:{d:'row',k:[0,{d:'col',k:[1,2]}]},grid:'"a b" "a c"'},
 '3r':{name:'Big right',tree:{d:'row',k:[{d:'col',k:[0,1]},2]},grid:'"a c" "b c"'},
 '3t':{name:'Big top',tree:{d:'col',k:[0,{d:'row',k:[1,2]}]},grid:'"a a" "b c"'},
 '4':{name:'Four',tree:{d:'col',k:[{d:'row',k:[0,1]},{d:'row',k:[2,3]}]},grid:'"a b" "c d"'},
};
const count=t=>typeof t==='number'?1:t.k.reduce((n,c)=>n+count(c),0);
const el=(tag,cls)=>{const e=document.createElement(tag);if(cls)e.className=cls;return e};
const uid=()=>Math.random().toString(36).slice(2,10);
const valid=x=>x&&GAMES[x.g]&&GAMES[x.g].tabs.some(t=>t[0]===x.t&&!t[3]);
const lift=x=>{const t=x&&GAMES[x.g]&&GAMES[x.g].tabs.find(t=>t[0]===x.t&&t[3]);if(t){x.s=x.t;x.t=t[3]}return x};
const tab=(g,t)=>({g,t,id:uid()});
const leaf=(tabs,a=0)=>({tabs,a});
const label=x=>GAMES[x.g].tabs.find(t=>t[0]===x.t)[1];
// some tabs hold two pages (Cooking: optimizer + recipes); x.s is the one showing
const TOPS=g=>GAMES[g].tabs.filter(t=>!t[3]);
const SUBS=(g,t)=>GAMES[g].tabs.filter(x=>x[0]===t||x[3]===t).map(x=>x[0]);
const SUBNAME={cooking:'Meal optimizer',recipes:'Recipes I can cook',stats:'Stats',journal:'Photo journal'};
const cur=x=>x.s&&SUBS(x.g,x.t).includes(x.s)?x.s:x.t;
const page=(g,t)=>GAMES[g].tabs.find(x=>x[0]===t)[2];
const firstGame=GAMES[localStorage.getItem('hubGame')]?localStorage.getItem('hubGame'):gameList[0];
const allOf=g=>TOPS(g).map(t=>tab(g,t[0]));

// ---- the layout: a tree of splits {d:'row'|'col', k:[...], s:[sizes]} whose leaves are panes {tabs:[{g,t,id}], a:active}
function leaves(n,out=[]){if(n.tabs)out.push(n);else n.k.forEach(c=>leaves(c,out));return out}
function tidy(n){
 if(n.tabs){const cur=n.tabs[n.a|0],seenT=new Set();n.tabs=n.tabs.map(lift).filter(x=>valid(x)&&!seenT.has(x.g+'|'+x.t)&&seenT.add(x.g+'|'+x.t));if(cur&&n.tabs.includes(cur))n.a=n.tabs.indexOf(cur);n.tabs.forEach(x=>{if(!x.id)x.id=uid()});if(!n.tabs.length)return null;n.a=Math.min(Math.max(0,n.a|0),n.tabs.length-1);return n}
 const k=[],s=[];n.k.forEach((c,i)=>{const t=tidy(c);if(t){k.push(t);s.push(n.s&&n.s[i]>0?n.s[i]:1)}});
 if(!k.length)return null;if(k.length===1)return k[0];
 // a split inside a split of the same direction folds into it
 const K=[],S2=[];k.forEach((c,i)=>{if(!c.tabs&&c.d===n.d){const sum=c.s.reduce((a,b)=>a+b,0);c.k.forEach((cc,j)=>{K.push(cc);S2.push(s[i]*c.s[j]/sum)})}else{K.push(c);S2.push(s[i])}});
 const tot=S2.reduce((a,b)=>a+b,0);return {d:n.d,k:K,s:S2.map(v=>v/tot)}}
function fromOld(){  // the earlier fixed layouts: each pane showed one game with all its tabs
 const o=JSON.parse(localStorage.getItem('hubLayout')||'null');
 if(!o||!LAYOUTS[o.mode]||!Array.isArray(o.panes))return null;
 const conv=(t,path)=>{if(typeof t==='number'){const p=o.panes[t];if(!p||!GAMES[p.g])return null;const ts=allOf(p.g);return leaf(ts,Math.max(0,ts.findIndex(x=>x.t===p.t)))}
  const r=(o.sizes||{})[path];return {d:t.d,k:t.k.map((c,i)=>conv(c,path+i)),s:t.k.length===2&&r?[r,1-r]:t.k.map(()=>1)}};
 return {root:conv(LAYOUTS[o.mode].tree,'r'),mode:o.mode}}
let D=JSON.parse(localStorage.getItem('hubDock')||'null')||fromOld()||{root:leaf(allOf(firstGame),0),mode:'1'};
D.root=tidy(D.root)||leaf(allOf(firstGame));
// tabs that came with an update: open each once, beside that game's other tabs (closing it afterwards sticks)
{const known=D.known||Object.fromEntries(gameList.map(g=>[g,['progress','map','fuse','armor','cooking']]));
 gameList.forEach(g=>{const ls=leaves(D.root),of=l=>l.tabs.filter(x=>x.g===g).length,home=ls.reduce((a,b)=>of(b)>of(a)?b:a);
  TOPS(g).forEach(([t])=>{if((known[g]||[]).includes(t)||!of(home)||ls.some(l=>l.tabs.some(x=>x.g===g&&x.t===t)))return;home.tabs.push(tab(g,t))})});
 D.known=Object.fromEntries(gameList.map(g=>[g,TOPS(g).map(t=>t[0])]));localStorage.setItem('hubDock',JSON.stringify(D))}
const save=()=>localStorage.setItem('hubDock',JSON.stringify(D,(k,v)=>k==='_el'?undefined:v));
function parentOf(n,p=D.root){if(p.tabs)return null;for(const c of p.k){if(c===n)return p;const r=parentOf(n,c);if(r)return r}return null}

let st={},seen={},started=null;
const auto=$('auto');auto.checked=localStorage.getItem('hubAuto')!=='0';auto.onchange=()=>localStorage.setItem('hubAuto',auto.checked?'1':'0');
const openGames=()=>[...new Set(leaves(D.root).flatMap(l=>l.tabs.map(x=>x.g)))];
const frames=new Map();  // 'tab id/page' -> its iframe (kept while the tab is open, so switching tabs keeps its place)
const fkey=x=>x.id+'/'+cur(x);
const framesOf=x=>[...frames].filter(([k])=>k.startsWith(x.id+'/'));
const SKIN='*{scrollbar-width:thin;scrollbar-color:#3d474d transparent}';
function skin(f){try{const d=f.contentDocument;if(d&&d.head&&!d.getElementById('zt-skin')){const s=d.createElement('style');s.id='zt-skin';s.textContent=SKIN;d.head.appendChild(s)}}catch(e){}}
function keep(f,same){if(!same)return;try{const y=f.contentWindow.scrollY;f.addEventListener('load',()=>{try{f.contentWindow.scrollTo(0,y)}catch(e){}},{once:true})}catch(e){}}

// ---- drawing
function draw(){
 $('main').innerHTML='';
 let r=node(D.root);if(D.root.tabs){const b=el('div','box row');b.appendChild(r);r=b}
 $('main').appendChild(r);
 const live=new Set(leaves(D.root).flatMap(l=>l.tabs.map(x=>x.id)));
 [...frames.keys()].forEach(k=>{if(!live.has(k.split('/')[0]))frames.delete(k)});
 $('layouts').querySelectorAll('button').forEach(b=>{b.classList.toggle('on',b.dataset.m===D.mode);b.setAttribute('aria-pressed',String(b.dataset.m===D.mode))});
 render()}
function node(n){
 if(n.tabs)return paneEl(n);
 const box=el('div','box '+n.d);
 n.k.forEach((c,i)=>{if(i)box.appendChild(splitter(n,i-1,box));const e=node(c);e.style.flex=n.s[i]+' 1 0';box.appendChild(e)});
 return box}
function splitter(n,i,box){
 const sp=el('div','split');sp.setAttribute('role','separator');sp.tabIndex=0;sp.setAttribute('aria-orientation',n.d==='row'?'vertical':'horizontal');
 sp.title='Drag to resize. Double-click to even out.';
 const A=()=>box.children[2*i],B=()=>box.children[2*i+2];
 const apply=v=>{const tot=n.s[i]+n.s[i+1];v=Math.min(tot*.92,Math.max(tot*.08,v));n.s[i]=v;n.s[i+1]=tot-v;A().style.flex=n.s[i]+' 1 0';B().style.flex=n.s[i+1]+' 1 0'};
 sp.onpointerdown=ev=>{ev.preventDefault();sp.setPointerCapture(ev.pointerId);sp.classList.add('drag');document.body.classList.add('resizing');
  const a=A().getBoundingClientRect(),b=B().getBoundingClientRect(),tot=n.s[i]+n.s[i+1];
  sp.onpointermove=e=>apply(tot*(n.d==='row'?(e.clientX-a.left)/(b.right-a.left):(e.clientY-a.top)/(b.bottom-a.top)));
  sp.onpointerup=()=>{sp.onpointermove=null;sp.classList.remove('drag');document.body.classList.remove('resizing');save()}};
 sp.onkeydown=e=>{const k={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1}[e.key];if(!k)return;e.preventDefault();apply(n.s[i]+k*.05*(n.s[i]+n.s[i+1]));save()};
 sp.ondblclick=()=>{apply((n.s[i]+n.s[i+1])/2);save()};
 return sp}
function paneEl(n){
 const pe=el('section','pane');pe._leaf=n;pe.setAttribute('aria-label','Pane');
 const head=el('div','phead'),strip=el('div','tabs');strip.setAttribute('role','tablist');head.appendChild(strip);
 const body=el('div','pbody'),empty=el('div','empty'),sub=el('div','psub');body.appendChild(empty);
 pe.append(head,sub,body);n._el={pe,strip,sub,body,empty};
 fillStrip(n);showActive(n);return pe}
function fillStrip(n){
 const P=n._el;if(!P)return;P.strip.innerHTML='';
 n.tabs.forEach((x,i)=>{
  const t=el('div','tab'+(i===n.a?' on':'')+(st[x.g]&&st[x.g].errors&&SUBS(x.g,x.t).some(k=>st[x.g].errors[k])?' err':''));
  const b=el('button','tl');b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(i===n.a));
  b.title=GAMES[x.g].title+': '+label(x)+'. Drag to move it or split the view; middle-click to close.';
  if(multi){const g=el('span','g');g.textContent=SHORT(x.g);b.appendChild(g)}
  b.appendChild(document.createTextNode(label(x)));
  b.onclick=()=>{if(dragged)return;activate(n,i)};
  const c=el('button','tx');c.type='button';c.innerHTML='&times;';c.title='Close tab';c.setAttribute('aria-label','Close '+(multi?SHORT(x.g)+' ':'')+label(x));
  c.onclick=e=>{e.stopPropagation();closeTab(n,i)};
  t.onauxclick=e=>{if(e.button===1){e.preventDefault();closeTab(n,i)}};
  t.onmousedown=e=>{if(e.button===1)e.preventDefault()};
  t.onpointerdown=e=>startDrag(n,i,e);
  t.append(b,c);P.strip.appendChild(t)});
 const add=el('button','tadd');add.type='button';add.innerHTML='+';add.title='Open a tab here';add.setAttribute('aria-label','Open a tab in this pane');
 add.onclick=e=>{e.stopPropagation();menu(n,add)};P.strip.appendChild(add)}
const live=f=>{try{return !!(f.dataset.ready&&f.contentWindow.WMAP&&f.contentWindow.WMAP.update)}catch(e){return false}};
function showActive(n){
 const P=n._el;if(!P)return;const x=n.tabs[n.a];
 P.body.querySelectorAll('iframe').forEach(f=>{f.style.display='none'});
 const subs=x?SUBS(x.g,x.t):[];P.sub.innerHTML='';P.sub.hidden=subs.length<2;
 if(subs.length>1)subs.forEach(k=>{const b=el('button',k===cur(x)?'on':'');b.type='button';b.textContent=SUBNAME[k]||k;b.setAttribute('aria-pressed',String(k===cur(x)));
  b.onclick=()=>{x.s=k;save();showActive(n)};P.sub.appendChild(b)});
 if(!x){P.empty.style.display='flex';P.empty.textContent='No tabs open. Press + to open one.';return}
 const s=st[x.g];
 if(!s||!s.built_at){P.empty.style.display='flex';P.empty.textContent=s&&s.building?'Building '+GAMES[x.g].title+' from your save...':'No pages yet for '+GAMES[x.g].title+'. Press Refresh.';return}
 P.empty.style.display='none';
 const url='/p/'+page(x.g,cur(x))+'?v='+s.built_at;
 let f=frames.get(fkey(x));
 if(!f||f.parentNode!==P.body){f=el('iframe');f.title=GAMES[x.g].title+' '+label(x);f.addEventListener('load',()=>{f.dataset.ready='1';skin(f)});P.body.appendChild(f);frames.set(fkey(x),f)}
 f.style.display='';
 // an open map takes the new save in place: no reload, so the view and route stay put
 if(f.dataset.url!==url&&live(f)){f.dataset.url=url;f.contentWindow.WMAP.update(url).catch(()=>{if(f.dataset.url===url){f.dataset.ready='';f.src=url}});return}
 if(f.dataset.url!==url){keep(f,f.dataset.url&&f.dataset.url.split('?')[0]===url.split('?')[0]);f.dataset.url=url;f.dataset.ready='';f.src=url}}
function activate(n,i){n.a=i;D.last=n.tabs[i]&&n.tabs[i].g;if(D.last)localStorage.setItem('hubGame',D.last);save();fillStrip(n);showActive(n)}
function closeTab(n,i){
 const x=n.tabs.splice(i,1)[0];framesOf(x).forEach(([k,f])=>{f.remove();frames.delete(k)});
 if(i<n.a||n.a>=n.tabs.length)n.a=Math.max(0,n.a-1);
 D.mode=null;
 if(!n.tabs.length&&n!==D.root){D.root=tidy(D.root)||leaf([]);save();draw();return}
 save();fillStrip(n);showActive(n);$('layouts').querySelectorAll('button').forEach(b=>b.classList.remove('on'));render()}

// ---- the + menu: every tab of every game
let openMenu=null;
function closeMenu(){if(openMenu){openMenu.remove();openMenu=null}}
function menu(n,anchor){
 if(openMenu){const same=openMenu._for===n;closeMenu();if(same)return}
 const m=el('div','menu');m._for=n;m.setAttribute('role','menu');
 gameList.forEach(g=>{
  if(multi){const h=el('h4');h.textContent=GAMES[g].title;m.appendChild(h)}
  TOPS(g).forEach(([t,lab])=>{const b=el('button');b.type='button';b.setAttribute('role','menuitem');b.textContent=lab;
   const here=n.tabs.findIndex(x=>x.g===g&&x.t===t);if(here>=0){const e=el('em');e.textContent='open here';b.appendChild(e)}
   b.onclick=()=>{closeMenu();if(here>=0){activate(n,here);return}n.tabs.push(tab(g,t));D.mode=null;activate(n,n.tabs.length-1);render()};
   m.appendChild(b)})});
 document.body.appendChild(m);openMenu=m;
 const r=anchor.getBoundingClientRect();m.style.top=Math.min(r.bottom+4,innerHeight-m.offsetHeight-8)+'px';m.style.left=Math.max(8,Math.min(r.left,innerWidth-m.offsetWidth-8))+'px';
 const first=m.querySelector('button');if(first)first.focus()}
document.addEventListener('pointerdown',e=>{if(openMenu&&!openMenu.contains(e.target))closeMenu()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()});
window.addEventListener('blur',closeMenu);

// ---- dragging a tab: onto a pane's tabs or middle moves it there; onto a pane's edge splits that pane; onto the window's edge docks it full length
let dragged=false;
function zoneAt(x,y){
 const M=$('main').getBoundingClientRect();if(x<M.left||x>M.right||y<M.top||y>M.bottom)return null;
 const E=18,R=(l,t,w,h)=>({left:l,top:t,width:w,height:h});
 if(x-M.left<E)return {root:1,side:'left',r:R(M.left,M.top,M.width*.3,M.height)};
 if(M.right-x<E)return {root:1,side:'right',r:R(M.right-M.width*.3,M.top,M.width*.3,M.height)};
 if(M.bottom-y<E)return {root:1,side:'bottom',r:R(M.left,M.bottom-M.height*.3,M.width,M.height*.3)};
 const hit=document.elementFromPoint(x,y),pe=hit&&hit.closest('.pane');if(!pe)return null;
 const L=pe._leaf,r=pe.getBoundingClientRect(),h=pe.querySelector('.phead').getBoundingClientRect();
 if(y<=h.bottom)return {leaf:L,side:'center',r:R(r.left,r.top,r.width,r.height)};
 const fx=(x-r.left)/r.width,fy=(y-h.bottom)/(r.bottom-h.bottom),d={left:fx,right:1-fx,top:fy,bottom:1-fy};
 const side=Object.keys(d).reduce((a,b)=>d[a]<=d[b]?a:b);
 if(d[side]>.28)return {leaf:L,side:'center',r:R(r.left,r.top,r.width,r.height)};
 const bh=r.bottom-h.bottom;
 return {leaf:L,side,r:side==='left'?R(r.left,h.bottom,r.width/2,bh):side==='right'?R(r.left+r.width/2,h.bottom,r.width/2,bh)
  :side==='top'?R(r.left,h.bottom,r.width,bh/2):R(r.left,h.bottom+bh/2,r.width,bh/2)}}
function startDrag(n,i,ev){
 if(ev.button!==0||ev.target.closest('.tx'))return;
 const sx=ev.clientX,sy=ev.clientY;let on=false,ghost=null,hint=null,z=null;dragged=false;
 const move=e=>{
  if(!on){if(Math.hypot(e.clientX-sx,e.clientY-sy)<6)return;on=dragged=true;closeMenu();document.body.classList.add('dragging');
   ghost=el('div','ghost');ghost.textContent=(multi?SHORT(n.tabs[i].g)+' ':'')+label(n.tabs[i]);hint=el('div','dockhint');document.body.append(hint,ghost)}
  ghost.style.left=(e.clientX+14)+'px';ghost.style.top=(e.clientY+10)+'px';
  z=zoneAt(e.clientX,e.clientY);
  const pointless=!z||(z.leaf===n&&(z.side==='center'||n.tabs.length===1));
  hint.style.display=pointless?'none':'block';
  if(!pointless)Object.assign(hint.style,{left:z.r.left+'px',top:z.r.top+'px',width:z.r.width+'px',height:z.r.height+'px'})};
 const end=()=>{removeEventListener('pointermove',move);removeEventListener('pointerup',end);removeEventListener('pointercancel',end);
  if(!on)return;ghost.remove();hint.remove();document.body.classList.remove('dragging');setTimeout(()=>{dragged=false},0);
  if(z)drop(n,i,z)};
 addEventListener('pointermove',move);addEventListener('pointerup',end);addEventListener('pointercancel',end)}
function drop(src,i,z){
 if(z.leaf===src&&(z.side==='center'||src.tabs.length===1))return;
 const x=src.tabs.splice(i,1)[0];
 if(i<src.a||src.a>=src.tabs.length)src.a=Math.max(0,src.a-1);
 if(z.side==='center'){z.leaf.tabs.push(x);z.leaf.a=z.leaf.tabs.length-1}
 else{
  const nl=leaf([x]),d=z.side==='left'||z.side==='right'?'row':'col',first=z.side==='left'||z.side==='top';
  if(z.root){const r=D.root;D.root={d,k:first?[nl,r]:[r,nl],s:first?[.3,.7]:[.7,.3]}}
  else{const L=z.leaf,p=parentOf(L);
   if(p&&p.d===d){const j=p.k.indexOf(L),half=p.s[j]/2;p.s[j]=half;p.k.splice(first?j:j+1,0,nl);p.s.splice(first?j:j+1,0,half)}
   else{const sp={d,k:first?[nl,L]:[L,nl],s:[.5,.5]};if(p)p.k[p.k.indexOf(L)]=sp;else D.root=sp}}}
 D.mode=null;D.root=tidy(D.root)||leaf([]);save();draw()}

// ---- quick arrangements keep the tabs you have open: extra panes fold into the last one, new panes get the next game
function arrange(m){
 const n=count(LAYOUTS[m].tree);
 let groups=leaves(D.root).filter(l=>l.tabs.length).map(l=>leaf(l.tabs,l.a));
 while(groups.length>n){const last=groups.pop(),g=groups[groups.length-1],has=new Set(g.tabs.map(x=>x.g+'|'+x.t));g.tabs=g.tabs.concat(last.tabs.filter(x=>!has.has(x.g+'|'+x.t)))}
  while(groups.length<n){const g=gameList[groups.length%gameList.length];const ts=allOf(g);
  const active=new Set(groups.map(l=>l.tabs[l.a]&&l.tabs[l.a].g+'|'+l.tabs[l.a].t));
  let a=ts.findIndex(x=>!active.has(x.g+'|'+x.t));groups.push(leaf(ts,Math.max(0,a)))}
 const conv=t=>typeof t==='number'?groups[t]:{d:t.d,k:t.k.map(conv),s:t.k.map(()=>1/t.k.length)};
 D.root=tidy(conv(LAYOUTS[m].tree))||leaf([]);D.mode=m;save();draw()}

function render(){
 const open=openGames();
 $('saves').innerHTML=open.map(g=>{const s=st[g];if(!s)return'';const busy=s.building,stale=s.stale&&!busy;
  return '<span title="'+GAMES[g].title+'"><span class="dot'+(busy?' busy':stale?' stale':'')+'"></span><b>'+SHORT(g)+'</b> '
   +(busy?'reading save...':stale?'new save, not shown yet':(s.slot||'')+' saved '+s.saved)+'</span>'}).join('');
 const busy=open.some(g=>st[g]&&st[g].building),stale=open.some(g=>st[g]&&st[g].stale&&!st[g].building);
 $('refresh').disabled=busy;$('refresh').textContent=busy?'Reading...':'Refresh';$('refresh').classList.toggle('hot',stale);
 const errs=open.flatMap(g=>Object.entries((st[g]||{}).errors||{}).map(([k,v])=>SHORT(g)+' '+GAMES[g].tabs.find(x=>x[0]===k)[1]+' could not be built: '+v));
 $('msg').style.display=errs.length?'block':'none';$('msg').textContent=errs.join('  |  ')}

async function refresh(g){await fetch('/api/refresh?game='+g,{method:'POST'});poll()}
$('refresh').onclick=()=>openGames().forEach(refresh);
async function poll(){try{st=await (await fetch('/api/status')).json()}catch(e){$('saves').textContent='Zelda Tools stopped. Run it again.';return}
 if(started&&st._started!==started){location.reload();return}started=st._started;delete st._started;
 for(const g in st){const s=st[g];
  if(seen[g]!==s.built_at){seen[g]=s.built_at;
   leaves(D.root).forEach(l=>{if(!l.tabs.some(x=>x.g===g))return;
    // hidden tabs of this game rebuild when next shown; the shown one reloads now
    l.tabs.forEach((x,i)=>{if(x.g===g)framesOf(x).forEach(([k,f])=>{if((i!==l.a||k!==fkey(x))&&!live(f)){f.remove();frames.delete(k)}})});
    fillStrip(l);showActive(l)})}
  if(auto.checked&&s.stale&&!s.building&&s.save_age>4&&openGames().includes(g))refresh(g)}
 render()}

Object.entries(LAYOUTS).forEach(([m,L])=>{const b=el('button');b.type='button';b.dataset.m=m;b.title=L.name+' (keeps your open tabs)';b.setAttribute('aria-label',L.name+' layout');
 const n=count(L.tree),cols=L.grid.split('"').filter(x=>x.trim()).map(r=>r.trim().split(' '));
 const g=el('span','lay');g.style.gridTemplateAreas=L.grid;g.style.gridTemplateColumns='repeat('+cols[0].length+',1fr)';
 'abcd'.slice(0,n).split('').forEach(a=>{const c=el('i');c.style.gridArea=a;g.appendChild(c)});
 b.appendChild(g);b.onclick=()=>arrange(m);$('layouts').appendChild(b)});
// links between tabs: a page asks to open the Map (or any tab) at a spot; use a pane already showing it, else open it beside the page that asked
window.addEventListener('message',e=>{const m=e.data;if(!m||m.type!=='zt-open'||!valid({g:m.game,t:m.tab}))return;
 const ls=leaves(D.root);let L=null,idx=-1;
 ls.forEach(l=>{const j=l.tabs.findIndex(x=>x.g===m.game&&x.t===m.tab);if(j>=0&&(!L||l.a===j)){L=l;idx=j}});
 if(!L){L=ls.find(l=>l.tabs.some(x=>framesOf(x).some(([,f])=>f.contentWindow===e.source)))||ls[0];L.tabs.push(tab(m.game,m.tab));idx=L.tabs.length-1}
 activate(L,idx);render();
 const f=frames.get(fkey(L.tabs[idx]));if(!f)return;
 const send=()=>{try{f.contentWindow.postMessage(Object.assign({type:'zt-goto'},m.goto||{}),'*')}catch(x){}};
 if(f.dataset.ready)send();else f.addEventListener('load',()=>setTimeout(send,400),{once:true})});
poll().then(()=>{draw();openGames().forEach(g=>{if(!st[g]||!st[g].built_at)refresh(g)})});
setInterval(poll,3000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='text/html; charset=utf-8', cache='no-store'):
        b = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', cache)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        global last_seen
        last_seen = time.time()
        u = urlparse(self.path)
        if u.path == '/':
            tabs = {g: {'title': v['title'], 'tabs': [[*t[:3], t[4] if len(t) > 4 else ''] for t in v['tabs']]} for g, v in games.items()}
            return self.send(200, SHELL.replace('%(games)s', json.dumps(tabs)))
        if u.path == '/api/status':
            return self.send(200, json.dumps({**status(), '_started': STARTED, '_code': CODE}), 'application/json')
        if u.path == '/api/shots':  # the photo journal: your screenshots, newest first
            import journal
            return self.send(200, json.dumps({'shots': journal.shots(), 'folders': [str(r) for r in journal.roots()]}), 'application/json')
        if u.path == '/api/shot':  # one picture, only from the screenshot folders
            import journal
            p = journal.path_of(parse_qs(u.query).get('id', [''])[0])
            if p:
                kind = {'.png': 'image/png', '.webp': 'image/webp'}.get(p.suffix.lower(), 'image/jpeg')
                return self.send(200, p.read_bytes(), kind, 'max-age=3600')
            return self.send(404, 'not found', 'text/plain')
        if u.path == '/api/journal':
            import journal
            g = parse_qs(u.query).get('game', [''])[0]
            return self.send(200, json.dumps(journal.load(g) if g in games else []), 'application/json')
        if u.path.startswith('/p/icon-cache/'):
            parts = Path(u.path).parts[3:]  # /p/icon-cache/<game>/<actor>.png
            p = (HERE / 'icon-cache').joinpath(*parts) if len(parts) == 2 and parts[0] in ('totk', 'botw') else Path('-')
            if p.suffix == '.png' and p.exists():
                return self.send(200, p.read_bytes(), 'image/png')
            return self.send(404, 'not found', 'text/plain')
        if u.path.startswith('/p/map/'):  # /p/map/<game>/<layer>/<level>/<col>-<row>.png, built from the game files on first use
            parts = Path(u.path).parts[3:]
            try:
                game, layer, level, cr = parts
                col, row = (int(v) for v in cr.removesuffix('.png').split('-'))
                import map_tiles
                t = map_tiles.tile_png(game, layer, int(level), col, row) if game in games else None
            except Exception:  # noqa: BLE001
                t = None
            if t:
                return self.send(200, t.read_bytes(), 'image/png', 'max-age=86400')
            return self.send(404, 'no tile', 'text/plain')
        if u.path.startswith('/p/world/'):  # the Map tab's world data (world_index.py builds it when the map page is built)
            name = Path(u.path).name
            p = HERE / 'world-cache' / name
            if name.removesuffix('.json') in games and p.exists():
                return self.send(200, p.read_bytes(), 'application/json', 'no-cache')
            return self.send(404, 'not built yet', 'text/plain')
        if u.path.startswith('/p/web/'):  # bundled front-end libraries (Leaflet)
            p = (HERE / 'web').joinpath(*Path(u.path).parts[3:])
            kinds = {'.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png'}
            if p.suffix in kinds and p.exists() and (HERE / 'web') in p.resolve().parents:
                return self.send(200, p.read_bytes(), kinds[p.suffix], 'no-cache')  # code: always the current copy
            return self.send(404, 'not found', 'text/plain')
        if u.path.startswith('/p/'):
            name = u.path[3:]
            p = HERE / name
            if name not in PAGES or not p.exists():
                return self.send(404, '<body style="background:#14171a;color:#9aa3a8;font:15px system-ui;padding:30px">'
                                      'This page has not been built yet. Press Refresh.</body>')
            body = p.read_text(encoding='utf-8')
            if not name.startswith('cooking'):  # links (maps, guides) open in a new tab, not inside the app
                body = body.replace('<head>', '<head><base target="_blank">', 1)
            return self.send(200, body)
        self.send(404, 'not found', 'text/plain')

    def do_POST(self):
        global last_seen
        last_seen = time.time()
        u = urlparse(self.path)
        if u.path == '/api/quit' and self.client_address[0] == '127.0.0.1':  # a newer copy of the app is taking over
            self.send(200, '{"ok":true}', 'application/json')
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if u.path == '/api/journal' and self.client_address[0] == '127.0.0.1':  # save the photo journal's notes
            import journal
            g = parse_qs(u.query).get('game', [''])[0]
            n = int(self.headers.get('Content-Length') or 0)
            if g in games and 0 < n < 5_000_000:
                try:
                    saved = journal.save(g, json.loads(self.rfile.read(n)))
                    return self.send(200, json.dumps({'ok': True, 'n': len(saved)}), 'application/json')
                except Exception:  # noqa: BLE001
                    pass
            return self.send(400, '{"ok":false}', 'application/json')
        if u.path == '/api/refresh':
            g = parse_qs(u.query).get('game', [''])[0]
            if g in games:
                threading.Thread(target=build, args=(g,), daemon=True).start()
                return self.send(200, '{"ok":true}', 'application/json')
        self.send(404, 'not found', 'text/plain')


def already_running():
    """True when an up-to-date copy is serving. An older copy (from before an update) is asked to stop so this one takes over;
    its open window reloads itself onto the new one."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/status', timeout=2) as r:
            if r.status != 200:
                return False
            if json.loads(r.read()).get('_code') == CODE:
                return True
    except Exception:  # noqa: BLE001
        return False
    try:
        urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/api/quit', method='POST'), timeout=2).read()
    except Exception:  # noqa: BLE001
        pass
    for _ in range(20):  # wait for the port to free up
        time.sleep(0.25)
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/status', timeout=1)
        except Exception:  # noqa: BLE001
            return False
    return True


def open_window(url):
    """its own app window (no tabs or address bar) when Chrome or Edge is installed, else the default browser"""
    try:
        import winreg
        for exe in ('chrome.exe', 'msedge.exe'):
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    path = winreg.QueryValue(root, rf'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}')
                except OSError:
                    continue
                if path and Path(path).exists():
                    subprocess.Popen([path, f'--app={url}'])
                    return
    except ImportError:
        pass
    webbrowser.open(url)


def main():
    if not games:
        raise SystemExit('No game is set up. Run setup.py.')
    url = f'http://127.0.0.1:{PORT}/'
    if already_running():
        open_window(url)
        return
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    log(f'started, games: {", ".join(games)}')
    for g in games:  # build at start so the pages match the newest save
        threading.Thread(target=build, args=(g,), daemon=True).start()

    def idle():
        while True:
            time.sleep(20)
            if time.time() - last_seen > 120 and not any(s['building'] for s in state.values()):
                log('no browser for 2 minutes, stopping')
                srv.shutdown()
                return
    threading.Thread(target=idle, daemon=True).start()
    if '--no-open' not in sys.argv:
        open_window(url)
    srv.serve_forever()


if __name__ == '__main__':
    main()
