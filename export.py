"""Open botwcooking.com with the inventory from your newest Savage Wind (BotW) or TotK recomp save.
usage: python -I export.py botw|totk [--print]   (paths come from config.json, written by setup.py)

The site remembers the game (BotW/TotK) in browser storage and its links can't set it, so this opens a small
local page (cooking-<game>.html) that sets the game and the bag, then runs the real site's script from
botwcooking.com. --print only prints the plain share link."""
import json, sys, urllib.request, webbrowser
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
ITEMS_URL = 'https://raw.githubusercontent.com/SGrondin/botwr/main/src/recipes/items.ml'
SITE = 'https://botwcooking.com'

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>BOTW Cooking (%(game)s, from your save)</title>
<link rel="stylesheet" href="%(site)s/style.css">
<link rel="icon" href="%(site)s/favicon.png" sizes="32x32">
<style>@font-face{font-family:'Hylia';src:url(data:font/otf;base64,%(font)s) format('opentype');font-display:fallback}
.loading{display:flex;justify-content:center;align-items:center;height:100vh}
/* dark mode to match the other Zelda Tools tabs, laid over the site's Bootstrap styling */
:root{color-scheme:dark;--zt-bg:#14171a;--zt-card:#1d2226;--zt-line:#2c3338;--zt-text:#e8e6df;--zt-dim:#9aa3a8}
html,body{background:var(--zt-bg)!important;color:var(--zt-text)!important}
.list-group-item,.card,.modal-content,.dropdown-menu,.popover,.toast,.accordion-item,.accordion-button,.offcanvas{background-color:var(--zt-card)!important;color:var(--zt-text)!important;border-color:var(--zt-line)!important}
.input-group-text,.bg-white,.bg-light{background-color:var(--zt-card)!important;color:var(--zt-text)!important;border-color:var(--zt-line)!important}
.form-control,.form-select{background-color:var(--zt-bg)!important;color:var(--zt-text)!important;border-color:var(--zt-line)!important}
.form-control::placeholder{color:var(--zt-dim)}
.form-check-input:not(:checked):not(.bg-secondary){background-color:var(--zt-bg);border-color:#4a545a}
.border,.border-1,.border-top,.border-bottom,.border-start,.border-end,.list-group,.card-header,.card-footer,.modal-header,.modal-footer{border-color:var(--zt-line)!important}
hr{border-color:var(--zt-line);opacity:1}
.table{--bs-table-bg:transparent;--bs-table-striped-bg:rgba(255,255,255,.03);--bs-table-hover-bg:rgba(255,255,255,.05);color:var(--zt-text)!important;border-color:var(--zt-line)!important}
.text-dark,.text-body{color:var(--zt-text)!important}.text-muted,.text-secondary{color:var(--zt-dim)!important}
.btn-close{filter:invert(1) grayscale(1) brightness(2)}
.btn-outline-secondary{color:#a9c4c7;border-color:#5b7377}.btn-outline-secondary:hover{background:#2f3a40;color:var(--zt-text)}
a{color:#8fc0d8}</style>
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.0.0-beta2/dist/js/bootstrap.bundle.min.js"
 integrity="sha384-b5kHyXgcpbZJO/tY9Ul7kGkf1S0CWuKcCD38l8YkeH8z8QjE0GmW1gYU5S9FOnJ0" crossorigin="anonymous"></script>
<script>
localStorage.setItem('game', '%(game)s');
history.replaceState(null, '', location.pathname + '#%(fragment)s');
</script></head>
<body><div id="main"><div class="loading">Loading...</div></div>
<script src="%(site)s/app.js"></script></body></html>
"""

def items_ml():
    """botwcooking.com's own item list (its link format numbers items in this order). Downloaded once."""
    p = HERE / 'items.ml'
    if not p.exists():
        with urllib.request.urlopen(ITEMS_URL, timeout=30) as r:
            p.write_bytes(r.read())
    return p

def font_b64():
    """The site's Hylia font, built into the page: a page opened from disk can't load fonts from another site."""
    import base64
    p = HERE / 'HyliaSerifBeta-Regular.otf'
    if not p.exists():
        with urllib.request.urlopen(SITE + '/HyliaSerifBeta-Regular.otf', timeout=30) as r:
            p.write_bytes(r.read())
    return base64.b64encode(p.read_bytes()).decode()

def newest(root, name):
    found = list(Path(root).rglob(name))
    if not found:
        raise SystemExit(f'No {name} found under {root}. Save in the game first.')
    return max(found, key=lambda p: p.stat().st_mtime)

def link_for(game, cfg):
    folder = Path(cfg[game])
    if game == 'botw':
        import botw_inv
        sav = newest(folder / 'save', 'game_data.sav')
        return sav, botw_inv.build(sav, folder / 'extracted' / 'romfs', items_ml())
    import totk_inv
    sav = newest(folder / 'profile' / 'save', 'progress.sav')
    return sav, totk_inv.build(sav, folder / 'romfs', items_ml())

def launcher(game, link):
    page = HERE / f'cooking-{game}.html'
    page.write_text(PAGE % {'game': game.upper(), 'site': SITE, 'fragment': link.split('#', 1)[1], 'font': font_b64()}, encoding='utf-8')
    return page

if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'totk').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    sav, (summary, link) = link_for(game, cfg)
    print(f'Read {sav}\n{summary}\n{link}')
    if '--print' not in sys.argv:
        page = launcher(game, link)
        if '--no-open' not in sys.argv:  # --no-open: just write cooking-<game>.html (the Zelda Tools app uses this)
            webbrowser.open(page.as_uri())
