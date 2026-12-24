"""TotK blood moon: what you've killed since the last one, and roughly when the next one comes.

What the save has: a list of everything gone right now (enemies killed, materials picked, chests opened...), as the
same 64-bit ids the map objects carry. Seen across a real blood moon: every ordinary enemy and picked-up weapon left
the list at once, Bubbulfrogs stayed (they never come back), and materials didn't change (they grow back a few at a
time on their own). The save does NOT hold the blood moon timer, so the timing is learned: each time the app sees your
saves it notes the play time and how many killed enemies the list holds, and a list that suddenly empties means
a blood moon happened in between. The next one is then due 168 minutes of active play later, at the midnight after
that. (Sources disagree: Zelda Wiki says 144, others 168. Two blood moons in a row, saved right around, came 185 to 188
minutes apart: 168 plus the wait for midnight fits, 144 plus at most a 24 minute day doesn't.)
Remembered in moon-totk.json beside this file (per PC, never in the repo). Only reads the save."""
import json
import os
from pathlib import Path

import totk_track as T

HERE = Path(__file__).resolve().parent
STORE = HERE / 'moon-totk.json'
ACTIVE = 0x3f8d9d86  # unnamed play-time counter in seconds; runs a little behind the total, so it seems to skip pauses
TIMER = 168 * 60
FOREVER = ('Enemy_CaveMaster',)  # Bubbulfrogs: once killed they stay gone, so they say nothing about the blood moon
COUNT = 2  # how kills are counted; saves noted under an older count aren't compared with new ones


def _write(text):
    """Progress and Map both keep this file, maybe at the same moment: swap the whole file in, never half of one"""
    tmp = STORE.with_name(f'{STORE.stem}.{os.getpid()}.tmp')
    try:
        tmp.write_text(text)
        os.replace(tmp, STORE)
    except OSError:
        tmp.unlink(missing_ok=True)


def _killed(guids, enemy_ids):
    return sum(1 for g in guids if g in enemy_ids)


def info(sav, world, ids):
    """{'gone': [world object indices gone until the blood moon], 'enemies': killed enemies, 'last': [lo, hi] active
    seconds the last blood moon fell between (or None), 'left': [lo, hi] seconds of play until the next (or None),
    'seen': how many saves the estimate is based on}"""
    status, guids = T.read_save(sav)
    idx = {h: i for i, h in enumerate(ids or []) if h}
    gone = sorted(idx[g] for g in guids if g in idx)
    kinds = [a[2] for a in world['actors']]
    enemy_ids = {h for h, i in idx.items() if kinds[world['objects'][i][4]] == 'enemy'
                 and not world['actors'][world['objects'][i][4]][0].startswith(FOREVER)}
    playtime, active = status.get(T.PLAYTIME, 0), status.get(ACTIVE, 0)

    mem = {}
    try:
        mem = json.loads(STORE.read_text())
    except Exception:  # noqa: BLE001
        pass
    if playtime < mem.get('playtime', 0):  # a new game
        mem = {}
    saves = {int(k): v for k, v in mem.get('saves', {}).items()} if mem.get('count') == COUNT else {}
    profile = Path(sav).parents[3] if len(Path(sav).parents) > 3 else None
    files = list(profile.rglob('progress.sav')) if profile and profile.is_dir() else [Path(sav)]
    for f in files:
        try:
            st, g = (status, guids) if Path(f) == Path(sav) else T.read_save(f)
        except Exception:  # noqa: BLE001
            continue
        pt = st.get(T.PLAYTIME, 0)
        if 0 < pt <= playtime:
            saves[pt] = [st.get(ACTIVE, 0), _killed(g, enemy_ids)]
    # a blood moon: the killed list empties between two saves in a row
    order = sorted(saves.items())
    moons = [m for m in mem.get('moons', []) if m[1] <= active]
    for (_, (a0, n0)), (_, (a1, n1)) in zip(order, order[1:]):
        if n0 >= 8 and n1 <= n0 * 0.35 and [a0, a1] not in moons:
            moons.append([a0, a1])
    moons.sort()
    # keep the last 200 saves; old ones only matter for moons already found
    keep = dict(order[-200:])
    _write(json.dumps({'count': COUNT, 'playtime': playtime, 'saves': {str(k): v for k, v in keep.items()}, 'moons': moons[-20:]}))

    last = moons[-1] if moons else None
    left = None
    if last:
        left = [TIMER - (active - last[0]), TIMER - (active - last[1])]
    return {'gone': gone, 'enemies': _killed(guids, enemy_ids), 'last': last, 'left': left, 'seen': len(keep)}


def _dur(s):
    m = max(0, round(s / 60))
    return f'{m // 60}h {m % 60:02d}m' if m >= 60 else f'{m}m'


def when(m):
    """plain words for the next blood moon"""
    if not m or not m.get('left'):
        return None
    lo, hi = m['left']
    if hi <= 0:
        return 'any time now (at a midnight)'
    if lo <= 0:
        return f'any time in the next {_dur(hi)} of play (at a midnight)'
    span = _dur(hi) if hi - lo < 120 else f'{_dur(lo)} to {_dur(hi)}'  # saves right around the last one: a single time
    return f'in about {span} of play (at the midnight after)'


def card(m):
    """the Progress page card, same look as the BotW one"""
    w = when(m)
    head = w[0].upper() + w[1:] if w else 'Not known yet'
    body = (f"Killed since the last blood moon: {m['enemies']} enemies. "
            + ('Worked out from when your killed list last emptied. The save has no blood moon timer, so this is an estimate.'
               if w else 'The save has no blood moon timer, so the app learns it: once it sees your killed list empty '
                         'between two saves, it can tell you when the next one is due (168 minutes of play later, at the midnight after).'))
    pct = 0
    if m.get('left'):
        mid = sum(m['left']) / 2
        pct = max(0, min(100, 100 * (1 - mid / TIMER)))
    return ('<div class="moon"><div class="disc"></div><div class="mt"><b>Next blood moon</b>'
            f'<strong>{head}</strong><div class="bar"><i style="width:{pct:.1f}%"></i></div>'
            f'<span>{body}</span></div></div>')
