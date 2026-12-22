"""Link builders for the checklist pages: objmap (open one object, a spot, or a search) and Zelda Wiki guides."""
from urllib.parse import quote

BOTW_MAP = 'https://objmap.zeldamods.org/#/map'
TOTK_MAP = 'https://objmap-totk.zeldamods.org/#/map'

def botw_spot(x, z, map_id=None):
    """map_id 'MainField,<section>,<HashId>' opens that exact object's panel."""
    url = f'{BOTW_MAP}/z7,{x:.1f},{z:.1f}'
    return url + (f'?id={map_id}' if map_id else '')

def totk_layer(y):
    return 'Depths' if y < -100 else 'Sky' if y > 1400 else 'Surface'

def totk_spot(x, y, z, obj_hash=None, layer=None):
    """obj_hash: the object's 64-bit ID; objmap-totk finds it by ID alone. layer: Surface/Sky/Depths when known
    (from the map file the object sits in); otherwise guessed from the height."""
    url = f'{TOTK_MAP}/z7,{x:.1f},{z:.1f},{layer or totk_layer(y)}'
    if obj_hash is not None:
        h = obj_hash if isinstance(obj_hash, str) else f'0x{obj_hash:016x}'
        url += f'?id=MainField,MainField,{h}'
    return url

def botw_search(query):
    """Shows every placement of an actor (e.g. a compendium creature) on the BotW map."""
    return f'{BOTW_MAP}/z3,0,0?q={quote(query)}'

def totk_search(query):
    return f'{TOTK_MAP}/z3,0,0,Surface?q={quote(query)}'

def wiki(title):
    """Zelda Wiki search: jumps straight to the article when the title matches one."""
    return f'https://zeldawiki.wiki/wiki/Special:Search?search={quote(title)}&go=Go'
