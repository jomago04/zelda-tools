"""Minimal AAMP v2 reader (BotW Switch parameter archives: .bgparamlist, .brecipe, .bshop ...). Read-only.
parse(data) -> nested dict: {'objects': {name_or_crc: {param: value}}, 'lists': {name_or_crc: {...}}}.
Names are CRC32 hashes in the file; pass the names you expect (names=[...]) to get them back as text."""
import struct
import zlib

TYPES_STR = {7, 8, 14, 20}  # String32, String64, String256, StringRef


def crc(name):
    return zlib.crc32(name.encode())


def parse(d, names=()):
    if d[:4] != b'AAMP':
        raise ValueError('not AAMP')
    lookup = {crc(n): n for n in names}
    key = lambda h: lookup.get(h, h)
    u16 = lambda o: struct.unpack_from('<H', d, o)[0]
    u32 = lambda o: struct.unpack_from('<I', d, o)[0]
    pio_off = u32(0x14)
    root = 0x30 + pio_off

    def cstr(o):
        return d[o:d.index(b'\0', o)].decode('utf-8', 'replace')

    def value(o, t):
        if t == 0:
            return u32(o) != 0
        if t == 1:
            return struct.unpack_from('<f', d, o)[0]
        if t == 2:
            return struct.unpack_from('<i', d, o)[0]
        if t == 16:
            return u32(o)
        if t in TYPES_STR:
            return cstr(o)
        if t in (3, 4, 5, 6, 15):
            n = {3: 2, 4: 3, 5: 4, 6: 4, 15: 4}[t]
            return struct.unpack_from('<%df' % n, d, o)
        return None  # curves and buffers: not needed here

    def obj(o):
        po, n = u16(o + 4) * 4 + o, u16(o + 6)
        out = {}
        for i in range(n):
            p = po + i * 8
            h, raw = u32(p), u32(p + 4)
            out[key(h)] = value(p + (raw & 0xFFFFFF) * 4, raw >> 24)
        return out

    def lst(o):
        lo, ln, oo, on = u16(o + 4) * 4 + o, u16(o + 6), u16(o + 8) * 4 + o, u16(o + 10)
        return {'lists': {key(u32(lo + i * 12)): lst(lo + i * 12) for i in range(ln)},
                'objects': {key(u32(oo + i * 8)): obj(oo + i * 8) for i in range(on)}}

    return lst(root)
