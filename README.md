# Zelda Tools

Tools for the Zelda PC recomps, read straight from your saves:
**Breath of the Wild** on [Savage Wind](https://github.com/Revivedx/SavageWind) and **Tears of the Kingdom** on the TotK PC recomp.

One app window with a tab per tool. It rebuilds every tab by itself a few seconds after the game saves.

| Tab | BotW | TotK |
|---|---|---|
| **Progress** | shrines, koroks, quests, memories, bosses, compendium, places; **blood moon timer**; built-in map | shrines, lightroots, koroks, caves, wells, Addison signs, bosses, compendium and more; built-in map (Sky / Surface / Depths) |
| **Map** | everything placed in the world, search, place names, farming routes (Best spot), enemy colors at your progress | same, plus Sky and Depths, what you've killed, routes around Depths walls |
| **Armor upgrades** | next Great Fairy upgrade, what you're short, set totals, shopping list, don't-sell list, where to get every piece you're missing | same |
| **Fuse planner** | | best fuse material for each weapon, fuse plan, arrows |
| **Horses** | | each horse's stars, the meals Malanya wants for the next ones, what your bag can cook, shopping list |
| **Cooking** | botwcooking.com with your bag filled in, and **Recipes I can cook** (every dish your bag can make, and which you've never made) | same |
| **Shops** | what every shop and merchant sells and where, plus who you've talked to | shops |
| **Stats** | play time, kills, completion by region, progress over time, compare with someone, and the **Photo journal** | same |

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

- **Tabs**: close one with its x (or middle-click), add any tab with **+**, drag one onto a pane's edge to split the view
  or onto the window's edge to dock it. Cooking and Stats each hold two pages; switch with the buttons under the tabs.
- **Refresh** rereads the newest save of every game you have open;
  **Auto** does it a few seconds after each save.
- **Layouts**: the buttons top left arrange your open tabs in 1 to 4 panes. Drag the line between two panes to resize
  them (double-click it to even them out). Everything is remembered.
- The app runs a tiny server on `127.0.0.1:8737` (this PC only) and closes itself 2 minutes after its window is closed.
  Opening the shortcut again just reopens the window.
- Armor page: the green glowing box means something can be upgraded now (click it to show only those).
  Columns, open/closed sets and filters are remembered.
- Progress page: open a category to get a map of it under its items. Click an item card to find it on the map,
  click a pin to find its card. TotK maps switch between Sky, Surface and Depths. The map follows the search box
  and "Hide finished items". It works offline; the map pictures are made from your own game files the first time
  you look at each part of the map (`map-cache\`).

## Where things come from

| What | From |
|---|---|
| Saves | newest `game_data.sav` under Savage Wind's `save\` (BotW); newest `progress.sav` under TotK's `profile\save\` |
| BotW mods | the overlay layers Savage Wind lists in `savagewind.log` (SWMM+ deploys there; Savage Wind's own `mods` folder too), highest priority first, then the base game and DLC |
| TotK mods | `totk.ini` `[mods]`: the first enabled mod that has a file wins, else the base game |
| Armor recipes | BotW: each piece's `.brecipe`; TotK: the `EnhancementMaterialInfo` table |
| Pictures | the game's own item icons, converted once into `icon-cache\` |
| Map | the game's own map tiles (BotW `UI/MapTex`, TotK `UI/Map`), converted on first use into `map-cache\`; pin positions from each item's place in the game files |
| Downloaded once | TotK collectible list ([totk-unexplored](https://github.com/lud99/totk-unexplored)), botwcooking.com's item list and font |

Nothing from the games is in this repo; each PC builds its own copies (`icon-cache\`, `map-cache\`, `catalog-*.json`), and they are git-ignored.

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
| `horses.py` | TotK horse upgrades (Malanya) |
| `export.py`, `botw_inv.py`, `totk_inv.py` | cooking page with your bag |
| `icons_tex.py` | game icons to PNG |
| `prep.py`, `world_index.py`, `worldmap.py`, `web/worldmap.js`, `web/routes.js`, `web/walls.js` | shared data, and the Map tab with its routes |
| `totk_moon.py` | TotK: killed since the last blood moon, and the estimate |
| `recipes.py`, `shops.py`, `armor_where.py`, `stats.py`, `journal.py` | recipes, shops, where to get armor, stats, photo journal |
| `map_tiles.py`, `web/progress-map.js`, `web/progress-map.css` | the built-in map: tiles from the game files, and the map on the progress page |
| `progress_icons.py` | pictures on the progress page |
| `web/leaflet/` | Leaflet, the map library (bundled so the map works offline) |
| `byml.py`, `murmur.py` | file format helpers |
| `setup.py`, `make_icons.py`, `icons\` | install, shortcut icon |

## Credits

Zelda Tools stands on other people's work. Thank you:

- **[Leaflet](https://leafletjs.com)** ([GitHub](https://github.com/Leaflet/Leaflet)), the map library behind the built-in map. Bundled in `web/leaflet/` under its BSD 2-Clause license.
- **[zeldamods objmap](https://objmap.zeldamods.org)** ([BotW](https://github.com/zeldamods/objmap), [TotK](https://github.com/zeldamods/objmap-totk)) for the "open on objmap" links on every item and for showing how the games' world coordinates and maps fit together. No objmap code is used here.
- **[BOTW Cooking Optimizer](https://botwcooking.com)** by SGrondin ([GitHub](https://github.com/SGrondin/botwr)). The Cooking tab opens their site with your bag filled in, and loads their item list and font. Their code is not copied into this repo.
- **[totk-unexplored](https://github.com/lud99/totk-unexplored)** by lud99 for the TotK collectible list, downloaded once when you set up.
- **[Zelda Wiki](https://zeldawiki.wiki)** for the "guide" links.
- **[texture2ddecoder](https://github.com/K0lb3/texture2ddecoder)** by K0lb3 (MIT) for decoding the games' textures into the item and map pictures.
- **[Savage Wind](https://github.com/Revivedx/SavageWind)** and the TotK PC recomp, the ports these tools read from.
- **Nintendo** for Breath of the Wild and Tears of the Kingdom.

## Legal

Zelda Tools is an **unofficial fan tool**. It is not affiliated with, endorsed by, or sponsored by Nintendo.
The Legend of Zelda, Breath of the Wild, Tears of the Kingdom and everything in them are trademarks and copyrights of Nintendo.

This repo contains **no game files and no game art**. Item pictures, map pictures, names and data are read from
**your own copy** of the game on your own PC when you use the tools, and saved only on that PC (git-ignored folders).

The code in this repo is released under the **MIT License** (see `LICENSE`). Bundled third-party code keeps its own
license (Leaflet: BSD 2-Clause, `web/leaflet/LICENSE`).
