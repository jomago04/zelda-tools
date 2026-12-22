"""Find Savage Wind (BotW recomp) and the TotK recomp, write config.json, install the icon decoder into vendor/,
put the "Zelda Tools" shortcut on the desktop, and build every page once to check it works.
usage: python setup.py [--botw FOLDER] [--totk FOLDER]   (without them it searches the usual places)"""
import argparse, json, os, string, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

def candidates():
    home = Path.home()
    roots = [home / d for d in ('Desktop', 'Downloads', 'Documents', 'Games', 'OneDrive/Desktop', 'OneDrive/Documents')]
    for letter in string.ascii_uppercase:
        drive = Path(f'{letter}:/')
        if drive.exists():
            roots += [drive, drive / 'Games', drive / 'Emulation', drive / 'Program Files']
    return [r for r in roots if r.is_dir()]

def find(exe, ok, depth=3):
    seen = set()
    for root in candidates():
        stack = [(root, 0)]
        while stack:
            d, lvl = stack.pop()
            try:
                if (d / exe).is_file() and ok(d) and d not in seen:
                    seen.add(d); yield d
                if lvl < depth:
                    stack += [(c, lvl + 1) for c in d.iterdir()
                              if c.is_dir() and not c.name.startswith(('$', '.')) and c.name not in ('Windows', 'AppData')]
            except (PermissionError, OSError):
                pass

def botw_ok(d):
    return (d / 'extracted' / 'romfs' / 'Pack' / 'Bootup_USen.pack').is_file()

def totk_ok(d):
    return (d / 'romfs' / 'index.json').is_file()

def fresh_icon(icon):
    """Windows caches shortcut icons by file path, so point the shortcut at a copy whose name includes a hash
    of the icon's contents; a redrawn icon then gets a new path and shows up right away."""
    import hashlib, shutil
    icon = Path(icon)
    if not icon.exists():
        return None
    tag = hashlib.sha1(icon.read_bytes()).hexdigest()[:8]
    dest_dir = icon.parent / 'applied'
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / f'{icon.stem}-{tag}.ico'
    for old in dest_dir.glob(f'{icon.stem}-*.ico'):
        if old != dest:
            old.unlink(missing_ok=True)
    if not dest.exists():
        shutil.copyfile(icon, dest)
    return dest

def shortcut(name, args, icon=None):
    icon = fresh_icon(icon) if icon else None
    py = Path(sys.executable)
    pyw = py.with_name('pythonw.exe')
    target = pyw if pyw.exists() else py
    desktop = subprocess.run(['powershell', '-NoProfile', '-Command', "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True).stdout.strip()
    lnk = Path(desktop) / f'{name}.lnk'
    ps = ("$w = New-Object -ComObject WScript.Shell; $l = $w.CreateShortcut($env:LNK); $l.TargetPath = $env:TGT; "
          "$l.Arguments = $env:ARGS; $l.WorkingDirectory = $env:WD; "
          "if ($env:ICO) { $l.IconLocation = $env:ICO + ',0' }; $l.Save()")
    env = dict(os.environ, LNK=str(lnk), TGT=str(target), ARGS=args, WD=str(HERE),
               ICO=str(icon) if icon and Path(icon).exists() else '')
    subprocess.run(['powershell', '-NoProfile', '-Command', ps], env=env, check=True)
    return lnk

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--botw', type=Path, help='Savage Wind folder (has savagewind.exe)')
    ap.add_argument('--totk', type=Path, help='TotK recomp folder (has totk.exe)')
    a = ap.parse_args()
    cfg = {}
    botw = a.botw or next(find('savagewind.exe', botw_ok), None)
    totk = a.totk or next(find('totk.exe', totk_ok), None)
    if botw and botw_ok(botw):
        cfg['botw'] = str(botw)
    elif botw:
        print(f'{botw}: no extracted game files there (extracted/romfs). Run "Set up game files" in Savage Wind first.')
    if totk and totk_ok(totk):
        if sys.version_info < (3, 14):
            print('TotK needs Python 3.14 or newer (for its compressed files); skipping TotK.')
        else:
            cfg['totk'] = str(totk)
    if not cfg:
        sys.exit('Found neither Savage Wind nor the TotK recomp. Run again with --botw "<folder>" or --totk "<folder>".')
    (HERE / 'config.json').write_text(json.dumps(cfg, indent=2))
    for game in cfg:
        print(f'{game}: {cfg[game]}')
    install_decoder()
    icon = HERE / 'icons' / ('totk-progress.ico' if 'totk' in cfg else 'botw-progress.ico')
    print('shortcut:', shortcut('Zelda Tools', f'-I "{HERE / "hub.py"}"', icon))
    # build every page once now (no browser) to check it all works; the app does the same on each save
    sys.path.insert(0, str(HERE))
    import hub
    for game in cfg:
        tabs = sorted(hub.GAMES[game]['tabs'], key=lambda t: t[0] in hub.LATE)  # Recipes and Stats read what Armor writes
        for label, args in [('shared data (a minute the first time)', ['prep.py', game])] + [(t[1], t[3]) for t in tabs]:
            r = subprocess.run([sys.executable, '-I', str(HERE / args[0]), *args[1:]], cwd=HERE,
                               capture_output=True, text=True)
            lines = (r.stdout if r.returncode == 0 else r.stderr).strip().splitlines()
            print(f'  test {game} {label}:', 'ok' if r.returncode == 0 else 'FAILED')
            if r.returncode:
                print('    ' + '\n    '.join(lines[-6:]))
    print('Done. Open "Zelda Tools" on the desktop.')


def install_decoder():
    """item and armor pictures need texture2ddecoder (game textures are compressed); installed into vendor/ so
    nothing else on the PC changes. Without it the pages work, just without pictures."""
    vendor = HERE / 'vendor'
    if (vendor / 'texture2ddecoder').is_dir():
        return
    r = subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--target', str(vendor), 'texture2ddecoder'],
                       capture_output=True, text=True)
    print('icon decoder (texture2ddecoder):', 'installed' if r.returncode == 0 else
          'could not install, so the pages will have no pictures:\n    ' + (r.stderr.strip().splitlines() or ['?'])[-1])

if __name__ == '__main__':
    main()
