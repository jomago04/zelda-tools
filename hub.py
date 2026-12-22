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
        ('fuse', 'Fuse planner', 'totk-fuse.html', ['fuse.py', '--no-open']),
        ('armor', 'Armor upgrades', 'totk-armor.html', ['armor.py', '--no-open']),
        ('cooking', 'Cooking', 'cooking-totk.html', ['export.py', 'totk', '--no-open']),
    ]},
    'botw': {'title': 'Breath of the Wild', 'saves': ('save', 'game_data.sav'), 'tabs': [
        ('progress', 'Progress', 'botw-progress.html', ['progress.py', 'botw', '--no-open']),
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
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--warn:#e7a07f}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif;display:flex;flex-direction:column}
.bar{display:flex;align-items:center;gap:16px;padding:10px 18px;border-bottom:1px solid var(--line);background:#171b1e;flex-wrap:wrap}
.brand{font-weight:700;font-size:17px;letter-spacing:.2px;margin-right:4px}
.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{background:var(--card);color:var(--dim);border:0;padding:6px 13px;cursor:pointer;font:inherit;font-size:14px}
.seg button.on{background:#2f3a40;color:var(--text)}
.tabs{display:flex;gap:2px}.tabs button{background:none;border:0;border-bottom:2px solid transparent;color:var(--dim);
 padding:7px 12px;cursor:pointer;font:inherit;font-size:14px}.tabs button:hover{color:var(--text)}
.tabs button.on{color:var(--text);border-bottom-color:var(--gold)}.tabs button.err{color:var(--warn)}
.right{margin-left:auto;display:flex;align-items:center;gap:12px}
.save{color:var(--dim);font-size:13px;text-align:right}.save b{color:var(--text);font-weight:600}
.dot{width:8px;height:8px;border-radius:50%;background:var(--good);display:inline-block;margin-right:6px;vertical-align:1px}
.dot.stale{background:var(--gold)}.dot.busy{background:var(--gold);animation:p 1s infinite}@keyframes p{50%{opacity:.3}}
.btn{background:#2f3a40;color:var(--text);border:1px solid var(--line);border-radius:7px;padding:6px 14px;cursor:pointer;font:inherit;font-size:14px}
.btn:hover{background:#38454c}.btn.hot{background:#4a4228;border-color:#7a6a34}.btn:disabled{opacity:.6;cursor:default}
label.auto{color:var(--dim);font-size:13px;display:flex;align-items:center;gap:5px;cursor:pointer;user-select:none}
.msg{padding:6px 18px;font-size:13px;color:var(--warn);background:#2a211d;border-bottom:1px solid var(--line);display:none}
main{flex:1;position:relative}iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:var(--bg)}
iframe.hide{display:none}
.empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--dim)}
</style></head><body>
<div class="bar"><span class="brand">Zelda Tools</span><div class="seg" id="games"></div><div class="tabs" id="tabs"></div>
<div class="right"><div class="save" id="save"></div>
<label class="auto" title="Rebuild by itself a few seconds after the game saves"><input type="checkbox" id="auto"> Auto</label>
<button class="btn" id="refresh">Refresh</button></div></div>
<div class="msg" id="msg"></div>
<main id="main"><div class="empty" id="empty">Building your pages...</div></main>
<script>
const GAMES=%(games)s;
const frames={};let game=null,tab=null,st={},seen={};
const $=id=>document.getElementById(id);
const auto=$('auto');auto.checked=localStorage.getItem('hubAuto')!=='0';auto.onchange=()=>localStorage.setItem('hubAuto',auto.checked?'1':'0');
function frame(g,t){const k=g+'/'+t;if(!frames[k]){const f=document.createElement('iframe');f.className='hide';
 f.src='/p/'+GAMES[g].tabs.find(x=>x[0]===t)[2]+'?v='+(st[g]?st[g].built_at:0);f.dataset.v=st[g]?st[g].built_at:0;$('main').appendChild(f);frames[k]=f}return frames[k]}
function show(g,t){game=g;tab=t||localStorage.getItem('hubTab_'+g)||GAMES[g].tabs[0][0];
 if(!GAMES[g].tabs.some(x=>x[0]===tab))tab=GAMES[g].tabs[0][0];
 localStorage.setItem('hubGame',g);localStorage.setItem('hubTab_'+g,tab);location.hash=g+'/'+tab;
 $('games').querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.dataset.g===g));
 $('tabs').innerHTML='';GAMES[g].tabs.forEach(([k,label])=>{const b=document.createElement('button');b.textContent=label;b.dataset.t=k;
  b.classList.toggle('on',k===tab);if(st[g]&&st[g].errors[k])b.classList.add('err');b.onclick=()=>show(g,k);$('tabs').appendChild(b)});
 if(!st[g]||!st[g].built_at){render();return}
 $('empty').style.display='none';
 const f=frame(g,tab);if(+f.dataset.v!==st[g].built_at){keep(f);f.dataset.v=st[g].built_at;f.src='/p/'+GAMES[g].tabs.find(x=>x[0]===tab)[2]+'?v='+st[g].built_at}
 Object.values(frames).forEach(x=>x.classList.toggle('hide',x!==f));render()}
function keep(f){try{const y=f.contentWindow.scrollY;f.addEventListener('load',()=>{try{f.contentWindow.scrollTo(0,y)}catch(e){}},{once:true})}catch(e){}}
function render(){const s=st[game];if(!s)return;const busy=s.building,stale=s.stale&&!busy;
 $('save').innerHTML='<span class="dot'+(busy?' busy':stale?' stale':'')+'"></span>'+(busy?'Reading save...':stale?'New save, not shown yet':'Up to date')
  +'<br><b>'+(s.slot||'')+'</b> saved '+s.saved;
 $('refresh').disabled=busy;$('refresh').textContent=busy?'Reading...':'Refresh';$('refresh').classList.toggle('hot',stale);
 const errs=Object.entries(s.errors);$('msg').style.display=errs.length?'block':'none';
 $('msg').textContent=errs.map(([k,v])=>GAMES[game].tabs.find(x=>x[0]===k)[1]+' could not be built: '+v).join('  |  ');
 if(!s.built_at){$('empty').style.display='flex';$('empty').textContent=busy?'Building your pages from your save...':'No pages yet. Press Refresh.'}}
async function refresh(g){await fetch('/api/refresh?game='+(g||game),{method:'POST'});poll()}
$('refresh').onclick=()=>refresh();
let started=null;
async function poll(){try{st=await (await fetch('/api/status')).json()}catch(e){$('save').textContent='Zelda Tools stopped. Run it again.';return}
 if(started&&st._started!==started){location.reload();return}started=st._started;delete st._started;
 for(const g in st){const s=st[g];
  if(s.built_at&&seen[g]!==s.built_at){seen[g]=s.built_at;if(g===game)show(game,tab)}
  if(auto.checked&&s.stale&&!s.building&&s.save_age>4)refresh(g)}
 if(game&&!frames[game+'/'+tab]&&st[game].built_at)show(game,tab);render()}
Object.keys(GAMES).forEach(g=>{const b=document.createElement('button');b.textContent=g==='totk'?'TotK':'BotW';b.title=GAMES[g].title;b.dataset.g=g;b.onclick=()=>show(g);$('games').appendChild(b)});
const h=location.hash.slice(1).split('/');
poll().then(()=>show(GAMES[h[0]]?h[0]:(GAMES[localStorage.getItem('hubGame')]?localStorage.getItem('hubGame'):Object.keys(GAMES)[0]),h[1]));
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
