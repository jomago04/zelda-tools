"""TotK progress.sav -> botwcooking.com #inv- link.
usage: python -I totk_inv.py <progress.sav> <TotK romfs dir (romfs.bin + index.json)> <botwr items.ml>"""
import json, struct, sys
import compression.zstd as zstd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from botw_inv import glossary, norm, key_for, sarc, msbt, encode  # noqa: E402
from murmur import murmur3  # noqa: E402

def romfs_reader(romfs):
    romfs = Path(romfs)
    files = {f['path']: f for f in json.loads((romfs / 'index.json').read_text())['files']}
    img = (romfs / 'romfs.bin').open('rb')
    def read(p):
        f = files[p]; img.seek(f['offset']); return img.read(f['size'])
    pack = zstd.decompress(read('Pack/ZsDic.pack.zs'))
    dicts = {}
    for b in sarc(pack).values():
        dd = zstd.ZstdDict(b); dicts[dd.dict_id] = dd
    def unz(raw):
        did = zstd.get_frame_info(raw).dictionary_id
        return zstd.decompress(raw, zstd_dict=dicts[did]) if did else zstd.decompress(raw)
    return read, unz, files

def item_names(romfs):
    read, unz, files = romfs_reader(romfs)
    path = next(p for p in files if p.startswith('Mals/USen.Product'))
    names = {}
    for p, data in sarc(unz(read(path))).items():
        if p.endswith('.msbt') and ('ActorMsg' in p or 'Actor' in p):
            for label, text in msbt(data).items():
                if label.endswith('_Name'):
                    names.setdefault(label[:-5], text)
    return names

def save(path):
    d = Path(path).read_bytes()
    te = struct.unpack_from('<I', d, 8)[0]
    by = {}; cur = None
    for off in range(0x20, te, 8):
        h, v = struct.unpack_from('<II', d, off)
        if h == 0:
            cur = v; continue
        by[h] = (cur, v)
    def arr(name, size, fmt):
        _, off = by[murmur3(name.encode())]
        cnt = struct.unpack_from('<I', d, off)[0]
        return [struct.unpack_from(fmt, d, off + 4 + i * size)[0] for i in range(cnt)] if fmt else \
               [d[off + 4 + i * size: off + 4 + (i + 1) * size].split(b'\0')[0].decode() for i in range(cnt)]
    names = arr('Pouch.Material.Content.Name', 64, None)
    counts = arr('Pouch.Material.Content.Value', 4, '<i') if murmur3(b'Pouch.Material.Content.Value') in by else None
    if counts is None:  # value array found by layout (same length int array right after)
        _, off = by[0xde2d8500]
        counts = [struct.unpack_from('<i', d, off + 4 + i * 4)[0] for i in range(len(names))]
    life = by[murmur3(b'PlayerStatus.MaxLife')][1]
    # PlayerStatus.MaxEnergy is the game's cap (3000). The player's own max stamina is the float with hash
    # 0xf9212c74 (name unknown; 1000 = 1 wheel, +200 per vessel; same value in every save, so not current stamina).
    raw = by.get(0xf9212c74, by[murmur3(b'PlayerStatus.MaxEnergy')])[1]
    energy = struct.unpack('<f', struct.pack('<I', raw))[0]
    return [(n, c) for n, c in zip(names, counts) if n and c > 0], life, energy


def build(sav, romfs, items_ml):
    """TotK progress.sav -> (summary text, botwcooking link)"""
    from botw_inv import summarize
    order = glossary(items_ml)
    lookup = {key_for(e): e for e in order}
    for e in order:  # TotK dragon part names
        if e.startswith('Dragon_'):
            kind, who = e.split()
            part = {'Dragon_scales': 'scale', 'Dragon_claws': 'claw', 'Dragon_fangs': 'fang', 'Dragon_horns': 'horn'}[kind]
            lookup[norm(f"shard of {who}'s {part}")] = e
    names = item_names(romfs)
    items, life, energy = save(sav)
    qty, other = {}, []
    for actor, count in items:
        en = names.get(actor)
        e = lookup.get(norm(en)) if en else None
        if e:
            qty[e] = qty.get(e, 0) + count
        else:
            other.append(f'{en or actor} x{count}')
    hearts = life // 4
    link = 'https://botwcooking.com/#inv-' + encode(order, qty, hearts, round(energy / 200))
    return summarize(order, qty, other, hearts, energy), link

if __name__ == '__main__':
    print(*build(*sys.argv[1:4]), sep='\n')
