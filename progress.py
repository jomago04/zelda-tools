"""Open your completion checklist for BotW (Savage Wind) or TotK, read from your newest save.
usage: python -I progress.py botw|totk [--no-open]   (game folders come from config.json, written by setup.py)

For a page that refreshes itself after each save, use the Zelda Tools app (hub.py), which runs this for you."""
import json, sys, time, webbrowser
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
    if game == 'botw':
        extra = t.blood_moon_card(sav)  # the blood moon timer card
    else:
        extra = ''
        try:  # TotK has no timer in the save: what you've killed, and an estimate learned from your saves
            import totk_moon, world_index
            extra = totk_moon.card(totk_moon.info(sav, world_index.get('totk'), world_index.ids('totk')))
        except Exception:  # noqa: BLE001
            pass
    from progress_icons import progress_icons  # pictures from the game files; the page works without them
    pics = progress_icons(game, folder, cat)
    import map_tiles  # the built-in map needs the game's map files; without them the page just has no map
    d, n = report.write(out, title, cat, t.check(cat, sav), sav, t.ORDER, url, extra, pics, game, map_tiles.available(game))
    return out, sav, d, n

def make_retrying(game, cfg, tries=3):
    """the game may be halfway through writing the save: try again a moment later"""
    for attempt in range(tries):
        try:
            return make(game, cfg)
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(0.5)

if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'totk').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    out, sav, d, n = make_retrying(game, cfg)
    print(f'Read {sav}\n{d} of {n} tracked things done ({100 * d / max(n, 1):.1f}%)\n{out}')
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
