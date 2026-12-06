"""Minimal BYML reader (Nintendo binary YAML: BotW Switch v2/v3, TotK v7). Read-only."""
import struct

def parse(d):
    if d[:2] == b'YB':
        e = '<'
    elif d[:2] == b'BY':
        e = '>'
    else:
        raise ValueError('not BYML')
    u32 = lambda o: struct.unpack_from(e + 'I', d, o)[0]
    u24 = lambda o: int.from_bytes(d[o:o + 3], 'little' if e == '<' else 'big')

    def strtab(off):
        if not off:
            return []
        n = u24(off + 1)
        return [d[off + u32(off + 4 + i * 4):d.index(0, off + u32(off + 4 + i * 4))].decode('utf-8', 'replace')
                for i in range(n)]

    keys = strtab(u32(4))
    strs = strtab(u32(8))
    root = u32(12)

    def value(t, raw, at):
        if t == 0xA0: return strs[raw]
        if t in (0xC0, 0xC1, 0xC8, 0xA1): return node(raw) if t != 0xA1 else raw
        if t == 0xD0: return bool(raw)
        if t == 0xD1: return struct.unpack(e + 'i', struct.pack(e + 'I', raw))[0]
        if t == 0xD2: return struct.unpack(e + 'f', struct.pack(e + 'I', raw))[0]
        if t == 0xD3: return raw
        if t in (0xD4, 0xD5, 0xD6):  # 64-bit, stored at offset raw
            fmt = {0xD4: 'q', 0xD5: 'Q', 0xD6: 'd'}[t]
            return struct.unpack_from(e + fmt, d, raw)[0]
        if t == 0xFF: return None
        return raw

    def node(off):
        t = d[off]
        n = u24(off + 1)
        if t == 0xC0:  # array
            types = d[off + 4:off + 4 + n]
            base = off + 4 + ((n + 3) & ~3)
            return [value(types[i], u32(base + i * 4), base + i * 4) for i in range(n)]
        if t == 0xC1:  # hash (dict)
            out = {}
            for i in range(n):
                p = off + 4 + i * 8
                k = u24(p); vt = d[p + 3]
                out[keys[k]] = value(vt, u32(p + 4), p + 4)
            return out
        if t == 0xA0:
            return strs[n]
        raise ValueError(f'node type {t:#x} at {off:#x}')

    return node(root) if root else None
