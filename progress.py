"""Open your completion checklist for BotW (Savage Wind) or TotK, read from your newest save.
usage: python -I progress.py botw|totk [--no-open]   (game folders come from config.json, written by setup.py)"""
import json, sys, webbrowser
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
    d, n = report.write(out, title, cat, t.check(cat, sav), sav, t.ORDER, url)
    return out, sav, d, n

if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'totk').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    out, sav, d, n = make(game, cfg)
    print(f'Read {sav}\n{d} of {n} tracked things done ({100 * d / max(n, 1):.1f}%)\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
