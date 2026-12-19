"""Open your completion checklist for BotW (Savage Wind) or TotK, read from your newest save.
usage: python -I progress.py botw|totk [--no-open]   (game folders come from config.json, written by setup.py)

The page is served from this PC only (127.0.0.1) and rebuilt from your newest save every time it loads, so
refreshing the browser shows your latest progress. The little server keeps running in the background until you
sign out; clicking the shortcut again reuses it. --no-open just writes the page to a file and exits."""
import json, sys, threading, time, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import report  # noqa: E402

def make(game, cfg):
    folder = Path(cfg[game])
    out = HERE / f'{game}-progress.html'
    if game == 'botw':
        import botw_track as t
        cat = t.catalog(folder, HERE / 'catalog-botw.json')
        title, url = 'Breath of the Wild', 'https://objmap.zeldamods.org/#/map/z7,{x},{z}'
    else:
        import totk_track as t
        cat = t.catalog(folder, HERE / 'catalog-totk.json')
        title, url = 'Tears of the Kingdom', 'https://objmap-totk.zeldamods.org/#/map/z7,{x},{z}{layer}'
    sav = t.newest_save(folder)
    extra = t.blood_moon_card(sav) if game == 'botw' else ''
    d, n = report.write(out, title, cat, t.check(cat, sav), sav, t.ORDER, url, extra)
    return out, sav, d, n

PORT = 47615
URL = f'http://127.0.0.1:{PORT}/'
HELLO = b'zelda-tools-progress'
LOCK = threading.Lock()

def load_cfg():
    return json.loads((HERE / 'config.json').read_text())

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        game = self.path.split('?')[0].strip('/').lower()
        if game == 'hello':
            return self.reply(200, HELLO, 'text/plain')
        if game not in ('botw', 'totk'):
            return self.reply(404, b'Not found', 'text/plain')
        for attempt in range(3):  # the game may be halfway through writing the save
            try:
                with LOCK:
                    body = make(game, load_cfg())[0].read_bytes()
                return self.reply(200, body, 'text/html; charset=utf-8')
            except (Exception, SystemExit) as e:
                err = e
                time.sleep(0.5)
        self.reply(500, f'Could not read your progress: {err!r}\nTry refreshing in a moment.'.encode(),
                   'text/plain; charset=utf-8')

    def reply(self, code, body, kind):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass  # pythonw has no console to log to

class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows, reuse would let two servers share the port
    daemon_threads = True

def already_running():
    try:
        with urllib.request.urlopen(URL + 'hello', timeout=2) as r:
            return r.read() == HELLO
    except OSError:
        return False

def serve(game, page):
    """Open the live page, starting the server if it isn't up yet."""
    try:
        server = Server(('127.0.0.1', PORT), Handler)
    except OSError:
        # port taken: by our own server (reuse it) or by something else (open the plain file instead)
        webbrowser.open(URL + game if already_running() else page.as_uri())
        return
    webbrowser.open(URL + game)
    server.serve_forever()

if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'totk').lower()
    cfg = load_cfg()
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    out, sav, d, n = make(game, cfg)
    print(f'Read {sav}\n{d} of {n} tracked things done ({100 * d / max(n, 1):.1f}%)\n{out}')
    if '--no-open' not in sys.argv:
        serve(game, out)
