"""Things several pages share, built once before the pages (the app builds pages side by side, and they mustn't all
write these files at the same time): the collectibles catalog, the world index and the shop list. Instant when
they're already up to date.
usage: python -I prep.py botw|totk"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(game):
    cfg = json.loads((HERE / 'config.json').read_text())
    if game == 'botw':
        import botw_track as t
    else:
        import totk_track as t
    t.catalog(Path(cfg[game]), HERE / f'catalog-{game}.json')
    import world_index
    world_index.get(game)
    import shops
    shops.get(game)


if __name__ == '__main__':
    main(sys.argv[1])
    print('ok')
