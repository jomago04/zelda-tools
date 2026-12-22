"""Stats, just for fun: play time, kills by enemy, completion by category and by region, what's closest to done,
dishes cooked, and progress over time (the app keeps a snapshot each time it reads a new save, in stats-<game>.json).
No deaths: none of BotW's flags count them, and none was found in TotK's (its flag names are hidden). Writes <game>-stats.html.
usage: python -I stats.py botw|totk [--no-open]"""
import html
import json
import math
import re
import sys
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report  # noqa: E402
import world_index  # noqa: E402


def gather(game, folder):
    folder = Path(folder)
    w = world_index.get(game)
    names = {a[0]: a[1] for a in w['actors']}
    if game == 'botw':
        import botw_track as t
        import byml
        from botw_armor import BotW
        from botw_inv import sarc, save_flags
        cat = t.catalog(folder, HERE / 'catalog-botw.json')
        sav = t.newest_save(folder)
        by = save_flags(sav)
        val = lambda f: (by.get(t.crc(f)) or [0])[0]
        play = val('PlayReport_PlayTime')
        gd = sarc(BotW(folder).pack('Pack/Bootup.pack')['GameData/gamedata.ssarc'])
        flags = [f['DataName'] for data in gd.values() for lst in byml.parse(data).values() for f in lst]
        kills = {}
        for f in flags:
            m = re.match(r'^Defeated_(.+)_Num$', f)
            if m:
                n = val(f)
                if n and n < 1 << 31:
                    kills[m.group(1)] = n
        cooked = sum(1 for f in flags if f.startswith('IsGet_Item_Cook_') and val(f))
    else:
        import totk_track as t
        from murmur import murmur3
        cat = t.catalog(folder, HERE / 'catalog-totk.json')
        sav = t.newest_save(folder)
        st, _ = t.read_save(sav)
        play = st.get(t.PLAYTIME, 0)
        kills = {}
        for a in names:
            if a.startswith('Enemy_'):
                n = st.get(murmur3(f'DefeatedEnemyNum.{a}'.encode()))
                if n and n < 1 << 31:
                    kills[a] = n
        cooked = sum(1 for a in names if a.startswith('Item_Cook_') and st.get(murmur3(f'IsGet.{a}'.encode())))
        if not cooked:  # dishes aren't placed in the world: ask the save about every dish name the game has
            from fuse import Game
            nm, _ = Game(folder).names()
            cooked = sum(1 for a in nm if a.startswith('Item_Cook_') and st.get(murmur3(f'IsGet.{a}'.encode())))
    done = t.check(cat, sav)
    # kills: one line per enemy name (colors kept apart: a Silver Bokoblin is its own line)
    by_name = {}
    for a, n in kills.items():
        nm = names.get(a) or names.get('Enemy_' + a) or re.sub(r'^Enemy_', '', a).replace('_', ' ')
        by_name[nm] = by_name.get(nm, 0) + n
    # completion by category and by region (each item counted in the region whose center it's closest to)
    regions = [p for p in w['places'] if p[5] == 1 and p[2] == 'surface']
    cats, reg = [], {}
    for c, items in cat['categories'].items():
        d = sum(1 for x in items if done.get(x['flag']))
        if items:
            cats.append([c, d, len(items)])
        for x in items:
            sp = report.spot(x)
            if not sp:
                continue
            x_, z_, layer = sp
            if layer != 'surface':
                r = layer.capitalize()
            elif regions:
                r = min(regions, key=lambda p: math.hypot(p[0] - x_, p[1] - z_))[3]
            else:
                continue
            e = reg.setdefault(r, [0, 0])
            e[0] += 1 if done.get(x['flag']) else 0
            e[1] += 1
    total_d, total_n = sum(c[1] for c in cats), sum(c[2] for c in cats)
    # history: one point per save the app has seen (by play time); a new game starts it over
    hist_path = HERE / f'stats-{game}.json'
    try:
        hist = json.loads(hist_path.read_text())
    except Exception:  # noqa: BLE001
        hist = []
    if hist and play < hist[-1][0]:
        hist = []
    if play and (not hist or hist[-1][0] != play):
        hist.append([play, round(100 * total_d / max(1, total_n), 2), int(time.time())])
        hist_path.write_text(json.dumps(hist[-2000:]))
    try:  # armor sets, from the armor page: [name, owned, pieces, missing names]
        sets = json.loads((HERE / f'sets-{game}.json').read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        sets = []
    return {'game': game, 'sets': [s for s in sets if s[2] > 1 and 0 < s[1] < s[2]], 'play': play, 'kills': sorted(by_name.items(), key=lambda x: -x[1]), 'cats': cats,
            'regions': sorted(([k, *v] for k, v in reg.items()), key=lambda r: -r[1] / max(1, r[2])),
            'done': total_d, 'total': total_n, 'cooked': cooked, 'hist': hist,
            'saved': time.strftime('%b %d, %I:%M %p', time.localtime(Path(sav).stat().st_mtime))}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>%(title)s stats</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14171a;--card:#1d2226;--line:#2c3338;--text:#e8e6df;--dim:#9aa3a8;--good:#7bc47f;--gold:#d4b45a;--focus:#6cb2e8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:18px 28px 6px}h1{margin:0;font-size:22px}.sub{color:var(--dim);font-size:13px}
h2{font-size:15px;margin:0 0 8px}.row{display:flex;gap:10px;flex-wrap:wrap;margin:12px 28px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:160px}.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.tile span{color:var(--dim);font-size:12.5px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px;margin:0 28px 28px}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.bars{display:flex;flex-direction:column;gap:5px}.br{display:grid;grid-template-columns:150px 1fr 74px;gap:8px;align-items:center;font-size:13px}
.br span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.br em{font-style:normal;color:var(--dim);font-size:12px;text-align:right;font-variant-numeric:tabular-nums}
.track{height:8px;background:#283036;border-radius:4px;overflow:hidden}.track i{display:block;height:100%%;background:var(--gold);border-radius:0 4px 4px 0}.track i.full{background:var(--good)}
.kills{columns:2;column-gap:18px;font-size:13px}.kills div{display:flex;justify-content:space-between;break-inside:avoid;padding:1px 0;border-bottom:1px solid #232a2e}.kills em{font-style:normal;color:var(--dim);font-variant-numeric:tabular-nums}
.chart{position:relative}.chart svg{display:block;width:100%%;height:auto}.tip{position:absolute;pointer-events:none;background:#0f1214;border:1px solid var(--line);border-radius:6px;padding:4px 8px;font-size:12px;display:none;white-space:nowrap}
details{margin-top:8px;font-size:12.5px;color:var(--dim)}details table{border-collapse:collapse;margin-top:4px}details td,details th{padding:2px 10px 2px 0;text-align:left;font-variant-numeric:tabular-nums}
.note{color:var(--dim);font-size:12.5px}.wide{grid-column:1/-1}.ctools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px}.ctools input{background:var(--bg);border:1px solid var(--line);color:var(--text);border-radius:6px;padding:5px 8px;font:inherit;font-size:13px}.cb{background:#2f3a40;border:1px solid var(--line);color:var(--text);border-radius:6px;padding:5px 11px;cursor:pointer;font:inherit;font-size:13px}.leg{display:flex;gap:14px;font-size:12.5px;color:var(--dim);margin:8px 0}.leg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}.cr{display:grid;grid-template-columns:170px 1fr;gap:8px;align-items:center;font-size:13px;margin:4px 0}.cr>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pair{display:flex;flex-direction:column;gap:2px}.pair div{display:grid;grid-template-columns:1fr 92px;gap:8px;align-items:center}.pair em{font-style:normal;color:var(--dim);font-size:11.5px;font-variant-numeric:tabular-nums}.pair .track i.me{background:#338ced}.pair .track i.them{background:#e76624}summary:focus-visible{outline:2px solid var(--focus)}
</style></head><body>
<header><h1>Stats</h1><div class="sub">From your %(title)s save (%(saved)s). %(deaths)s</div></header>
<div class="row" id="tiles"></div>
<div class="cols">
 <div class="box"><h2>Progress over play time</h2><div class="chart" id="chart"></div></div>
 <div class="box"><h2>Closest to done</h2><div class="bars" id="close"></div><h2 style="margin-top:14px">Armor sets nearly complete</h2><div class="bars" id="sets"></div></div>
 <div class="box"><h2>By region</h2><div class="bars" id="regions"></div><div class="note">Each thing counts toward the region it's nearest to.</div></div>
 <div class="box"><h2>By category</h2><div class="bars" id="cats"></div></div>
 <div class="box"><h2>Kills by enemy</h2><div class="kills" id="kills"></div></div>
 <div class="box wide"><h2>Compare with someone</h2>
  <div class="ctools"><input id="me" placeholder="Your name" maxlength="30" aria-label="Your name"><button type="button" class="cb" id="exp">Export my progress</button>
  <label class="cb">Import theirs<input type="file" id="imp" accept=".json,application/json" hidden></label><button type="button" class="cb" id="forget" hidden>Remove theirs</button></div>
  <div class="note">Export makes a small file with your numbers only (no save, nothing personal). Send it however you like; they import it here, you import theirs.</div>
  <div id="cmp"></div></div>
</div>
<script>
const D=%(data)s;
const $=id=>document.getElementById(id),esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hrs=s=>{const m=Math.round(s/60);return m>=60?`${Math.floor(m/60)}h ${String(m%%60).padStart(2,'0')}m`:`${m}m`};
const pct=(d,n)=>n?100*d/n:0;
const killN=D.kills.reduce((s,k)=>s+k[1],0);
$('tiles').innerHTML=[[hrs(D.play),'played'],[pct(D.done,D.total).toFixed(1)+'%%',`complete (${D.done.toLocaleString()} of ${D.total.toLocaleString()})`],
 [killN.toLocaleString(),'enemies defeated'],[D.cooked,'different dishes cooked'],[D.cats.filter(c=>c[1]>=c[2]).length+' / '+D.cats.length,'categories finished']]
 .map(([b,s])=>`<div class="tile"><b>${b}</b><span>${s}</span></div>`).join('');
const bar=(label,d,n)=>`<div class="br"><span title="${esc(label)}">${esc(label)}</span><div class="track"><i class="${d>=n?'full':''}" style="width:${pct(d,n)}%%"></i></div><em>${d} / ${n}</em></div>`;
$('cats').innerHTML=D.cats.map(c=>bar(...c)).join('');
$('regions').innerHTML=D.regions.map(r=>bar(...r)).join('');
$('close').innerHTML=D.cats.filter(c=>c[1]<c[2]).sort((a,b)=>(b[1]/b[2])-(a[1]/a[2])).slice(0,8).map(c=>bar(c[0]+` (${c[2]-c[1]} left)`,c[1],c[2])).join('')||'<div class="note">Everything is done.</div>';
$('sets').innerHTML=D.sets.sort((a,b)=>(a[2]-a[1])-(b[2]-b[1])||b[1]-a[1]||a[0].localeCompare(b[0])).slice(0,8).map(s=>bar(s[0],s[1],s[2])+`<div class="note">missing ${esc(s[3].join(', '))}</div>`).join('')||'<div class="note">No sets partly collected.</div>';
$('kills').innerHTML=D.kills.map(([n,c])=>`<div><span>${esc(n)}</span><em>${c.toLocaleString()}</em></div>`).join('')||'<div class="note">No kills counted yet.</div>';
// progress over play time: one line, y = percent complete, x = hours played
(function(){
 const H=D.hist,el=$('chart');
 if(H.length<2){el.innerHTML=`<div class="note">${H.length?'One point so far.':'No points yet.'} The app adds one each time it reads a new save, so this fills in as you play.</div>`;return}
 const W=560,Ht=240,L=40,R=12,T=12,B=30;
 const xs=H.map(p=>p[0]/3600),ys=H.map(p=>p[1]);
 const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.max(0,Math.floor(Math.min(...ys)/5)*5),y1=Math.min(100,Math.ceil(Math.max(...ys)/5)*5||5);
 const sx=v=>L+(W-L-R)*(x1>x0?(v-x0)/(x1-x0):.5),sy=v=>T+(Ht-T-B)*(1-(v-y0)/Math.max(1e-9,y1-y0));
 let g='';
 for(let k=0;k<=4;k++){const v=y0+(y1-y0)*k/4,y=sy(v);g+=`<line x1="${L}" x2="${W-R}" y1="${y}" y2="${y}" stroke="#2c3338" stroke-width="1"/><text x="${L-6}" y="${y+4}" text-anchor="end" fill="#9aa3a8" font-size="11">${v.toFixed(0)}%%</text>`}
 for(let k=0;k<=4;k++){const v=x0+(x1-x0)*k/4;g+=`<text x="${sx(v)}" y="${Ht-10}" text-anchor="middle" fill="#9aa3a8" font-size="11">${v.toFixed(1)}h</text>`}
 const d=H.map((p,i)=>`${i?'L':'M'}${sx(xs[i]).toFixed(1)},${sy(ys[i]).toFixed(1)}`).join('');
 el.innerHTML=`<svg viewBox="0 0 ${W} ${Ht}" role="img" aria-label="Percent complete by hours played">${g}<path d="${d}" fill="none" stroke="#d4b45a" stroke-width="2" stroke-linejoin="round"/>`
  +`<line id="xh" y1="${T}" y2="${Ht-B}" stroke="#9aa3a8" stroke-width="1" visibility="hidden"/><circle id="dot" r="4" fill="#d4b45a" stroke="#1d2226" stroke-width="2" visibility="hidden"/>`
  +`<rect x="${L}" y="${T}" width="${W-L-R}" height="${Ht-T-B}" fill="transparent" id="hit"/></svg><div class="tip" id="tip"></div>`
  +`<details><summary>Show as a table</summary><table><tr><th>Played</th><th>Complete</th></tr>${H.map(p=>`<tr><td>${hrs(p[0])}</td><td>${p[1].toFixed(1)}%%</td></tr>`).join('')}</table></details>`;
 const svg=el.querySelector('svg'),tip=$('tip'),xh=$('xh'),dot=$('dot');
 $('hit').addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),vx=(e.clientX-r.left)*W/r.width;
  let i=0,bd=1e9;xs.forEach((x,k)=>{const dd=Math.abs(sx(x)-vx);if(dd<bd){bd=dd;i=k}});
  const px=sx(xs[i]),py=sy(ys[i]);xh.setAttribute('x1',px);xh.setAttribute('x2',px);xh.setAttribute('visibility','visible');dot.setAttribute('cx',px);dot.setAttribute('cy',py);dot.setAttribute('visibility','visible');
  tip.style.display='block';tip.innerHTML=`<b>${ys[i].toFixed(1)}%%</b> at ${hrs(H[i][0])} played`;tip.style.left=Math.min(r.width-150,px*r.width/W+10)+'px';tip.style.top=(py*r.height/Ht-30)+'px'});
 $('hit').addEventListener('pointerleave',()=>{tip.style.display='none';xh.setAttribute('visibility','hidden');dot.setAttribute('visibility','hidden')});
})();
// compare: my numbers in a small file; theirs drawn next to mine, category by category
const ME_KEY='stats_name',TH_KEY='compare_'+D.game;
$('me').value=localStorage.getItem(ME_KEY)||'';$('me').oninput=()=>localStorage.setItem(ME_KEY,$('me').value.trim());
function mine(){return {zt:'compare',v:1,game:D.game,name:$('me').value.trim()||'Me',when:D.saved,play:D.play,done:D.done,total:D.total,kills:killN,cooked:D.cooked,cats:D.cats}}
$('exp').onclick=()=>{const m=mine(),b=new Blob([JSON.stringify(m)],{type:'application/json'}),a=document.createElement('a');
 a.href=URL.createObjectURL(b);a.download=`${m.name.replace(/[^A-Za-z0-9 _-]/g,'')||'me'} ${D.game.toUpperCase()} progress.json`;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500)};
$('imp').onchange=e=>{const f=e.target.files[0];if(!f)return;f.text().then(t=>{let o;try{o=JSON.parse(t)}catch(x){o=null}
 if(!o||o.zt!=='compare'||!Array.isArray(o.cats)){$('cmp').innerHTML='<div class="note">That file isn&#39;t a Zelda Tools progress export.</div>';return}
 if(o.game!==D.game){$('cmp').innerHTML=`<div class="note">That file is for ${o.game==='botw'?'Breath of the Wild':'Tears of the Kingdom'}. Import it on that game's Stats tab.</div>`;return}
 localStorage.setItem(TH_KEY,JSON.stringify(o));drawCmp()});e.target.value=''};
$('forget').onclick=()=>{localStorage.removeItem(TH_KEY);drawCmp()};
function drawCmp(){const T=JSON.parse(localStorage.getItem(TH_KEY)||'null');$('forget').hidden=!T;
 if(!T){$('cmp').innerHTML='';return}
 const me=mine(),tc=Object.fromEntries(T.cats.map(c=>[c[0],c])),names=[...new Set([...me.cats.map(c=>c[0]),...T.cats.map(c=>c[0])])];
 const row=(label,a,b)=>`<div class="cr"><span title="${esc(label)}">${esc(label)}</span><div class="pair">`
  +`<div><div class="track"><i class="me" style="width:${a?pct(a[1],a[2]):0}%%"></i></div><em>${a?a[1]+' / '+a[2]:'&mdash;'}</em></div>`
  +`<div><div class="track"><i class="them" style="width:${b?pct(b[1],b[2]):0}%%"></i></div><em>${b?b[1]+' / '+b[2]:'&mdash;'}</em></div></div></div>`;
 $('cmp').innerHTML=`<div class="leg"><span><i style="background:#338ced"></i>${esc(me.name)}</span><span><i style="background:#e76624"></i>${esc(T.name)} (saved ${esc(T.when)})</span></div>`
  +row('Overall',['',me.done,me.total],['',T.done,T.total])
  +`<div class="cr"><span>Played</span><div class="note">${hrs(me.play)} vs ${hrs(T.play)} &middot; kills ${me.kills.toLocaleString()} vs ${(T.kills||0).toLocaleString()} &middot; dishes ${me.cooked} vs ${T.cooked||0}</div></div>`
  +names.map(n=>row(n,me.cats.find(c=>c[0]===n),tc[n])).join('')}
drawCmp();
</script></body></html>
"""


if __name__ == '__main__':
    game = (sys.argv[1] if len(sys.argv) > 1 else 'botw').lower()
    cfg = json.loads((HERE / 'config.json').read_text())
    if game not in cfg:
        raise SystemExit(f'{game} is not set up. Run setup.py.')
    d = gather(game, cfg[game])
    title = 'Breath of the Wild' if game == 'botw' else 'Tears of the Kingdom'
    out = HERE / f'{game}-stats.html'
    out.write_text(PAGE % {'deaths': "The game doesn't keep a death count." if game == 'botw' else "No death count: I couldn't find one in the save.", 'title': html.escape(title), 'saved': d['saved'], 'data': json.dumps(d).replace('</', '<\\/')}, encoding='utf-8')
    print(f"{d['play'] // 3600}h played, {sum(k[1] for k in d['kills'])} kills, {d['done']}/{d['total']} done, {d['cooked']} dishes\n{out}")
    if '--no-open' not in sys.argv:
        webbrowser.open(out.as_uri())
