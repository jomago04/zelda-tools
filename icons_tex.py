"""Item and armor icons from the game files (mod first, like fuse.py), cached as small PNGs in icon-cache/.
TotK stores them as Switch textures (BNTX, ASTC 4x4, block-linear swizzled); texture2ddecoder (in vendor/) decodes ASTC."""
import struct, sys, zlib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / 'vendor'))
CACHE = HERE / 'icon-cache'
SIZE = 64
BC = {0x1a: (8, 'decode_bc1'), 0x1b: (16, 'decode_bc2'), 0x1c: (16, 'decode_bc3'), 0x1d: (8, 'decode_bc4'),
      0x1e: (16, 'decode_bc5'), 0x20: (16, 'decode_bc7')}
ASTC = {0x2d: (4, 4), 0x2e: (5, 4), 0x2f: (5, 5), 0x30: (6, 5), 0x31: (6, 6), 0x32: (8, 5), 0x33: (8, 6), 0x34: (8, 8),
        0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8), 0x38: (10, 10), 0x39: (12, 10), 0x3a: (12, 12)}  # the TotK map tiles use 12x12


def deswizzle(data, bw, bh, bpp, block_height):
    """Tegra X1 block-linear -> linear, in units of compressed blocks"""
    gobs_w = -(-bw * bpp // 64)
    out = bytearray(bw * bh * bpp)
    for y in range(bh):
        row_base = (y // (8 * block_height)) * 512 * block_height * gobs_w + ((y % (8 * block_height)) // 8) * 512 \
            + ((y % 8) // 2) * 64 + (y % 2) * 16
        for x in range(bw):
            xb = x * bpp
            a = row_base + (xb // 64) * 512 * block_height + ((xb % 64) // 32) * 256 + ((xb % 32) // 16) * 32 + (xb % 16)
            o = (y * bw + x) * bpp
            out[o:o + bpp] = data[a:a + bpp]
    return bytes(out)


def decode_bntx(d):
    """first texture of a BNTX file (or of a BNTX inside another file, like BotW's .sbitemico) -> (width, height, BGRA)"""
    import texture2ddecoder
    i = d.find(b'BRTI')
    base = max(d.rfind(b'BNTX', 0, i), 0)  # offsets inside a BNTX count from its own start
    fmt = struct.unpack_from('<I', d, i + 0x1c)[0] >> 8
    w, h = struct.unpack_from('<II', d, i + 0x24)
    bhl = struct.unpack_from('<I', d, i + 0x34)[0]
    ptrs = struct.unpack_from('<Q', d, i + 0x70)[0]
    data_off = base + struct.unpack_from('<Q', d, base + ptrs)[0]
    if fmt in (0x0b, 0x0c):  # uncompressed 8-bit RGBA / BGRA (BotW icons)
        lin = deswizzle(d[data_off:], w, h, 4, 1 << bhl)
        if fmt == 0x0b:
            px = bytearray(lin)
            px[0::4], px[2::4] = lin[2::4], lin[0::4]
            lin = bytes(px)
        return w, h, lin
    if fmt in ASTC:
        kw, kh = ASTC[fmt]
        lin = deswizzle(d[data_off:], -(-w // kw), -(-h // kh), 16, 1 << bhl)
        return w, h, texture2ddecoder.decode_astc(lin, w, h, kw, kh)
    if fmt in BC:
        bpp, fn = BC[fmt]
        lin = deswizzle(d[data_off:], -(-w // 4), -(-h // 4), bpp, 1 << bhl)
        return w, h, getattr(texture2ddecoder, fn)(lin, w, h)
    raise ValueError(f'texture format {fmt:#x} not handled')


def png(w, h, bgra, size=SIZE):
    """box-downscale to size x size and write an RGBA PNG"""
    rows = []
    for y in range(size):
        row = bytearray([0])
        y0, y1 = y * h // size, (y + 1) * h // size
        for x in range(size):
            x0, x1 = x * w // size, (x + 1) * w // size
            acc = [0, 0, 0, 0]
            for yy in range(y0, y1):
                o = (yy * w + x0) * 4
                px = bgra[o:o + (x1 - x0) * 4]
                for k in range(0, len(px), 4):
                    a = px[k + 3]
                    acc[0] += px[k + 2] * a; acc[1] += px[k + 1] * a; acc[2] += px[k] * a; acc[3] += a
            n = (y1 - y0) * (x1 - x0)
            a = acc[3]
            row += bytes((acc[0] // a, acc[1] // a, acc[2] // a, a // n) if a else (0, 0, 0, 0))
        rows.append(bytes(row))
    raw = zlib.compress(b''.join(rows), 9)
    chunk = lambda t, b: struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', raw) + chunk(b'IEND', b''))


def icons(game, actors):
    """actor -> relative PNG path for the ones that have an icon (cached; the mod's own icon wins)"""
    tag = getattr(game, 'icon_tag', 'totk')  # each game has its own folder: both have an Armor_001_Head
    folder = CACHE / tag
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for a in sorted(set(actors)):
        p = folder / f'{a}.png'
        if not p.exists():
            d = None
            alias = getattr(game, 'aliases', dict)().get(a)  # icon may be under the world actor's name
            for name in (a, alias) if alias else (a,):
                try:
                    d = game.icon_bytes(name) if hasattr(game, 'icon_bytes') else game.file(f'UI/Tex/Icon/{name}.bntx.zs')[0]
                except Exception:  # noqa: BLE001  (no icon under this name)
                    d = None
                if d:
                    break
            if not d:
                continue
            try:
                p.write_bytes(png(*decode_bntx(d)))
            except Exception:  # noqa: BLE001
                continue
        out[a] = f'icon-cache/{tag}/{a}.png'
    return out
