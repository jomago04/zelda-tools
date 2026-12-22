# Zelda Tools

Tools for the Zelda PC recomps, read straight from your saves:
**Breath of the Wild** on [Savage Wind](https://github.com/Revivedx/SavageWind) and **Tears of the Kingdom** on the TotK PC recomp.

One app window with a tab per tool. It rebuilds every tab by itself a few seconds after the game saves.

| Tab | BotW | TotK |
|---|---|---|
| **Progress** | shrines, koroks, quests, memories, bosses, compendium, places; **blood moon timer** | shrines, lightroots, koroks, caves, wells, Addison signs, bosses, compendium and more |
| **Armor upgrades** | every piece you own, next Great Fairy upgrade, what you're short, set totals, full shopping list | same |
| **Fuse planner** | | best fuse material for each weapon, fuse plan, arrows |
| **Cooking** | botwcooking.com with your bag filled in | same |

Mods are picked up automatically and everything also works without them (recipes, stats and names come from the mod when it changes them).
It only reads saves and game files. It never changes them.

---

## Install (Windows)

These steps are written so an AI assistant (like Claude Code) can follow them exactly.

1. **Python 3.14 or newer** (TotK's compressed files need 3.14; BotW alone works on 3.10+).
   Check with `py -3 --version`. If missing, ask the user first, then: `winget install Python.Python.3.14`
2. **Get the folder**: unzip the release zip (or `git clone`) to a place it can stay, e.g. `Documents\ZeldaTools`.
   Read this README and skim the `.py` files before running anything.
3. **The games must be set up already**:
   - BotW: Savage Wind with its game files extracted (the folder has `savagewind.exe` and `extracted\romfs`;
     if `extracted` is missing, run "Set up game files" in Savage Wind first).
   - TotK: the recomp folder has `totk.exe` and `romfs\index.json`.
   - Play and save at least once.
4. **Run setup** from inside the folder: `py -3 setup.py`
   - It searches the usual places for both games. If it can't find one, pass the folder:
     `py -3 setup.py --botw "D:\Games\Savage Wind"` and/or `--totk "D:\Games\TotK"`.
   - It writes `config.json` (the game folders), installs the icon decoder (`texture2ddecoder` from PyPI) into
     `vendor\`, makes the **Zelda Tools** desktop shortcut, and builds every page once. Every line should say `ok`.
5. **Open "Zelda Tools"** on the desktop.

To update: replace the `.py` files (or `git pull`) and run `py -3 setup.py` again. Your `config.json` is kept.

## Using it

- Pick the game top left, then a tab. **Refresh** rereads the newest save; **Auto** does it a few seconds after each save.
- The app runs a tiny server on `127.0.0.1:8737` (this PC only) and closes itself 2 minutes after its window is closed.
  Opening the shortcut again just reopens the window.
- Armor page: the green glowing box means something can be upgraded now (click it to show only those).
  Columns, open/closed sets and filters are remembered.

## Where things come from

| What | From |
|---|---|
| Saves | newest `game_data.sav` under Savage Wind's `save\` (BotW); newest `progress.sav` under TotK's `profile\save\` |
| BotW mods | the overlay layers Savage Wind lists in `savagewind.log` (SWMM+ deploys there; Savage Wind's own `mods` folder too), highest priority first, then the base game and DLC |
| TotK mods | `totk.ini` `[mods]`: the first enabled mod that has a file wins, else the base game |
| Armor recipes | BotW: each piece's `.brecipe`; TotK: the `EnhancementMaterialInfo` table |
| Pictures | the game's own item icons, converted once into `icon-cache\` |
| Downloaded once | TotK collectible list ([totk-unexplored](https://github.com/lud99/totk-unexplored)), botwcooking.com's item list and font |

Nothing from the games is in this repo; each PC builds its own copies (`icon-cache\`, `catalog-*.json`), and they are git-ignored.

## Troubleshooting

- **A tab says it couldn't be built**: the error is in `hub.log`. Run that tool alone to see it, e.g. `py -3 armor.py --no-open`.
- **Moved a game**: run `setup.py` again.
- **No pictures**: `vendor\texture2ddecoder` is missing; run `py -3 -m pip install --target vendor texture2ddecoder`.

## Files

| File | What it does |
|---|---|
| `hub.py` | the app: window with tabs, refresh, auto refresh |
| `progress.py`, `report.py`, `botw_track.py`, `totk_track.py`, `links.py` | progress checklist (+ BotW blood moon timer) |
| `armor.py` | TotK armor upgrades, and the armor page used by both games |
| `botw_armor.py`, `aamp.py` | BotW armor upgrades |
| `fuse.py` | TotK fuse planner (also has the mod-aware TotK file reader) |
| `export.py`, `botw_inv.py`, `totk_inv.py` | cooking page with your bag |
| `icons_tex.py` | game icons to PNG |
| `byml.py`, `murmur.py` | file format helpers |
| `setup.py`, `make_icons.py`, `icons\` | install, shortcut icon |
