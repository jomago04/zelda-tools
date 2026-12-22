"""Map tiles for the built-in maps, decoded from your own game files (nothing from the games ships in this repo).

Both games split the world into a 12 x 10 grid of squares, 1000 world units each (x -6000..6000, z -5000..5000),
and store every square at four sizes, which we use as zoom levels:
  level 0: 135 px   level 1: 300 px   level 2: 840 px   level 3: 3000 px

BotW: UI/MapTex/MainField/MapTex{3,2,1,''}_<col>-<row>.sbmaptex   (cols Z A B ... K, rows 0..9; Yaz0 -> BNTX)
TotK: UI/Map/MainField/<layer>_<cc>-<rr>_<0N>_<flags>.bntx.zs     (layer S sky, G surface, U depths; 03..00 = levels 0..3)
      A TotK square comes in variants, one letter per area that changes during the story (F unexplored, T explored,
      _A/_B sub-states). We show the explored map: the most T's, then the most specific variant.

tile_png() writes map-cache/<game>/<layer>/<level>/<col>-<row>.png on first use and reuses it after that.
"""
import json, struct, sys, threading, zlib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
CACHE = HERE / 'map-cache'
LEVELS = 4
BOTW_COLS = 'ZABCDEFGHIJK'
BOTW_SET = {0: 'MapTex3', 1: 'MapTex2', 2: 'MapTex1', 3: 'MapTex'}
TOTK_LOD = {0: '03', 1: '02', 2: '01', 3: '00'}
TOTK_LAYERS = {'sky': 'S', 'surface': 'G', 'depths': 'U'}
_lock = threading.Lock()
_games = {}


def _cfg():
    return json.loads((HERE / 'config.json').read_text())


def _botw_raw(level, col, row):
    from botw_armor import yaz0
    p = Path(_cfg()['botw']) / 'extracted' / 'romfs' / 'UI' / 'MapTex' / 'MainField' / f'{BOTW_SET[level]}_{BOTW_COLS[col]}-{row}.sbmaptex'
    return yaz0(p.read_bytes()) if p.exists() else None


def _totk_game():
    if 'totk' not in _games:
        from fuse import Game
        g = Game(_cfg()['totk'])
        names = {}
        for p in g.files:
            if p.startswith('UI/Map/MainField/') and p.endswith('.bntx.zs'):
                names.setdefault(p.split('/')[-1][:-len('.bntx.zs')], p)
        _games['totk'] = (g, names)
    return _games['totk']


def _totk_pick(cands):
    """the explored map: most T flags, then the most specific variant (T_A_A over T_A), then B over A"""
    def key(n):
        parts = n.split('_')
        flags = parts[3] if len(parts) > 3 else ''
        return (flags.count('T'), len(parts), n)
    return max(cands, key=key)


def _totk_raw(layer, level, col, row):
    g, names = _totk_game()
    prefix = f'{TOTK_LAYERS[layer]}_{col:02d}-{row:02d}_{TOTK_LOD[level]}'
    cands = [n for n in names if n == prefix or n.startswith(prefix + '_')]
    if not cands:
        return None
    return g.unz(g.read(names[_totk_pick(cands)]))


def _png(w, h, bgra):
    """full-size RGBA PNG (no resampling: the browser scales)"""
    px = bytearray(bgra)
    px[0::4], px[2::4] = bgra[2::4], bgra[0::4]
    stride = w * 4
    raw = b''.join(b'\0' + bytes(px[y * stride:(y + 1) * stride]) for y in range(h))
    chunk = lambda t, b: struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def tile_png(game, layer, level, col, row):
    """path of the cached PNG for one grid square, building it if needed; None when the game has no such square"""
    if not (0 <= level < LEVELS and 0 <= col < 12 and 0 <= row < 10):
        return None
    if game == 'botw':
        layer = 'surface'
    elif layer not in TOTK_LAYERS:
        return None
    out = CACHE / game / layer / str(level) / f'{col}-{row}.png'
    if out.exists():
        return out
    from icons_tex import decode_bntx
    with _lock:  # one decode at a time keeps memory sane on the 3000 px squares
        if out.exists():
            return out
        d = _botw_raw(level, col, row) if game == 'botw' else _totk_raw(layer, level, col, row)
        if d is None:
            return None
        w, h, px = decode_bntx(d)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix('.tmp')
        tmp.write_bytes(_png(w, h, px))
        tmp.replace(out)
    return out


def available(game):
    """True when this game's map tiles can be read (game set up and its map files present)"""
    try:
        if game == 'botw':
            return _botw_raw(0, 6, 5) is not None
        return _totk_raw('surface', 0, 6, 5) is not None
    except Exception:  # noqa: BLE001
        return False


if __name__ == '__main__':  # warm the cache for the small levels: python -I map_tiles.py botw|totk
    import time
    game = sys.argv[1] if len(sys.argv) > 1 else 'botw'
    layers = ['surface'] if game == 'botw' else list(TOTK_LAYERS)
    t = time.time()
    n = 0
    for layer in layers:
        for level in (0, 1, 2):
            for c in range(12):
                for r in range(10):
                    n += bool(tile_png(game, layer, level, c, r))
    print(f'{game}: {n} tiles in {time.time() - t:.1f}s -> {CACHE / game}')
