"""BotW (Switch 1.6+/Savage Wind) save -> botwcooking.com #inv- link.
usage: python -I botw_inv.py <game_data.sav> <romfs dir> <botwr items.ml> [decode <b64>]"""
import base64, re, struct, sys, zlib
from pathlib import Path

# ---------- botwr glossary order (items.ml, ppx_compare = declaration order) ----------
def glossary(items_ml):
    src = Path(items_ml).read_text()
    def block(name):
        m = re.search(r'type %s =(.*?)\[@@deriving' % name, src, re.S)
        body = re.sub(r'\(\*.*?\*\)', '', m.group(1), flags=re.S)
        return [l.strip()[1:].strip() for l in body.splitlines() if l.strip().startswith('|')]
    subs = {k: block(k) for k in ('monster_horn', 'monster_fang', 'monster_guts', 'dragon')}
    out = []
    for c in block('t'):
        parts = c.split()
        if len(parts) == 1:
            out.append(c)
        else:
            for s in subs[parts[2]]:
                out.append(f'{parts[0]} {s}')
    return out

def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def key_for(entry):
    # "Dragon_scales Dinraal" -> "dinraalsscale"; "Monster_horn Keese_wing" -> "keesewing"
    if entry.startswith('Dragon_'):
        kind, who = entry.split()
        part = {'Dragon_scales': 'scale', 'Dragon_claws': 'claw', 'Dragon_fangs': 'fang', 'Dragon_horns': 'horn'}[kind]
        return norm(f"{who}'s {part}")
    return norm(entry.split()[-1])

# ---------- containers ----------
def yaz0(d):
    if d[:4] != b'Yaz0':
        return d
    size = struct.unpack_from('>I', d, 4)[0]
    out = bytearray(); i = 16
    while len(out) < size:
        code = d[i]; i += 1
        for b in range(8):
            if len(out) >= size:
                break
            if code & (0x80 >> b):
                out.append(d[i]); i += 1
            else:
                b1, b2 = d[i], d[i + 1]; i += 2
                dist = ((b1 & 0xF) << 8 | b2) + 1
                n = b1 >> 4
                if n == 0:
                    n = d[i] + 0x12; i += 1
                else:
                    n += 2
                for _ in range(n):
                    out.append(out[-dist])
    return bytes(out)

def sarc(d):
    d = yaz0(d)
    assert d[:4] == b'SARC', d[:4]
    bom = d[6:8]; e = '<' if bom == b'\xff\xfe' else '>'
    hdr, = struct.unpack_from(e + 'H', d, 4)
    start, = struct.unpack_from(e + 'I', d, 0xC)
    count, = struct.unpack_from(e + 'H', d, hdr + 6)
    names = hdr + 12 + count * 16 + 8
    out = {}
    for i in range(count):
        node = hdr + 12 + i * 16
        _, attr, lo, hi = struct.unpack_from(e + '4I', d, node)
        off = names + (attr & 0xffffff) * 4
        out[d[off:d.index(0, off)].decode()] = d[start + lo:start + hi]
    return out

def msbt(d):
    e = '<' if d[8:10] == b'\xff\xfe' else '>'
    nsec, = struct.unpack_from(e + 'H', d, 0xE)
    pos = 0x20; labels = {}; texts = []
    for _ in range(nsec):
        magic = d[pos:pos + 4]; size, = struct.unpack_from(e + 'I', d, pos + 4)
        body = pos + 16
        if magic == b'LBL1':
            n, = struct.unpack_from(e + 'I', d, body)
            for s in range(n):
                cnt, off = struct.unpack_from(e + '2I', d, body + 4 + s * 8)
                p = body + off
                for _ in range(cnt):
                    ln = d[p]; name = d[p + 1:p + 1 + ln].decode(); idx, = struct.unpack_from(e + 'I', d, p + 1 + ln)
                    labels[name] = idx; p += 1 + ln + 4
        elif magic == b'TXT2':
            n, = struct.unpack_from(e + 'I', d, body)
            offs = [struct.unpack_from(e + 'I', d, body + 4 + k * 4)[0] for k in range(n)] + [size]
            enc = 'utf-16-le' if e == '<' else 'utf-16-be'
            for k in range(n):
                raw = d[body + offs[k]:body + offs[k + 1]]
                out, i = [], 0
                while i + 1 < len(raw):
                    c, = struct.unpack_from(e + 'H', raw, i)
                    if c == 0:
                        break
                    if c == 0x0E:  # control tag: group, type, param size, params
                        size_p, = struct.unpack_from(e + 'H', raw, i + 6)
                        i += 8 + size_p
                        continue
                    if c == 0x0F:  # closing tag: group, type
                        i += 6
                        continue
                    out.append(raw[i:i + 2]); i += 2
                texts.append(b''.join(out).decode(enc, 'ignore').strip())
        pos = body + ((size + 15) & ~15)
    return {k: texts[v] for k, v in labels.items() if v < len(texts)}

def item_names(romfs):
    boot = sarc((Path(romfs) / 'Pack' / 'Bootup_USen.pack').read_bytes())
    key = next(k for k in boot if k.startswith('Message/Msg_USen'))
    msgs = sarc(boot[key])
    names = {}
    for path, data in msgs.items():
        if path.startswith('ActorType/') and path.endswith('.msbt'):
            for label, text in msbt(data).items():
                if label.endswith('_Name'):
                    names[label[:-5]] = text
    return names

# ---------- save ----------
def save_flags(path):
    d = Path(path).read_bytes()
    entries = struct.iter_unpack('<II', d[0xC:len(d) - (len(d) - 0xC) % 8])
    by = {}
    for h, v in entries:
        by.setdefault(h, []).append(v)
    return by

def h(name):
    return zlib.crc32(name.encode()) & 0xffffffff

def porch(by):
    raw = by[h('PorchItem')]
    names = []
    for i in range(0, len(raw), 16):
        s = b''.join(struct.pack('<I', x) for x in raw[i:i + 16]).split(b'\0')[0].decode('ascii', 'ignore')
        names.append(s)
    counts = [struct.unpack('<i', struct.pack('<I', x))[0] for x in by[h('PorchItem_Value1')]]
    return [(n, c) for n, c in zip(names, counts) if n]

def encode(order, qty, hearts, stamina):
    buf = bytearray([0, 2, hearts, stamina]); skip = 0
    for entry in order:
        q = min(qty.get(entry, 0), 999)
        if q == 0:
            skip += 1; continue
        while skip >= 127:
            buf.append(127); skip -= 127
        if skip:
            buf.append(skip); skip = 0
        if q <= 63:
            buf.append(q | 128)
        else:
            buf += bytes([(q >> 8) | 192, q & 255])
    # The site reads a raw '+' in the link as a space (and then shows the last saved bag), so escape + and /.
    return base64.b64encode(bytes(buf)).decode().rstrip('=').replace('+', '%2B').replace('/', '%2F')

def decode(order, b64):
    b64 = b64.replace('%2B', '+').replace('%2F', '/')
    d = base64.b64decode(b64 + '=' * (-len(b64) % 4)); pos = 0; i = 0; out = {}
    if d[0] == 0:
        n = d[1]; print('header', list(d[2:2 + n])); pos = 2 + n
    while pos < len(d):
        c = d[pos]
        if c <= 127:
            i += c; pos += 1
        elif c >= 192:
            out[order[i]] = ((c & 63) << 8) | d[pos + 1]; i += 1; pos += 2
        else:
            out[order[i]] = c & 63; i += 1; pos += 1
    return out


def summarize(order, qty, other, hearts, energy):
    lines = [f'{hearts} hearts, {energy / 1000:g} stamina wheels, {len(qty)} cookable item types']
    lines += [f'  {e.split()[-1].replace("_", " ")}: {qty[e]}' for e in order if e in qty]
    if other:
        lines.append('Left out (the site does not cook with these): ' + ', '.join(other))
    return '\n'.join(lines)

def build(sav, romfs, items_ml):
    """BotW game_data.sav -> (summary text, botwcooking link)"""
    order = glossary(items_ml)
    names = item_names(romfs)
    lookup = {key_for(e): e for e in order}
    by = save_flags(sav)
    qty, other = {}, []
    for actor, count in porch(by):
        en = names.get(actor)
        e = lookup.get(norm(en)) if en else None
        if e:
            qty[e] = qty.get(e, 0) + count
        elif count > 0 and actor.startswith(('Item_', 'Animal_Insect')):
            other.append(f'{en or actor} x{count}')
    hearts = by.get(h('MaxHartValue'), [12])[0] // 4
    # BotW stores max stamina as the f32 flag 'StaminaMax' (1000 = one wheel, +200 per Stamina Vessel).
    energy = struct.unpack('<f', struct.pack('<I', by.get(h('StaminaMax'), [0x447a0000])[0]))[0]
    link = 'https://botwcooking.com/#inv-' + encode(order, qty, hearts, round(energy / 200))
    return summarize(order, qty, other, hearts, energy), link

if __name__ == '__main__':
    sav, romfs, items_ml = sys.argv[1:4]
    if len(sys.argv) > 5 and sys.argv[4] == 'decode':
        for k, v in decode(glossary(items_ml), sys.argv[5]).items():
            print(f'  {k}: {v}')
    else:
        print(*build(sav, romfs, items_ml), sep='\n')
