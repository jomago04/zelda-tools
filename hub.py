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

GAMES = {
    'totk': {'title': 'Tears of the Kingdom', 'saves': ('profile/save', 'progress.sav'), 'tabs': [
        ('progress', 'Progress', 'totk-progress.html', ['progress.py', 'totk', '--no-open']),
        ('map', 'Map', 'totk-map.html', ['worldmap.py', 'totk', '--no-open']),
        ('fuse', 'Fuse planner', 'totk-fuse.html', ['fuse.py', '--no-open']),
        ('armor', 'Armor upgrades', 'totk-armor.html', ['armor.py', '--no-open']),
        ('cooking', 'Cooking', 'cooking-totk.html', ['export.py', 'totk', '--no-open']),
    ]},
    'botw': {'title': 'Breath of the Wild', 'saves': ('save', 'game_data.sav'), 'tabs': [
        ('progress', 'Progress', 'botw-progress.html', ['progress.py', 'botw', '--no-open']),
        ('map', 'Map', 'botw-map.html', ['worldmap.py', 'botw', '--no-open']),
        ('armor', 'Armor upgrades', 'botw-armor.html', ['botw_armor.py', '--no-open']),
        ('cooking', 'Cooking', 'cooking-botw.html', ['export.py', 'botw', '--no-open']),
    ]},
}
PAGES = {t[2] for g in GAMES.values() for t in g['tabs']}

sys.path.insert(0, str(HERE))  # local modules (map_tiles); -I leaves the script folder off the path
cfg = json.loads((HERE / 'config.json').read_text()) if (HERE / 'config.json').exists() else {}
games = {k: v for k, v in GAMES.items() if k in cfg}
state = {k: {'building': False, 'built_for': 0.0, 'built_at': 0.0, 'errors': {}, 'save': None} for k in games}
lock = threading.Lock()
last_seen = time.time()
STARTED = time.time()  # the window reloads itself when this changes (the app was restarted or updated)


def log(msg):
    with LOG.open('a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')


def newest_save(game):
    sub, name = GAMES[game]['saves']
    found = list((Path(cfg[game]) / sub).rglob(name))
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def build(game):
    """rebuild every page of one game (in parallel), each from the newest save"""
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

    threads = [threading.Thread(target=run, args=(t[0], t[3])) for t in GAMES[game]['tabs']]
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
.phead{display:flex;align-items:center;gap:10px;padding:4px 8px;background:#171b1e;border-bottom:1px solid var(--line);flex-wrap:wrap;min-height:34px}
.phead .tabs{display:flex;gap:2px;flex-wrap:wrap}.phead .tabs button{background:none;border:0;border-bottom:2px solid transparent;color:var(--dim);
 padding:4px 9px;cursor:pointer;font:inherit;font-size:13px}.phead .tabs button:hover{color:var(--text)}
.phead .tabs button.on{color:var(--text);border-bottom-color:var(--gold)}.phead .tabs button.err{color:var(--warn)}
.pbody{flex:1;position:relative;min-height:0}.pbody iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:var(--bg)}
.pbody .empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--dim);font-size:14px;text-align:center;padding:20px}
.split{flex:none;background:var(--line);position:relative;z-index:2}.split:hover,.split.drag{background:var(--gold)}
.box.row>.split{width:5px;cursor:col-resize}.box.col>.split{height:5px;cursor:row-resize}
.split::before{content:'';position:absolute}.box.row>.split::before{inset:0 -4px}.box.col>.split::before{inset:-4px 0}
body.dragging iframe{pointer-events:none}body.dragging{user-select:none}
body.single .phead .who{display:none}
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
// layouts: a tree of splits; numbers are panes
const LAYOUTS={
 '1':{name:'One',tree:0,grid:'"a"',cells:1},
 '2c':{name:'Side by side',tree:{d:'row',k:[0,1]},grid:'"a b"'},
 '2r':{name:'Stacked',tree:{d:'col',k:[0,1]},grid:'"a" "b"'},
 '3l':{name:'Big left',tree:{d:'row',k:[0,{d:'col',k:[1,2]}]},grid:'"a b" "a c"'},
 '3r':{name:'Big right',tree:{d:'row',k:[{d:'col',k:[0,1]},2]},grid:'"a c" "b c"'},
 '3t':{name:'Big top',tree:{d:'col',k:[0,{d:'row',k:[1,2]}]},grid:'"a a" "b c"'},
 '4':{name:'Four',tree:{d:'col',k:[{d:'row',k:[0,1]},{d:'row',k:[2,3]}]},grid:'"a b" "c d"'},
};
const count=t=>typeof t==='number'?1:t.k.reduce((n,c)=>n+count(c),0);
// saved state: layout, what each pane shows, split sizes
const firstGame=GAMES[localStorage.getItem('hubGame')]?localStorage.getItem('hubGame'):Object.keys(GAMES)[0];
let S=JSON.parse(localStorage.getItem('hubLayout')||'null')||{mode:'1',panes:[],sizes:{}};
const gameList=Object.keys(GAMES);
function paneDefault(i){const g=gameList[i%gameList.length]||firstGame;const tabs=GAMES[g].tabs.map(t=>t[0]);
 return {g:i===0?firstGame:g,t:i===0?(localStorage.getItem('hubTab_'+firstGame)||tabs[0]):tabs[Math.floor(i/gameList.length)%tabs.length]}}
for(let i=0;i<4;i++){if(!S.panes[i]||!GAMES[S.panes[i].g])S.panes[i]=paneDefault(i);
 if(!GAMES[S.panes[i].g].tabs.some(x=>x[0]===S.panes[i].t))S.panes[i].t=GAMES[S.panes[i].g].tabs[0][0]}
if(!LAYOUTS[S.mode])S.mode='1';
const save=()=>localStorage.setItem('hubLayout',JSON.stringify(S));
let st={},seen={},started=null;
const auto=$('auto');auto.checked=localStorage.getItem('hubAuto')!=='0';auto.onchange=()=>localStorage.setItem('hubAuto',auto.checked?'1':'0');
const page=(g,t)=>GAMES[g].tabs.find(x=>x[0]===t)[2];
const panes=[];  // {el, iframe, idx}
function openGames(){const n=count(LAYOUTS[S.mode].tree);return [...new Set(S.panes.slice(0,n).map(p=>p.g))]}

function buildPane(i){
 const p=S.panes[i],el=document.createElement('section');el.className='pane';el.setAttribute('aria-label','Pane '+(i+1));
 const head=document.createElement('div');head.className='phead';
 const who=document.createElement('div');who.className='seg who';
 gameList.forEach(g=>{const b=document.createElement('button');b.type='button';b.textContent=SHORT(g);b.title=GAMES[g].title;
  b.className=g===p.g?'on':'';b.setAttribute('aria-pressed',String(g===p.g));
  b.onclick=()=>{if(p.g===g)return;p.g=g;const tabs=GAMES[g].tabs.map(x=>x[0]);if(!tabs.includes(p.t))p.t=localStorage.getItem('hubTab_'+g)||tabs[0];
   if(!tabs.includes(p.t))p.t=tabs[0];save();layout()};who.appendChild(b)});
 // single pane: the game switch sits in the pane header like before
 const tabs=document.createElement('div');tabs.className='tabs';
 GAMES[p.g].tabs.forEach(([k,label])=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.t=k;
  b.className=k===p.t?'on':'';if(st[p.g]&&st[p.g].errors[k])b.classList.add('err');
  b.onclick=()=>{p.t=k;localStorage.setItem('hubTab_'+p.g,k);if(i===0)localStorage.setItem('hubGame',p.g);save();loadPane(i);head.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x.dataset.t===k))};
  tabs.appendChild(b)});
 head.append(who,tabs);
 const body=document.createElement('div');body.className='pbody';
 const empty=document.createElement('div');empty.className='empty';body.appendChild(empty);
 el.append(head,body);
 panes[i]={el,body,empty,iframe:null};
 return el}

function loadPane(i){const p=S.panes[i],P=panes[i];if(!P)return;const s=st[p.g];
 if(!s||!s.built_at){P.empty.style.display='flex';P.empty.textContent=s&&s.building?'Building '+GAMES[p.g].title+' from your save...':'No pages yet for '+GAMES[p.g].title+'. Press Refresh.';
  if(P.iframe){P.iframe.remove();P.iframe=null}return}
 P.empty.style.display='none';
 const url='/p/'+page(p.g,p.t)+'?v='+s.built_at;
 if(!P.iframe){P.iframe=document.createElement('iframe');P.iframe.title=GAMES[p.g].title+' '+p.t;P.body.appendChild(P.iframe)}
 if(P.iframe.dataset.url!==url){keep(P.iframe,P.iframe.dataset.url&&P.iframe.dataset.url.split('?')[0]===url.split('?')[0]);P.iframe.dataset.url=url;P.iframe.src=url}}
function keep(f,same){if(!same)return;try{const y=f.contentWindow.scrollY;f.addEventListener('load',()=>{try{f.contentWindow.scrollTo(0,y)}catch(e){}},{once:true})}catch(e){}}

function buildTree(t,path){
 if(typeof t==='number')return buildPane(t);
 const box=document.createElement('div');box.className='box '+t.d;
 const ratio=S.sizes[path]||(1/t.k.length);
 t.k.forEach((c,n)=>{const el=buildTree(c,path+n);
  if(t.k.length===2)el.style.flex=(n===0?ratio:1-ratio)+' 1 0';
  if(n>0){const sp=document.createElement('div');sp.className='split';sp.setAttribute('role','separator');sp.tabIndex=0;
   sp.setAttribute('aria-orientation',t.d==='row'?'vertical':'horizontal');drag(sp,box,t.d,path);box.appendChild(sp)}
  box.appendChild(el)});
 return box}
function drag(sp,box,d,path){
 const apply=r=>{r=Math.min(.85,Math.max(.15,r));S.sizes[path]=r;const [a,,b]=box.children;a.style.flex=r+' 1 0';b.style.flex=(1-r)+' 1 0'};
 sp.onpointerdown=ev=>{ev.preventDefault();sp.setPointerCapture(ev.pointerId);sp.classList.add('drag');document.body.classList.add('dragging');
  const rc=box.getBoundingClientRect();
  sp.onpointermove=e=>apply(d==='row'?(e.clientX-rc.left)/rc.width:(e.clientY-rc.top)/rc.height);
  sp.onpointerup=()=>{sp.onpointermove=null;sp.classList.remove('drag');document.body.classList.remove('dragging');save()}};
 sp.onkeydown=e=>{const k={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1}[e.key];if(!k)return;e.preventDefault();apply((S.sizes[path]||.5)+k*.05);save()};
 sp.ondblclick=()=>{apply(.5);save()}}

function layout(){
 const L=LAYOUTS[S.mode];document.body.classList.toggle('single',false);
 $('main').innerHTML='';panes.length=0;
 const root=buildTree(L.tree,'r');if(!root.classList.contains('box')){const b=document.createElement('div');b.className='box row';b.appendChild(root);$('main').appendChild(b)}else $('main').appendChild(root);
 for(let i=0;i<count(L.tree);i++)loadPane(i);
 $('layouts').querySelectorAll('button').forEach(b=>{b.classList.toggle('on',b.dataset.m===S.mode);b.setAttribute('aria-pressed',String(b.dataset.m===S.mode))});
 render()}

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
 const n=count(LAYOUTS[S.mode].tree);
 for(const g in st){const s=st[g];
  if(seen[g]!==s.built_at){seen[g]=s.built_at;for(let i=0;i<n;i++)if(S.panes[i].g===g)loadPane(i)}
  if(auto.checked&&s.stale&&!s.building&&s.save_age>4&&openGames().includes(g))refresh(g)}
 render()}

Object.entries(LAYOUTS).forEach(([m,L])=>{const b=document.createElement('button');b.type='button';b.dataset.m=m;b.title=L.name;b.setAttribute('aria-label',L.name+' layout');
 const n=count(L.tree),cols=L.grid.split('"').filter(x=>x.trim()).map(r=>r.trim().split(' '));
 const g=document.createElement('span');g.className='lay';g.style.gridTemplateAreas=L.grid;g.style.gridTemplateColumns='repeat('+cols[0].length+',1fr)';
 'abcd'.slice(0,n).split('').forEach(a=>{const c=document.createElement('i');c.style.gridArea=a;g.appendChild(c)});
 b.appendChild(g);b.onclick=()=>{S.mode=m;save();layout()};$('layouts').appendChild(b)});
// links between tabs: a page asks to open the Map (or any tab) at a spot; use a pane already showing it, else the pane that asked
window.addEventListener('message',e=>{const m=e.data;if(!m||m.type!=='zt-open'||!GAMES[m.game]||!GAMES[m.game].tabs.some(x=>x[0]===m.tab))return;
 const n=count(LAYOUTS[S.mode].tree);let i=S.panes.slice(0,n).findIndex(p=>p.g===m.game&&p.t===m.tab);
 if(i<0)i=Math.max(0,panes.findIndex(P=>P&&P.iframe&&P.iframe.contentWindow===e.source));
 const p=S.panes[i],same=p.g===m.game&&p.t===m.tab&&panes[i]&&panes[i].iframe;
 if(!same){p.g=m.game;p.t=m.tab;save();layout()}
 const f=panes[i]&&panes[i].iframe;if(!f)return;
 const send=()=>{try{f.contentWindow.postMessage(Object.assign({type:'zt-goto'},m.goto||{}),'*')}catch(x){}};
 if(same)send();else f.addEventListener('load',()=>setTimeout(send,400),{once:true})});
poll().then(()=>{layout();openGames().forEach(g=>{if(!st[g]||!st[g].built_at)refresh(g)})});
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
            tabs = {g: {'title': v['title'], 'tabs': [t[:3] for t in v['tabs']]} for g, v in games.items()}
            return self.send(200, SHELL.replace('%(games)s', json.dumps(tabs)))
        if u.path == '/api/status':
            return self.send(200, json.dumps({**status(), '_started': STARTED}), 'application/json')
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
        if u.path == '/api/refresh':
            g = parse_qs(u.query).get('game', [''])[0]
            if g in games:
                threading.Thread(target=build, args=(g,), daemon=True).start()
                return self.send(200, '{"ok":true}', 'application/json')
        self.send(404, 'not found', 'text/plain')


def already_running():
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/status', timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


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
