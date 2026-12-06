"""Draws the four shortcut icons (original designs) into icons/*.ico. Needs numpy. Run: python -I make_icons.py"""
import struct, zlib
from pathlib import Path
import numpy as np

HERE = Path(__file__).parent
SIZES = (256, 64, 48, 32, 24, 16)
SS = 4  # supersampling for smooth edges

THEMES = {  # background top, background bottom, symbol, accent (signature palettes; Nintendo publishes no official codes)
    'botw': ((0x1f, 0x6f, 0xa8), (0x0b, 0x24, 0x3d), (0xf4, 0xec, 0xd2), (0x5c, 0xd6, 0xff)),  # Sheikah blue + cyan glow
    'totk': ((0x2f, 0x7a, 0x3e), (0x10, 0x30, 0x1c), (0xf0, 0xcc, 0x63), (0x9c, 0xf0, 0x6a)),  # Zonai green + lime glow
}

def grid(n):
    s = 256.0 / n
    y, x = np.mgrid[0:n, 0:n]
    return (x + 0.5) * s, (y + 0.5) * s

def rounded_rect(X, Y, x0, y0, x1, y1, r):
    cx = np.clip(X, x0 + r, x1 - r); cy = np.clip(Y, y0 + r, y1 - r)
    return ((X - cx) ** 2 + (Y - cy) ** 2 <= r * r) & (X >= x0) & (X <= x1) & (Y >= y0) & (Y <= y1)

def capsule(X, Y, pts, w):
    m = np.zeros(X.shape, bool)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        t = np.clip(((X - ax) * dx + (Y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
        m |= (X - ax - t * dx) ** 2 + (Y - ay - t * dy) ** 2 <= (w / 2) ** 2
    return m

def ellipse(X, Y, cx, cy, rx, ry):
    return ((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2 <= 1

def draw(kind, game, n):
    top, bottom, fg, accent = THEMES[game]
    X, Y = grid(n * SS)
    img = np.zeros((n * SS, n * SS, 4), float)

    def paint(mask, color, alpha=1.0):
        a = mask[..., None] * alpha
        img[..., :3] = img[..., :3] * (1 - a) + np.array(color) / 255 * a
        img[..., 3:] = img[..., 3:] * (1 - a) + a

    t = (Y / 256)[..., None]
    bg = rounded_rect(X, Y, 8, 8, 248, 248, 52)
    grad = np.array(top) / 255 * (1 - t) + np.array(bottom) / 255 * t
    img[..., :3] = np.where(bg[..., None], grad, 0)
    img[..., 3] = bg
    paint(rounded_rect(X, Y, 8, 8, 248, 248, 52) & ~rounded_rect(X, Y, 14, 14, 242, 242, 47), accent, 0.35)  # rim

    if kind == 'progress':
        for i, yy in enumerate((76, 128, 180)):
            done = i < 2
            box = rounded_rect(X, Y, 48, yy - 20, 88, yy + 20, 9)
            inner = rounded_rect(X, Y, 55, yy - 13, 81, yy + 13, 5)
            paint(box, fg)
            if not done:
                paint(inner, bottom)
            else:
                paint(capsule(X, Y, [(56, yy + 1), (66, yy + 11), (84, yy - 12)], 9), bottom)
            paint(capsule(X, Y, [(108, yy), (206 - (40 if i == 1 else 0), yy)], 15), fg if not done else accent)
    else:  # cooking pot
        paint(capsule(X, Y, [(96, 92), (88, 74), (98, 58), (90, 40)], 10), fg, 0.85)
        paint(capsule(X, Y, [(132, 92), (124, 72), (134, 54), (126, 34)], 10), fg, 0.85)
        paint(capsule(X, Y, [(168, 92), (160, 74), (170, 58), (162, 40)], 10), fg, 0.85)
        bowl = ellipse(X, Y, 128, 136, 84, 78) & (Y >= 128)
        paint(bowl, fg)
        paint(rounded_rect(X, Y, 34, 112, 222, 134, 11), fg)  # rim
        paint(capsule(X, Y, [(28, 150), (44, 150)], 16), fg)  # handles
        paint(capsule(X, Y, [(212, 150), (228, 150)], 16), fg)
        paint(capsule(X, Y, [(84, 168), (172, 168)], 9), accent, 0.9)  # band
        paint(rounded_rect(X, Y, 70, 212, 186, 222, 5), accent, 0.7)  # flame base

    small = img.reshape(n, SS, n, SS, 4).mean(axis=(1, 3))
    rgb = np.where(small[..., 3:] > 0, small[..., :3] / np.maximum(small[..., 3:], 1e-6) * 1.0, 0)  # un-premultiply
    rgb = np.clip(small[..., :3] / np.maximum(small[..., 3:], 1e-6), 0, 1)
    out = np.concatenate([rgb, small[..., 3:]], axis=-1)
    return (out * 255 + 0.5).astype(np.uint8)

def png(rgba):
    h, w, _ = rgba.shape
    raw = b''.join(b'\x00' + rgba[y].tobytes() for y in range(h))
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

def ico(images):
    head = struct.pack('<HHH', 0, 1, len(images))
    entries, data, off = b'', b'', 6 + 16 * len(images)
    for n, blob in images:
        entries += struct.pack('<BBBBHHII', n % 256, n % 256, 0, 0, 1, 32, len(blob), off)
        data += blob; off += len(blob)
    return head + entries + data

if __name__ == '__main__':
    out = HERE / 'icons'
    out.mkdir(exist_ok=True)
    for game in ('botw', 'totk'):
        for kind in ('progress', 'cooking'):
            imgs = [(n, png(draw(kind, game, n))) for n in SIZES]
            (out / f'{game}-{kind}.ico').write_bytes(ico(imgs))
            (out / f'{game}-{kind}.png').write_bytes(imgs[0][1])
            print(out / f'{game}-{kind}.ico')
