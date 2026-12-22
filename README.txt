Zelda Tools (BotW and TotK PC recomps)
======================================

Two things, both read from your newest save. They only read the save, never change it.

1. Progress checklist: opens a page in your browser with everything you've done and everything
   left: shrines, koroks, quests, places, memories, big enemies, compendium (BotW), and shrines,
   lightroots, koroks, caves, wells, Addison signs, bosses and more (TotK). Search box, "hide
   finished" toggle, and a "map" link next to each thing that shows where it is.
   The BotW page also has a blood moon timer: how much play is left until the next one, as of
   your newest save. (A crash-prevention "panic" blood moon can still come early.)
2. Cooking inventory: opens botwcooking.com with your bag already filled in.

Works with Savage Wind (the BotW PC recomp) and the TotK PC recomp.

Setup (once)
------------
1. Put this folder somewhere it can stay, for example Documents\ZeldaTools.
2. You need Python 3.10 or newer for BotW, and Python 3.14 or newer for TotK.
3. Run:   py -3 setup.py
   It finds the games by itself, writes config.json, makes desktop shortcuts and tests them:
     "BotW Progress", "BotW Cooking Inventory", "TotK Progress", "TotK Cooking Inventory"
   (only for the games you have). If it can't find a game:
     py -3 setup.py --botw "C:\path\to\Savage Wind folder"
     py -3 setup.py --totk "C:\path\to\TotK folder"
   Got a new game later (like TotK)? Run setup.py again and it adds those shortcuts.

Use
---
1. Save in the game (an autosave counts).
2. Double-click a shortcut. The progress page can stay open: save in the game, then refresh it to
   see your latest progress. (After restarting the PC, open it from the shortcut again.)
3. For cooking: pick the right game (BotW or TotK) at the top of the site.

Where the data comes from
-------------------------
- BotW checklist: built from your own game files the first time (about 5 seconds).
- TotK checklist: collectibles from TotK Unexplored's list (github.com/lud99/totk-unexplored),
  downloaded the first time. Quests, Dragon's Tears, the compendium, names and map links are
  built from your own TotK game files the first time (about 8 seconds).
- Links: "map" opens objmap with that thing selected (or zoomed to its spot, or, for compendium
  entries, a search showing everywhere it appears). "guide" opens its Zelda Wiki page.
- Cooking: the site's item list from github.com/SGrondin/botwr, downloaded the first time.
- Moved a game? Run setup.py again.


Prompt for Claude Code
----------------------
Paste this into Claude Code (it works from any folder):

  I have a folder called ZeldaTools (a zip I was sent, probably in my Downloads). It makes desktop
  shortcuts that show my Zelda completion checklist and open botwcooking.com with my inventory,
  read from my saves. Please set it up for me:
  1. If it's still a zip, unzip it to Documents\ZeldaTools. Read README.txt and the .py files
     first so you know what they do before running anything.
  2. Check if Python 3.10 or newer is installed (try "py -3 --version" and "python --version").
     If it isn't, ask me before installing it, then install it with
     "winget install Python.Python.3.14".
  3. Run "py -3 setup.py" from inside the ZeldaTools folder. If it can't find my game, look
     for the folder that has savagewind.exe (BotW) or totk.exe (TotK) and run setup.py with
     --botw or --totk and that folder.
  4. Tell me in plain words if it worked, and which desktop shortcuts I should click.
  Don't change anything in my game folders or saves.
