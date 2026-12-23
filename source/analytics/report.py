"""Rapport HTML autonome (aucune dépendance externe, SVG inline, clair/sombre)."""
import html
from datetime import date

import numpy as np

from analytics.events import SITUATION_LABEL
from analytics.pool import SHOT_ZONES, Pool

E = html.escape


def f1(v, unit='', nd=1):
    return '–' if v is None else f'{v:.{nd}f}{unit}'


def p0(v):
    return '–' if v is None else f'{v:.0f} %'


CSS = """
:root{--bg:#f6f7f9;--surface:#fff;--text:#191919;--text2:#5c6370;--grid:#e3e6ea;--line:#c9ced6;
--A:#257de0;--B:#f47230;--water:#e8f3f7;--good:#0a7d32;--bad:#c0392b;--accent:#0b5cad}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--surface:#1b1e22;--text:#efefef;--text2:#9ca3ad;--grid:#2c3036;
--line:#3a4048;--A:#338ced;--B:#e76624;--water:#16252b;--good:#3ccf6e;--bad:#ff7a6b;--accent:#5aa2f0}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}
header{background:var(--surface);border-bottom:1px solid var(--grid);padding:20px 28px}
.score{display:flex;align-items:center;gap:22px;flex-wrap:wrap}.score .team{font-size:20px;font-weight:600}
.score .num{font-size:44px;font-weight:700;font-variant-numeric:tabular-nums}.chip{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:middle}
nav{position:sticky;top:0;z-index:5;background:var(--surface);border-bottom:1px solid var(--grid);padding:8px 28px;display:flex;gap:16px;flex-wrap:wrap;font-size:13px}
nav a{color:var(--text2);text-decoration:none}nav a:hover{color:var(--accent)}
main{max-width:1180px;margin:0 auto;padding:20px 28px 60px}
section{background:var(--surface);border:1px solid var(--grid);border-radius:10px;padding:18px 22px;margin:18px 0}
h2{font-size:18px;margin:0 0 4px}h3{font-size:15px;margin:16px 0 6px}.sub{color:var(--text2);font-size:13px;margin:0 0 12px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:820px){.grid2{grid-template-columns:1fr}}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.tile{border:1px solid var(--grid);border-radius:8px;padding:10px 12px}.tile .k{font-size:12px;color:var(--text2)}.tile .v{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right}
th:first-child,td:first-child{text-align:left}td:not(:first-child){white-space:nowrap}th{color:var(--text2);font-weight:600;cursor:pointer;user-select:none}
tr:hover td{background:color-mix(in srgb,var(--accent) 6%,transparent)}
.insights li{margin:6px 0}.warn{border-left:3px solid #d28e05;padding:8px 12px;background:color-mix(in srgb,#f2a600 10%,transparent);border-radius:4px;font-size:13.5px}
.cmp{display:grid;grid-template-columns:1fr 170px 1fr;align-items:center;gap:6px;font-size:13.5px;margin:3px 0}
.cmp .l{display:flex;justify-content:flex-end;align-items:center;gap:6px}.cmp .r{display:flex;align-items:center;gap:6px}
.cmp .lab{text-align:center;color:var(--text2)}.bar{height:12px;border-radius:0 4px 4px 0}.cmp .l .bar{border-radius:4px 0 0 4px}
svg text{fill:var(--text2);font-size:11px}.legend{font-size:12.5px;color:var(--text2);display:flex;gap:14px;flex-wrap:wrap;margin:6px 0}
footer{color:var(--text2);font-size:12px;text-align:center;padding:20px}
/* R105 : présentation modernisée */
body{font:15px/1.55 "Inter","Segoe UI Variable","Segoe UI",system-ui,-apple-system,Roboto,sans-serif;letter-spacing:-.005em}
header.hero{background:linear-gradient(135deg,#0b3c5d 0%,#0e6a8a 55%,#1593a8 100%);color:#fff;border:0;padding:26px 28px 22px}
.hero .meta{color:#cfe8f2;font-size:13px}.hero .board{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:18px;max-width:900px;margin:8px auto 0}
.hero .tm{font-size:22px;font-weight:700;display:flex;align-items:center;gap:10px}.hero .tm.b{justify-content:flex-end}
.hero .dot{width:16px;height:16px;border-radius:50%;border:2px solid #fff}
.hero .big{font-size:58px;font-weight:800;font-variant-numeric:tabular-nums;line-height:1;text-align:center;white-space:nowrap}
.hero .qs{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:12px}
.hero .q{background:rgba(255,255,255,.14);border-radius:999px;padding:3px 12px;font-size:13px;font-weight:600;font-variant-numeric:tabular-nums}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;max-width:900px;margin:18px auto 0}
.kpi{background:rgba(255,255,255,.1);border-radius:12px;padding:10px 12px}.kpi .k{font-size:12px;color:#cfe8f2}
.kpi .vv{display:flex;justify-content:space-between;font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}
.kpi .sb{display:flex;height:5px;border-radius:3px;overflow:hidden;margin-top:6px;background:rgba(255,255,255,.2)}.kpi .sb i{display:block;height:100%}.kpi .sb i+i{margin-left:2px}
.hero details{max-width:900px;margin:14px auto 0;font-size:12.5px;color:#d9eef5}.hero summary{cursor:pointer}
nav{flex-wrap:nowrap;overflow-x:auto;gap:6px;padding:8px 20px;scrollbar-width:thin;box-shadow:0 2px 8px rgba(0,0,0,.05)}
nav a{white-space:nowrap;padding:5px 12px;border-radius:999px;background:var(--bg);font-weight:500}nav a:hover{background:color-mix(in srgb,var(--accent) 12%,transparent)}
section{border:0;border-radius:16px;padding:22px 26px;box-shadow:0 1px 2px rgba(16,24,40,.06),0 4px 16px rgba(16,24,40,.05)}
h2{font-size:20px;font-weight:750;display:flex;align-items:center;gap:10px}h2::before{content:"";width:5px;height:22px;border-radius:3px;background:linear-gradient(var(--A),var(--B))}
.tile{border:0;background:var(--bg);border-radius:12px;padding:12px 14px}.tile .v{font-size:24px;font-weight:750}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em}td,th{border-bottom-color:color-mix(in srgb,var(--grid) 70%,transparent)}
.cmp2{display:grid;grid-template-columns:70px 1fr 70px;align-items:center;gap:4px 10px;margin:9px 0}
.cmp2 .lab{text-align:center;font-size:13px;color:var(--text2)}.cmp2 .va,.cmp2 .vb{font-variant-numeric:tabular-nums;font-size:15px}.cmp2 .vb{text-align:right}
.cmp2 .win{font-weight:800}.cmp2 .split{grid-column:1/4;display:flex;height:9px;border-radius:5px;overflow:hidden;background:var(--grid)}
.cmp2 .split i{display:block;height:100%}.cmp2 .split i+i{margin-left:2px}
.insight-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;padding:0;margin:0;list-style:none}
.insight-cards li{background:var(--bg);border-radius:12px;padding:10px 14px;margin:0;border-left:4px solid var(--accent);font-size:14px}
.donuts{display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}.donuts .lg{font-size:13px;line-height:1.8}
details.more>summary{cursor:pointer;color:var(--accent);font-weight:600;margin:10px 0}
.sbar{display:grid;grid-template-columns:130px 1fr 92px;align-items:center;gap:10px;margin:8px 0;font-size:13.5px}
.sbar .st{position:relative;height:16px;border-radius:8px;background:var(--grid);overflow:hidden}.sbar .st i{position:absolute;left:0;top:0;bottom:0;border-radius:8px}
.sbar .st i.t{opacity:.25}.sbar .sv{text-align:right;font-variant-numeric:tabular-nums}
body.coach .sub,body.coach #couverture,body.coach #qualite,body.coach .hero details,body.coach nav a.tech{display:none!important}
.modebtn{margin-left:auto;border:0;border-radius:999px;padding:5px 14px;background:var(--accent);color:#fff;font-weight:600;cursor:pointer;white-space:nowrap}
@media print{nav,.modebtn{display:none}section{box-shadow:none;break-inside:avoid}header.hero{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
.ptab{font-size:13px}.ptab td,.ptab th{padding:6px 7px;text-align:center}.ptab td.pn,.ptab th:first-child{text-align:left;white-space:nowrap}
.ptab tr.grp th{font-size:10.5px;color:var(--text2);border-bottom:0;padding-bottom:0;text-align:center;letter-spacing:.08em}
.ptab tbody tr:nth-child(even) td{background:color-mix(in srgb,var(--bg) 70%,transparent)}.ptab td.em{font-weight:800;font-size:14px}
.ptab .mb{position:relative;min-width:56px;height:20px;border-radius:5px;background:var(--grid);overflow:hidden}
.ptab .mb i{position:absolute;left:0;top:0;bottom:0;opacity:.35}.ptab .mb b{position:relative;line-height:20px;font-weight:650}
.ptab tfoot td{font-size:11.5px;color:var(--text2);border-top:2px solid var(--grid);border-bottom:0}
"""

SORT_JS = """document.querySelectorAll('table.sortable th').forEach((th,i)=>th.onclick=()=>{const tb=th.closest('table').tBodies[0];
const rows=[...tb.rows];const dir=th.dataset.d=th.dataset.d==='1'?'-1':'1';rows.sort((a,b)=>{const x=a.cells[i].dataset.v??a.cells[i].innerText,
y=b.cells[i].dataset.v??b.cells[i].innerText;const nx=parseFloat(x),ny=parseFloat(y);return (isNaN(nx)||isNaN(ny)?x.localeCompare(y):nx-ny)*dir});rows.forEach(r=>tb.appendChild(r))});"""


def _zone_of(x, y, pool):
    lat = abs(y - pool.width / 2)
    if x <= 2.0:
        return '0-2 m'
    if x <= 5.0:
        return '2-5 m axe' if lat <= 3.0 else '2-5 m aile'
    if x <= 8.0:
        return '5-8 m axe' if lat <= 4.0 else '5-8 m aile'
    return '+8 m'


def half_pool_svg(shots, pool, colour, w=380, depth_max=12.0):
    """R108 : demi-bassin vu du but attaqué (but en haut), zones colorées selon la réussite (buts / tirs),
    tirs marqués par leur issue (vert but, ambre arrêt, violet contré, gris hors cadre)."""
    depth = min(pool.length / 2, depth_max)
    s = w / pool.width
    top = 22
    h = depth * s + top + 46
    cx0 = pool.width / 2 * s
    Z = lambda d: top + d * s
    cnt = {}
    for e in shots:
        if e['x'] is None:
            continue
        z = _zone_of(e['x'], e['y'], pool)
        b_, t_ = cnt.get(z, (0, 0))
        cnt[z] = (b_ + (e['issue'] == 'but'), t_ + 1)
    out = [f'<svg viewBox="0 0 {w} {h:.0f}" width="100%" style="max-width:{w+40}px" role="img" aria-label="Carte des tirs">',
           '<defs><linearGradient id="wtr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d9eef6"/><stop offset="1" stop-color="#eef7fb"/></linearGradient></defs>',
           f'<rect x="0" y="{top}" width="{w}" height="{depth*s:.0f}" fill="url(#wtr)" rx="8"/>']
    # zones (rectangles) : couleur = réussite, opacité = volume
    def zfill(z):
        b_, t_ = cnt.get(z, (0, 0))
        if not t_:
            return 'none', 0
        r = b_ / t_
        col = '#0a7d32' if r >= .5 else '#f2a600' if r >= .3 else '#c0392b'
        return col, min(.26, .08 + .03 * t_)
    rects = {'0-2 m': [(0, 0, pool.width, 2)], '2-5 m axe': [(pool.width / 2 - 3, 2, 6, 3)],
             '2-5 m aile': [(0, 2, pool.width / 2 - 3, 3), (pool.width / 2 + 3, 2, pool.width / 2 - 3, 3)],
             '5-8 m axe': [(pool.width / 2 - 4, 5, 8, 3)],
             '5-8 m aile': [(0, 5, pool.width / 2 - 4, 3), (pool.width / 2 + 4, 5, pool.width / 2 - 4, 3)],
             '+8 m': [(0, 8, pool.width, depth - 8)]}
    for z, rs in rects.items():
        col, op = zfill(z)
        for x_, d_, ww, dd in rs:
            out.append(f'<rect x="{x_*s:.1f}" y="{Z(d_):.1f}" width="{ww*s:.1f}" height="{dd*s:.1f}" fill="{col}" fill-opacity="{op:.2f}" stroke="#ffffff" stroke-width="1.5"/>')
    for d, col, lab in ((2, '#e5484d', '2 m'), (5, '#f2a600', '5 m'), (6, '#30a46c', '6 m')):
        out.append(f'<line x1="0" x2="{w}" y1="{Z(d):.1f}" y2="{Z(d):.1f}" stroke="{col}" stroke-width="2" opacity=".8"/>'
                   f'<text x="-4" y="{Z(d)+4:.1f}" text-anchor="end" style="font-size:10px;font-weight:700;fill:{col}">{lab}</text>')
    gx0 = (pool.width / 2 - 1.5) * s
    out.append(f'<rect x="{gx0:.1f}" y="{top-12}" width="{3*s:.1f}" height="12" rx="2" fill="#fff" stroke="#1f2937" stroke-width="2.5"/>'
               + ''.join(f'<line x1="{gx0+k*3*s/6:.1f}" x2="{gx0+k*3*s/6:.1f}" y1="{top-11}" y2="{top-1}" stroke="#9aa4b2" stroke-width=".7"/>' for k in range(1, 6)))
    # étiquettes de zone en pastilles
    mid = pool.width / 2
    pos = {'0-2 m': (mid, 1.0), '2-5 m axe': (mid, 3.5), '5-8 m axe': (mid, 6.5), '+8 m': (mid, 10.0),
           '2-5 m aile': ((pool.width / 2 - 3) / 2, 3.5), '5-8 m aile': ((pool.width / 2 - 4) / 2, 6.5)}
    for z, (b_, t_) in cnt.items():
        px_, dd = pos[z]
        xs = [px_ * s] + ([w - px_ * s] if z.endswith('aile') else [])
        for xx in xs:
            lab = f'{b_}/{t_} · {100*b_/t_:.0f} %'
            ww = 7.2 * len(lab) + 10
            out.append(f'<g><rect x="{xx-ww/2:.1f}" y="{Z(dd)-10:.1f}" width="{ww:.1f}" height="19" rx="9.5" fill="#ffffff" fill-opacity=".92" stroke="#d0d7de"/>'
                       f'<text x="{xx:.1f}" y="{Z(dd)+4:.1f}" text-anchor="middle" style="font-size:11.5px;font-weight:700;fill:#1f2937">{lab}</text></g>')
    col_of = {'but': '#0a7d32', 'arret': '#f2a600', 'contre': '#8e6bd8'}
    for e in shots:
        if e['x'] is None:
            continue
        cx, cy = min(max(e['y'], .3), pool.width - .3) * s, top + min(max(e['x'], .2), depth - .3) * s
        tip = E(f"#{e['joueur'] or '?'} · {e['issue']} · {SITUATION_LABEL.get(e['situation'], e['situation'])} · {e['x']:.1f} m · P{e['periode']} {int(e['chrono']//60)}:{int(e['chrono']%60):02d}")
        c_ = col_of.get(e['issue'], '#8a94a3')
        if e['issue'] == 'but':
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.5" fill="{c_}" stroke="#fff" stroke-width="2"><title>{tip}</title></circle>')
        elif e['issue'] in ('arret', 'contre'):
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="#fff" stroke="{c_}" stroke-width="2.5"><title>{tip}</title></circle>')
        else:
            out.append(f'<path d="M{cx-4.5:.1f},{cy-4.5:.1f}L{cx+4.5:.1f},{cy+4.5:.1f}M{cx+4.5:.1f},{cy-4.5:.1f}L{cx-4.5:.1f},{cy+4.5:.1f}" stroke="{c_}" stroke-width="2.5" stroke-linecap="round"><title>{tip}</title></path>')
    ly = h - 24
    leg = [('#0a7d32', 'But', 'f'), ('#f2a600', 'Arrêté', 'o'), ('#8e6bd8', 'Contré', 'o'), ('#8a94a3', 'Hors cadre', 'x')]
    lx = 4
    for c_, l_, k_ in leg:
        mk = (f'<circle cx="{lx+5}" cy="{ly-4}" r="5" fill="{c_}"/>' if k_ == 'f' else
              f'<circle cx="{lx+5}" cy="{ly-4}" r="4.5" fill="#fff" stroke="{c_}" stroke-width="2.2"/>' if k_ == 'o' else
              f'<path d="M{lx+1},{ly-8}L{lx+9},{ly}M{lx+9},{ly-8}L{lx+1},{ly}" stroke="{c_}" stroke-width="2.2"/>')
        out.append(mk + f'<text x="{lx+14}" y="{ly}" style="font-size:11px;fill:var(--text2)">{l_}</text>')
        lx += 30 + 6.5 * len(l_)
    out.append(f'<text x="4" y="{ly+18}" style="font-size:10.5px;fill:var(--text2)">Fond de zone : vert ≥ 50 % de réussite, ambre ≥ 30 %, rouge &lt; 30 %</text>')
    out[0] = out[0].replace(f'viewBox="0 0 {w}', f'viewBox="-26 0 {w+28}')
    out.append('</svg>')
    return ''.join(out)


def heatmap_svg(grid, pool, colour, w=520, attack=None):
    ny, nx = grid.shape
    s = w / pool.length
    h = pool.width * s
    m = grid.max() or 1
    cells = []
    for j in range(ny):
        for i in range(nx):
            if grid[j, i] > 0:
                # R108 : rampe chaude lissée (jaune → orange → rouge), lisible même en petit
                r_ = (grid[j, i] / m) ** .7
                stops = ((255, 237, 160), (253, 141, 60), (189, 0, 38))
                k_ = min(1.0, r_) * 2
                c0, c1 = (stops[0], stops[1]) if k_ <= 1 else (stops[1], stops[2])
                f_ = k_ if k_ <= 1 else k_ - 1
                rgb = tuple(int(c0[q] + (c1[q] - c0[q]) * f_) for q in range(3))
                cells.append(f'<rect x="{i*s-s*.25:.1f}" y="{h-(j+1)*s-s*.25:.1f}" width="{s*1.5:.1f}" height="{s*1.5:.1f}" fill="rgb{rgb}" opacity="{.25+.7*r_:.2f}"><title>{grid[j,i]*100:.1f} % du temps</title></rect>')
    lines = ''.join(f'<line x1="{x*s:.1f}" x2="{x*s:.1f}" y1="0" y2="{h:.1f}" stroke="{c}" stroke-width="1.2" opacity=".55"/>'
                    for x, c in ((2, '#ec4647'), (5, '#f2a600'), (6, '#0aac23'), (pool.length / 2, 'var(--text2)'),
                                 (pool.length - 6, '#0aac23'), (pool.length - 5, '#f2a600'), (pool.length - 2, '#ec4647')))
    arrow = ''
    if attack in ('droite', 'gauche'):   # sens d'attaque de l'équipe (but attaqué)
        x0, x1 = (w * .38, w * .62) if attack == 'droite' else (w * .62, w * .38)
        arrow = (f'<line x1="{x0:.0f}" x2="{x1:.0f}" y1="{h-8:.0f}" y2="{h-8:.0f}" stroke="var(--text2)" stroke-width="1.5"/>'
                 f'<path d="M{x1:.0f},{h-8:.0f}l{-6 if attack=="droite" else 6},-4v8z" fill="var(--text2)"/>'
                 f'<text x="{w/2:.0f}" y="{h-12:.0f}" text-anchor="middle">attaque</text>')
    goals = ''.join(f'<rect x="{x:.1f}" y="{h/2-1.5*s:.1f}" width="4" height="{3*s:.1f}" rx="1" fill="#1f2937"/>' for x in (0, w - 4))
    return (f'<svg viewBox="0 0 {w} {h:.0f}" width="100%"><defs><filter id="hb" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="{s*.55:.1f}"/></filter>'
            f'<clipPath id="hc"><rect width="{w}" height="{h:.0f}" rx="6"/></clipPath></defs><rect width="{w}" height="{h:.0f}" fill="#e7f2f7" rx="6"/>'
            f'<g clip-path="url(#hc)"><g filter="url(#hb)">{"".join(cells)}</g></g>{lines}{goals}{arrow}</svg>')


def score_timeline_svg(S, w=760, h=270):
    """R109 : courbe du score (marches + aire), périodes en bandes, score final en bout de courbe, buts survolables."""
    tl = S['timeline']
    bornes = S.get('bornes_periodes') or {p: ((p - 1) * 480, p * 480) for p in S['periodes']}
    T = max(max(b[1] for b in bornes.values()), 1)
    mx = max([1] + [max(g['A'], g['B']) for g in tl])
    L, R, Tp, Bt = 30, 70, 12, 30
    px = lambda t: L + (w - L - R) * t / T
    py = lambda v: h - Bt - (h - Tp - Bt) * v / mx
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Évolution du score">']
    for i, p in enumerate(S['periodes']):
        x0, x1 = px(bornes[p][0]), px(bornes[p][1])
        if i % 2 == 0:
            out.append(f'<rect x="{x0:.1f}" y="{Tp}" width="{x1-x0:.1f}" height="{h-Tp-Bt}" fill="var(--bg)"/>')
        out.append(f'<text x="{(x0+x1)/2:.1f}" y="{h-10}" text-anchor="middle" style="font-size:12px;font-weight:700">P{p}</text>')
    step = max(1, round(mx / 5))
    for v in range(0, mx + 1, step):
        out.append(f'<line x1="{L}" x2="{w-R}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="var(--grid)" stroke-width=".8"/>'
                   f'<text x="{L-6}" y="{py(v)+4:.1f}" text-anchor="end">{v}</text>')
    for team, col in (('A', 'var(--A)'), ('B', 'var(--B)')):
        d = f'M{px(0):.1f},{py(0):.1f}'
        for g in tl:
            d += f'H{px(g["t"]):.1f}V{py(g[team]):.1f}'
        d += f'H{px(T):.1f}'
        out.append(f'<path d="{d}V{py(0):.1f}H{px(0):.1f}Z" fill="{col}" opacity=".10"/>'
                   f'<path d="{d}" fill="none" stroke="{col}" stroke-width="3" stroke-linejoin="round"/>')
        fin = tl[-1][team] if tl else 0
        out.append(f'<text x="{w-R+8}" y="{py(fin)+5:.1f}" style="font-size:16px;font-weight:800;fill:{col}">{fin}</text>'
                   f'<text x="{w-R+8}" y="{py(fin)+19:.1f}" style="font-size:10px">{E(S["noms"][team][:10])}</text>')
        for g in tl:
            if g['equipe'] == team:
                out.append(f'<circle cx="{px(g["t"]):.1f}" cy="{py(g[team]):.1f}" r="4.5" fill="{col}" stroke="var(--surface)" stroke-width="2">'
                           f'<title>{E(S["noms"][team])} #{E(g["joueur"] or "?")} → {g["A"]}-{g["B"]} ({E(SITUATION_LABEL.get(g["situation"], ""))})</title></circle>')
    out.append('</svg>')
    return ''.join(out)


def period_bars_svg(S, w=760, h=210):
    """R109 : buts (barre pleine) et tirs (barre claire) par période, pour les deux équipes."""
    pers = S['periodes']
    A, B = S['equipes']['A'], S['equipes']['B']
    pp = {T: S['equipes'][T]['par_periode'] for T in 'AB'}
    mx = max([1] + [pp[T][p]['tirs'] for T in 'AB' for p in pers])
    L, Bt, Tp = 10, 28, 16
    gw = (w - L * 2) / len(pers)
    bw = min(46, gw / 3)
    py = lambda v: h - Bt - (h - Tp - Bt) * v / mx
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Buts et tirs par période">']
    for i, p in enumerate(pers):
        cx = L + gw * (i + .5)
        for k, T in enumerate('AB'):
            x = cx - bw - 3 + k * (bw + 6)
            r = pp[T][p]
            out.append(f'<rect x="{x:.1f}" y="{py(r["tirs"]):.1f}" width="{bw:.1f}" height="{py(0)-py(r["tirs"]):.1f}" rx="5" fill="var(--{T})" opacity=".22"><title>{E(S["noms"][T])} P{p} : {r["tirs"]} tirs</title></rect>'
                       f'<rect x="{x:.1f}" y="{py(r["buts"]):.1f}" width="{bw:.1f}" height="{py(0)-py(r["buts"]):.1f}" rx="5" fill="var(--{T})"><title>{E(S["noms"][T])} P{p} : {r["buts"]} buts / {r["tirs"]} tirs</title></rect>'
                       f'<text x="{x+bw/2:.1f}" y="{py(r["buts"])-5:.1f}" text-anchor="middle" style="font-size:14px;font-weight:800;fill:var(--text)">{r["buts"]}</text>')
        out.append(f'<text x="{cx:.1f}" y="{h-8}" text-anchor="middle" style="font-size:12px;font-weight:700">P{p}</text>')
    out.append(f'<line x1="{L}" x2="{w-L}" y1="{py(0):.1f}" y2="{py(0):.1f}" stroke="var(--line)"/></svg>')
    return (''.join(out) + f'<div class="legend"><span><span class="chip" style="background:var(--A)"></span>{E(A["nom"])}</span>'
            f'<span><span class="chip" style="background:var(--B)"></span>{E(B["nom"])}</span><span>barre pleine = buts · barre claire = tirs</span></div>')


def situation_bars(X, T):
    """R109 : réussite par situation de jeu en barres (buts / tirs)."""
    rows = [(SITUATION_LABEL.get(k, k), v) for k, v in X['par_situation'].items() if v['tirs']]
    if not rows:
        return '<p class="sub">Aucun tir.</p>'
    mx = max(v['tirs'] for _, v in rows)
    return ''.join(f'<div class="sbar"><div class="sl">{E(l)}</div><div class="st"><i class="t" style="width:{100*v["tirs"]/mx:.0f}%;background:var(--{T})"></i>'
                   f'<i class="b" style="width:{100*v["buts"]/mx:.0f}%;background:var(--{T})"></i></div>'
                   f'<div class="sv"><b>{v["buts"]}/{v["tirs"]}</b> {p0(v["pct"])}</div></div>' for l, v in rows)


def goals_table(S, video_link=None, noms=None):
    """Liste des buts (instant, buteuse, passeuse, situation, score) avec lien vers l'instant vidéo codé."""
    tl = S['timeline']
    if not tl:
        return ''
    link = str(video_link or '')
    rows = []
    for g in tl:
        c = int(g.get('chrono') or 0)
        vs = g.get('video_s')
        play = (f'<a href="{E(link)}{vs:.0f}" title="Revoir à {vs:.0f} s">▶ {int(vs) // 60}:{int(vs) % 60:02d}</a>'
                if link and vs is not None else '–')
        rows.append(f'<tr><td>P{g["periode"]} {c // 60:02d}:{c % 60:02d}</td>'
                    f'<td><span class="chip" style="background:var(--{g["equipe"]})"></span>{E(S["noms"][g["equipe"]])}</td>'
                    f'<td>#{E(g["joueur"] or "?")} {E((noms or {}).get(g["equipe"], {}).get(str(g["joueur"]), ""))}</td>'
                    f'<td>{("#" + E(g["passeuse"]) + " " + E((noms or {}).get(g["equipe"], {}).get(str(g["passeuse"]), ""))) if g.get("passeuse") else "–"}</td>'
                    f'<td>{E(SITUATION_LABEL.get(g["situation"], g["situation"]))}</td><td><b>{g["A"]}–{g["B"]}</b></td><td>{play}</td></tr>')
    return (f'<details class="more"><summary id="listeButs">Liste des buts ({len(rows)}) — buteuse, passe décisive, situation, vidéo</summary><div style="overflow-x:auto"><table><thead><tr><th>Instant</th><th>Équipe</th>'
            '<th>Buteuse</th><th>Passe déc.</th><th>Situation</th><th>Score</th><th>Vidéo</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div></details>')


def fouls_table(S, video_link=None):
    """Exclusions et penalties concédés (instant, fautive, provoquée par, but adverse dans les 20 s, lien vidéo)."""
    rows_in = S.get('fautes_graves') or []
    if not rows_in:
        return ''
    link = str(video_link or '')
    rows = []
    for f in rows_in:
        c = int(f.get('chrono') or 0)
        vs = f.get('video_s')
        play = (f'<a href="{E(link)}{vs:.0f}" title="Revoir à {vs:.0f} s">▶ {int(vs) // 60}:{int(vs) % 60:02d}</a>'
                if link and vs is not None else '–')
        kind = 'Penalty concédé' if f['type'] == 'penalty_concede' else 'Exclusion'
        rows.append(f'<tr><td>P{f["periode"]} {c // 60:02d}:{c % 60:02d}</td>'
                    f'<td><span class="chip" style="background:var(--{f["equipe"]})"></span>{E(S["noms"][f["equipe"]])}</td>'
                    f'<td>{kind}</td><td>{("#" + E(f["joueur"])) if f.get("joueur") else "–"}</td>'
                    f'<td>{("#" + E(f["provoquee_par"])) if f.get("provoquee_par") else "–"}</td>'
                    f'<td>{"oui" if f["but_adverse_20s"] else "non"}</td><td>{play}</td></tr>')
    return ('<h3 id="listeExclusions">Exclusions et penalties</h3><div style="overflow-x:auto"><table><thead><tr><th>Instant</th>'
            '<th>Équipe fautive</th><th>Faute</th><th>Fautive</th><th>Provoquée par</th><th>But adverse ≤ 20 s</th><th>Vidéo</th>'
            '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
            '<p class="sub">« But adverse ≤ 20 s » : but codé de l\'équipe adverse dans les 20 s suivantes de la même période '
            '(durée d\'une exclusion) ; « – » = non codé.</p>')


def goalkeepers_table(S):
    """Arrêts par gardienne (tirs cadrés subis codés avec la colonne « gardienne »)."""
    gks = [(k, c) for k, c in S['joueuses'].items() if c.get('gk_cadres')]
    if not gks:
        return ('<p class="sub" id="gardiennes">Arrêts par gardienne non mesurés : renseigner la colonne « gardienne » '
                '(bonnet de la gardienne adverse) sur les tirs cadrés.</p>')
    rows = ''.join(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} #{E(j)}</td>'
                   f'<td>{c.get("gk_arrets", 0)}</td><td>{c.get("gk_buts", 0)}</td><td>{c["gk_cadres"]}</td>'
                   f'<td>{p0(100 * c.get("gk_arrets", 0) / c["gk_cadres"])}</td></tr>'
                   for (t, j), c in sorted(gks, key=lambda kv: kv[0]))
    return ('<h3 id="gardiennes">Par gardienne</h3><table><thead><tr><th>Gardienne</th><th>Arrêts</th><th>Buts encaissés</th>'
            f'<th>Tirs cadrés subis</th><th>% arrêts</th></tr></thead><tbody>{rows}</tbody></table>'
            '<p class="sub">Seuls les tirs où la gardienne est codée sont comptés (le total équipe ci-dessus reste la référence).</p>')


def cmp_row(label, a, b, fmt=lambda v: f'{v:g}', higher_better=True):
    """R105 : barre partagée (part de chaque équipe), valeur la plus haute en gras ; ligne masquée si 0 – 0."""
    if a is None and b is None:
        return (f'<div class="cmp2"><span class="va">–</span><div class="lab">{E(label)}</div><span class="vb">–</span></div>')
    av, bv = a or 0, b or 0
    if av == 0 and bv == 0:
        return ''
    tot = av + bv
    wa = 100 * av / tot
    ca, cb = ('win' if av > bv else ''), ('win' if bv > av else '')
    return (f'<div class="cmp2"><span class="va {ca}">{"–" if a is None else fmt(a)}</span><div class="lab">{E(label)}</div>'
            f'<span class="vb {cb}">{"–" if b is None else fmt(b)}</span>'
            f'<div class="split"><i style="width:{wa:.1f}%;background:var(--A)"></i><i style="width:{100-wa:.1f}%;background:var(--B)"></i></div></div>')


def _keep_rows(*rows):
    """R105 : lignes sans aucune donnée (– partout, 0/0) retirées des tableaux : moins de bruit."""
    empty = lambda v: str(v).strip() in ('–', '', 'None') or str(v).startswith('0/0')
    _keep_rows.hidden = [r[0] for r in rows if all(empty(v) for v in r[1:])]
    return [r for r in rows if not all(empty(v) for v in r[1:])]


def donut_svg(parts, center='', sub='', size=132):
    """R105 : anneau (parts = [(libellé, valeur, couleur)])."""
    import math
    tot = sum(v for _, v, _ in parts) or 1
    r, cx = size / 2 - 12, size / 2
    out = [f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" role="img">',
           f'<circle cx="{cx}" cy="{cx}" r="{r}" fill="none" stroke="var(--grid)" stroke-width="18"/>']
    a0 = -math.pi / 2
    for lab, v, col in parts:
        if not v:
            continue
        a1 = a0 + 2 * math.pi * v / tot - 0.0001
        large = 1 if a1 - a0 > math.pi else 0
        x0, y0, x1, y1 = cx + r * math.cos(a0), cx + r * math.sin(a0), cx + r * math.cos(a1), cx + r * math.sin(a1)
        out.append(f'<path d="M{x0:.2f},{y0:.2f} A{r},{r} 0 {large} 1 {x1:.2f},{y1:.2f}" fill="none" stroke="{col}" stroke-width="18"><title>{E(lab)} : {v} ({100*v/tot:.0f} %)</title></path>')
        a0 = a1
    out.append(f'<text x="{cx}" y="{cx+2}" text-anchor="middle" style="font-size:24px;font-weight:800;fill:var(--text)">{E(center)}</text>'
               f'<text x="{cx}" y="{cx+20}" text-anchor="middle" style="font-size:11px">{E(sub)}</text></svg>')
    lg = ''.join(f'<div><span class="chip" style="background:{c}"></span>{E(l)} <b>{v}</b></div>' for l, v, c in parts if v)
    return f'<div class="donuts">{"".join(out)}<div class="lg">{lg}</div></div>'


def insights(S, spatial=None):
    A, B = S['equipes']['A'], S['equipes']['B']
    out = []
    for T, X, O in (('A', A, B), ('B', B, A)):
        n = X['nom']
        if X['sup_occasions']:
            vs = (f" ; adversaire : {O['sup_buts']}/{O['sup_occasions']} ({p0(O['sup_pct'])})" if O['sup_occasions'] else '')
            out.append(f"<b>{E(n)}</b> convertit {X['sup_buts']}/{X['sup_occasions']} supériorités ({p0(X['sup_pct'])}){vs}.")
        z = X['par_zone']
        if z and X['buts']:
            close = sum(v['buts'] for k, v in z.items() if k.startswith(('0-2', '2-5')))
            # Dénominateur = buts localisés : un but sans coordonnées n'est ni « près » ni « loin ».
            located = sum(v['buts'] for v in z.values())
            big = [(k, v) for k, v in z.items() if v['tirs'] >= 4]
            best = max(big, key=lambda kv: kv[1]['pct'] or 0) if big else None
            vol = max(z.items(), key=lambda kv: kv[1]['tirs'])
            unlocated = X['buts'] - located
            where = (f"{close} des {located} buts placés sur la carte sont marqués à moins de 5 m"
                     + (f" ({unlocated} but{'s' if unlocated > 1 else ''} sans position)" if unlocated else '')) if located else "aucun but placé sur la carte"
            out.append(f"<b>{E(n)}</b> : {where}. Zone la plus utilisée : {vol[0]} ({vol[1]['tirs']} tirs)"
                       + (f" ; la plus efficace : {best[0]} ({best[1]['buts']}/{best[1]['tirs']})." if best else '.'))
        if X['contre_attaques']:
            ca_, cb_ = X['contre_attaques'], X['contre_attaques_buts']
            out.append(f"<b>{E(n)}</b> : {cb_} but{'s' if cb_ > 1 else ''} sur {ca_} contre-attaque{'s' if ca_ > 1 else ''}.")
        if X['pertes'] and X['possessions']:
            out.append(f"<b>{E(n)}</b> perd le ballon sur {p0(X['pct_pertes'])} de ses possessions ({X['pertes']} perte{'s' if X['pertes'] > 1 else ''}).")
    diff = (A['exclusions_obtenues'] - B['exclusions_obtenues'])
    if diff:
        lead = A if diff > 0 else B
        out.append(f"Bilan des exclusions favorable à <b>{E(lead['nom'])}</b> (+{abs(diff)}) : chaque exclusion offre 20 s de jeu à 6 contre 5, principale situation spéciale du jeu.")
    for T in 'AB':
        X = S['equipes'][T]
        if X['buts_periode']:
            g = max(X['buts_periode'].values())
            best = [p for p, v in sorted(X['buts_periode'].items()) if v == g]
            if g and len(best) < len(X['buts_periode']):
                which = (f"P{best[0]} ({g} but{'s' if g > 1 else ''})" if len(best) == 1 else
                         f"{', '.join(f'P{p}' for p in best[:-1])} et P{best[-1]} à égalité ({g} but{'s' if g > 1 else ''} chacune)")
                out.append(f"Meilleure période de {E(X['nom'])} : {which} ; plus longue série : {S['meilleure_serie'][T]} buts consécutifs.")
            elif g and len(best) > 1:
                out.append(f"{E(X['nom'])} marque autant dans chaque période ({g} but{'s' if g > 1 else ''}) ; "
                           f"plus longue série : {S['meilleure_serie'][T]} buts consécutifs.")
    for T in 'AB':
        X = S['equipes'][T]
        pz, c, tr = X.get('passes', {}), X.get('choix_tir', {}), X.get('transitions', {})
        if pz.get('passes'):
            out.append(f"{E(X['nom'])} : {pz['reussies']}/{pz['passes']} passes réussies ({p0(pz['pct'])}, au plus), jeu articulé autour de la #{E(pz['plaque_tournante'] or '?')}.")
        if c.get('tirs_localises', 0) >= 5 and c.get('buts_attendus_match') is not None:
            d = c['buts'] - c['buts_attendus_match']
            out.append(f"Finition de {E(X['nom'])} : {'+' if d >= 0 else ''}{d:.1f} but(s) par rapport au taux de réussite du match dans les mêmes zones ; "
                       f"{p0(c['part_tirs_faible_rendement'])} des tirs pris dans des zones à faible rendement.")
        if tr.get('possessions_adverses_apres_perte'):
            out.append(f"Après une perte de {E(X['nom'])}, l'adversaire marque sur {tr['buts_encaisses_apres_perte']}/{tr['possessions_adverses_apres_perte']} possessions : indicateur du repli défensif.")
    if spatial:
        for T in 'AB':
            s = spatial.get(T)
            if s and s.get('sup_num_6m') is not None:
                out.append(f"{E(S['noms'][T])} est en surnombre dans la zone des 6 m adverse {p0(100*s['sup_num_6m'])} du temps suivi ; "
                           f"joueuses à plus de 2 m d'une adversaire : {p0(100*(s['libres_2m'] or 0))}.")
    return out


def build(S, *, title='Rapport de match', meta=None, spatial=None, physics=None, heat=None, pool=None, tracking_quality=None, banner=None, events=None, coverage=None, snaps=None, player_heat=None, attack=None):
    pool = pool or Pool()
    A, B = S['equipes']['A'], S['equipes']['B']
    meta = meta or {}
    secs = []
    nav = [('cles', 'Points clés'), ('comparatif', 'Comparatif'), ('score', 'Score'),
           ('periodes', 'Par période'), ('tirs', 'Tirs'), ('situations', 'Supériorité / infériorité'), ('possessions', 'Possessions'),
           ('passes', 'Passes & réseau'), ('defense', 'Défense & gardiennes'), ('joueuses', 'Joueuses')]
    if spatial:
        nav.append(('spatial', 'Occupation & physique'))
    if snaps:
        nav.append(('tir3d', 'Tirs en 3D'))
    if coverage:
        nav.append(('couverture', 'Couverture & justesse'))
    nav.append(('qualite', 'Qualité des données'))

    ins = insights(S, spatial)
    secs.append(f'<section id="cles"><h2>Points clés</h2><p class="sub">Générés automatiquement à partir des données ; à valider par le staff.</p>'
                f'<ul class="insights insight-cards">{"".join(f"<li>{i}</li>" for i in ins) or "<li>Pas assez de données codées.</li>"}</ul></section>')
    if coverage:
        badge = {'Mesuré': ('var(--good)', '●'), 'Partiel': ('#d28e05', '◐'), 'Non mesuré': ('var(--text2)', '○')}
        cov_sec = ('<section id="couverture"><h2>Couverture des 12 familles statistiques et justesse</h2>'
                    '<p class="sub">Une valeur non mesurée n\'est jamais remplacée par zéro. « Justesse » : contrôles réellement faits (feuille officielle, actions vérifiées) — '
                    + (f'<a href="{E(meta["verifier"])}">vérifier d\'autres actions</a> pour la mesurer et l\'améliorer.' if meta.get('verifier') else 'à mesurer en vérifiant des actions.') + '</p>'
                    '<table><thead><tr><th>Famille</th><th style="text-align:left">Statut</th><th style="text-align:left">Source</th><th style="text-align:left">Justesse</th><th style="text-align:left">Données nécessaires</th></tr></thead><tbody>'
                    + ''.join(f'<tr><td>{E(r["famille"])}</td><td style="text-align:left;color:{badge[r["statut"]][0]}">{badge[r["statut"]][1]} {r["statut"]}</td>'
                              f'<td style="text-align:left;white-space:normal">{E(r.get("source") or "–")}</td>'
                              f'<td style="text-align:left;white-space:normal">{E(r.get("justesse") or "non évaluée")}</td>'
                              f'<td style="text-align:left;white-space:normal">{E(r["prerequis"])}</td></tr>' for r in coverage) + '</tbody></table></section>')

    rows = [('Buts', A['buts'], B['buts'], None), ('Tirs', A['tirs'], B['tirs'], None),
            ('Réussite au tir %', A['pct_tir'], B['pct_tir'], lambda v: f'{v:.0f} %'),
            ('Tirs cadrés %', A['pct_cadre'], B['pct_cadre'], lambda v: f'{v:.0f} %'),
            ('Possessions', A['possessions'], B['possessions'], None),
            ('Buts / possession', A['buts_par_possession'], B['buts_par_possession'], lambda v: f'{v:.2f}'),
            ('Exclusions obtenues', A['exclusions_obtenues'], B['exclusions_obtenues'], None),
            ('Supériorité %', A['sup_pct'], B['sup_pct'], lambda v: f'{v:.0f} %'),
            ('Contre-attaques', A['contre_attaques'], B['contre_attaques'], None),
            ('Interceptions', A['interceptions'], B['interceptions'], None),
            ('Pertes de balle', A['pertes'], B['pertes'], None), ('Contres', A['contres'], B['contres'], None),
            ('Arrêts gardienne', A['arrets'], B['arrets'], None), ('Arrêts %', A['pct_arrets'], B['pct_arrets'], lambda v: f'{v:.0f} %'),
            ('Sprints gagnés', A['sprints'], B['sprints'], None)]
    # Une ligne dont le type d'événement n'est jamais codé dans le match affiche « – (non codé) », jamais 0 – 0.
    coded = set(S.get('types_codes') or [])

    def nc(value, *types):
        """Valeur, ou « – » (non codé) quand aucun de ces types n'est codé dans le match."""
        return value if S.get('types_codes') is None or set(types) & coded else '–'
    if S.get('types_codes') is not None:
        needs = {'Possessions': {'possession'}, 'Exclusions obtenues': {'exclusion'}, 'Contre-attaques': {'possession'},
                 'Interceptions': {'interception'}, 'Pertes de balle': {'perte', 'possession'}, 'Contres': {'contre'},
                 'Arrêts gardienne': {'tir'}, 'Sprints gagnés': {'sprint'}}
        rows = [(f'{l} (non codé)', None, None, f) if l in needs and not needs[l] & coded else (l, a, b, f)
                for l, a, b, f in rows]
    secs.append('<section id="comparatif"><h2>Comparatif des équipes</h2>'
                f'<div class="legend"><span><span class="chip" style="background:var(--A)"></span>{E(A["nom"])}</span>'
                f'<span><span class="chip" style="background:var(--B)"></span>{E(B["nom"])}</span></div>'
                + ''.join(cmp_row(l, a, b, f or (lambda v: f'{v:g}')) for l, a, b, f in rows) + '</section>')

    per = ''.join(f'<th>P{p}</th>' for p in S['periodes'])
    tr = lambda X: f'<tr><td>{E(X["nom"])}</td>' + ''.join(f'<td>{X["buts_periode"].get(p, 0)}</td>' for p in S['periodes']) + f'<td><b>{X["buts"]}</b></td></tr>'
    secs.append(f'<section id="score"><h2>Évolution du score</h2><p class="sub">Survoler un point pour la buteuse et la situation.</p>'
                f'{score_timeline_svg(S)}<table><thead><tr><th>Équipe</th>{per}<th>Total</th></tr></thead><tbody>{tr(A)}{tr(B)}</tbody></table>'
                f'{goals_table(S, meta.get("video_link"), meta.get("noms_joueuses"))}</section>')

    def per_table(X):
        pp = X['par_periode']
        return ('<table><thead><tr><th>Période</th><th>Buts</th><th>Encaissés</th><th>Tirs</th><th>%</th><th>Possessions</th>'
                '<th>Excl. obtenues</th><th>Pertes</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>P{p}</td><td>{r["buts"]}</td><td>{r["encaisses"]}</td><td>{r["tirs"]}</td><td>{p0(r["pct"])}</td>'
                          f'<td>{nc(r["possessions"], "possession")}</td><td>{nc(r["exclusions_obtenues"], "exclusion")}</td>'
                          f'<td>{nc(r["pertes"], "perte", "possession")}</td></tr>' for p, r in pp.items())
                + '</tbody></table>' + ('' if S.get('types_codes') is None or {'possession', 'exclusion', 'perte'} <= coded
                                        else '<p class="sub">« – » : type d\'action non codé dans ce match (non mesuré, pas zéro).</p>'))
    secs.append('<section id="periodes"><h2>Dynamique par période</h2>' + period_bars_svg(S)
                + '<details class="more"><summary>Détail par période (possessions, exclusions, pertes)</summary><div class="grid2">'
                + ''.join(f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])}</h3>{per_table(X)}</div>' for T, X in (('A', A), ('B', B)))
                + '</div></details></section>')

    shots = [e for e in (events or []) if e['type'] == 'tir']
    def zone_table(X):
        body = ''.join(f'<tr><td>{z}</td><td>{X["par_zone"][z]["buts"]}/{X["par_zone"][z]["tirs"]}</td><td>{p0(X["par_zone"][z]["pct"])}{" <span class=sub>(n faible)</span>" if X["par_zone"][z]["tirs"] < 4 else ""}</td></tr>'
                       for z in SHOT_ZONES if z in X['par_zone'])
        return f'<table><thead><tr><th>Zone</th><th>Buts/tirs</th><th>%</th></tr></thead><tbody>{body or "<tr><td colspan=3>Tirs non localisés</td></tr>"}</tbody></table>'
    def choice(X):
        c = X['choix_tir']
        if not c['tirs_localises']:
            return ''
        exp = c['buts_attendus_match']
        return (f'<p class="sub"><b>Choix de tir</b> : {c["buts"]} buts pour {exp:.1f} attendus au taux de réussite du match dans les mêmes zones '
                f'({"+" if c["buts"] - exp >= 0 else ""}{c["buts"] - exp:.1f}) ; {p0(c["part_tirs_faible_rendement"])} des tirs pris de +8 m ou des ailes à 5-8 m (penalties exclus).</p>')
    LAB = dict(but='buts', arret='arrêtés', hors_cadre='hors cadre', contre='contrés', poteau='poteau')
    def shot_donut(X):
        iss = X['issues']
        return donut_svg([('But', iss.get('but', 0), 'var(--good)'), ('Arrêté', iss.get('arret', 0), '#f2a600'),
                          ('Contré', iss.get('contre', 0), '#8e6bd8'), ('Hors cadre / poteau', iss.get('hors_cadre', 0) + iss.get('poteau', 0), 'var(--line)')],
                         p0(X['pct_tir']), f"{X['buts']}/{X['tirs']} tirs")

    def issues(X):
        return ' · '.join(f'{v} {LAB.get(k, k)}' for k, v in X['issues'].most_common())
    secs.append('<section id="tirs"><h2>Tirs : où, comment, avec quelle réussite</h2>'
                '<p class="sub">Vue depuis le but attaqué. Chaque zone porte buts / tirs et sa réussite (les deux ailes forment une zone) ; '
                'survoler un tir pour la tireuse et l\'instant. Tirs de plus de 12 m posés sur le bord bas.</p><div class="grid2">'
                + ''.join(f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])} — {X["buts"]}/{X["tirs"]} ({p0(X["pct_tir"])})</h3>'
                          f'{half_pool_svg([e for e in shots if e["equipe"]==T], pool, f"var(--{T})")}'
                          f'{shot_donut(X)}<p class="sub">{E(issues(X))} · distance moyenne {f1(X["distance_tir_moy"]," m")}</p>{zone_table(X)}{choice(X)}</div>'
                          for T, X in (('A', A), ('B', B))) + '</div></section>')

    def sit_table(X):
        return ('<table><thead><tr><th>Situation</th><th>Buts/tirs</th><th>%</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{SITUATION_LABEL[s]}</td><td>{v["buts"]}/{v["tirs"]}</td><td>{p0(v["pct"])}</td></tr>' for s, v in X['par_situation'].items())
                + '</tbody></table>')
    secs.append('<section id="situations"><h2>Supériorité, infériorité et situations de tir</h2>'
                '<div class="tiles">' + ''.join(
                    f'<div class="tile"><div class="k">{E(X["nom"])} — supériorité : buts / occasions à 6 c 5</div><div class="v">{X["sup_buts"]}/{X["sup_occasions"]} · {p0(X["sup_pct"])}</div></div>'
                    f'<div class="tile"><div class="k">{E(X["nom"])} — infériorités défendues sans encaisser</div><div class="v">{X["inf_occasions"]-X["inf_buts_encaisses"]}/{X["inf_occasions"]} · {p0(X["inf_pct_defendu"])}</div></div>'
                    f'<div class="tile"><div class="k">{E(X["nom"])} — penalties obtenus</div><div class="v">{X["penalties_obtenus"]}</div></div>'
                    for X in (A, B)) + '</div><h3>Réussite au tir par situation de jeu</h3><div class="grid2">'
                + ''.join(f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])}</h3>{situation_bars(X, T)}</div>' for T, X in (('A', A), ('B', B))) + '</div></section>')

    def possession_timeline():
        """R101 : chronologie des possessions (changements de possession visibles), une bande par période."""
        ev = [e for e in (events or []) if e.get('type') == 'possession']
        if not ev:
            return ''
        import re as _re
        sym = dict(but=('●', 'But'), tir_arrete=('◐', 'Tir arrêté'), tir_hors_cadre=('○', 'Tir hors cadre'),
                   tir_contre=('◑', 'Tir contré'), tir_rate=('○', 'Tir sans but'), passe_interceptee=('✕', 'Passe interceptée'),
                   mauvaise_passe=('✕', 'Mauvaise passe'), ballon_perdu=('✕', 'Ballon perdu'), temps_30s=('⌛', '30 s'),
                   perte=('✕', 'Perte'), exclusion_obtenue=('!', 'Exclusion obtenue'), penalty_obtenu=('P', 'Penalty obtenu'),
                   fin_periode=('|', 'Fin de période'))
        W, lh = 760, 34
        pers = sorted({e['periode'] for e in ev})
        out = [f'<h3>Chronologie des possessions</h3><p class="sub">Chaque bande = une possession (couleur de l\'équipe), '
               'de son début au changement de possession ; hachures = contre-attaque. Symbole de fin : ● but, ◐ arrêt, ◑ contré, '
               '○ hors cadre / sans but, ✕ perte, ⌛ 30 s, ! exclusion obtenue, P penalty obtenu. Survoler pour le détail.</p>'
               f'<svg viewBox="0 0 {W} {len(pers)*lh+24}" width="100%"><defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#fff" stroke-width="2" opacity=".7"/></pattern></defs>']
        x0 = 34
        sc = (W - x0 - 6) / 480.0
        for i, p in enumerate(pers):
            y = 6 + i * lh
            out.append(f'<text x="2" y="{y+17}" style="font-size:11px;fill:var(--text2)">P{p}</text>'
                       f'<rect x="{x0}" y="{y}" width="{480*sc:.0f}" height="24" fill="var(--grid)" rx="3"/>')
            pe = [e for e in ev if e['periode'] == p]
            for k, e in enumerate(pe):
                t0 = e['t'] - e['debut_periode_t']
                t1 = (pe[k + 1]['t'] - e['debut_periode_t']) if k + 1 < len(pe) else min(480.0, t0 + 30.0)
                t1 = min(t1, t0 + 40.0)
                if t1 <= t0:
                    continue
                m = _re.search(r'fin=([a-z_0-9]+)', e.get('note') or '')
                f_ = m.group(1) if m else e['issue']
                s_, l_ = sym.get(f_, ('·', f_))
                ca = e.get('situation') == 'contre_attaque'
                tip = f"{S['noms'][e['equipe']]} · P{p} {int((480-t0)//60)}:{int((480-t0)%60):02d} → {l_}" + (' · contre-attaque' if ca else '')
                xx, ww = x0 + t0 * sc, max(2.0, (t1 - t0) * sc - 1)
                out.append(f'<g><title>{E(tip)}</title><rect x="{xx:.1f}" y="{y+2}" width="{ww:.1f}" height="20" rx="2" fill="var(--{e["equipe"]})" opacity=".85"/>'
                           + (f'<rect x="{xx:.1f}" y="{y+2}" width="{ww:.1f}" height="20" fill="url(#hatch)"/>' if ca else '')
                           + f'<text x="{xx+ww-1:.1f}" y="{y+16}" text-anchor="end" style="font-size:11px;fill:#fff;font-weight:700">{s_}</text></g>')
        for mnt in range(0, 9):
            out.append(f'<text x="{x0+mnt*60*sc:.0f}" y="{len(pers)*lh+20}" text-anchor="middle" style="font-size:10px;fill:var(--text2)">{8-mnt}:00</text>')
        out.append('</svg>')
        return ''.join(out)

    def poss_table(X):
        # R101 : fins de possession détaillées, regroupées comme water-polo-stats (tir / perte / faute obtenue / autre)
        lab = dict(but='But', tir_arrete='Tir arrêté', tir_hors_cadre='Tir hors cadre', tir_contre='Tir contré',
                   tir_rate='Tir sans but (issue non vue)', passe_interceptee='Passe interceptée', mauvaise_passe='Mauvaise passe',
                   ballon_perdu='Ballon perdu / volé', temps_30s='Temps de possession écoulé', perte='Perte (type non vu)',
                   exclusion_obtenue='Exclusion obtenue', penalty_obtenu='Penalty obtenu', fin_30s='Temps de possession écoulé',
                   fin_periode='Fin de période')
        grp = dict(but='Tir', tir_arrete='Tir', tir_hors_cadre='Tir', tir_contre='Tir', tir_rate='Tir',
                   passe_interceptee='Perte', mauvaise_passe='Perte', ballon_perdu='Perte', temps_30s='Perte', perte='Perte',
                   fin_30s='Perte', exclusion_obtenue='Faute obtenue', penalty_obtenu='Faute obtenue', fin_periode='Autre')
        fins = X.get('fins_possession') or X['issues_possession']
        n = X['possessions'] or 1
        order = ['Tir', 'Perte', 'Faute obtenue', 'Autre']
        rows_ = []
        for g_ in order:
            items = [(k, v) for k, v in fins.most_common() if grp.get(k, 'Autre') == g_]
            if not items:
                continue
            tot = sum(v for _, v in items)
            rows_.append(f'<tr style="font-weight:600"><td>{g_}</td><td>{tot}</td><td>{100*tot/n:.0f} %</td>'
                         f'<td><div style="background:var(--grid);border-radius:3px"><div style="width:{100*tot/n:.0f}%;height:8px;border-radius:3px;background:var(--text2)"></div></div></td></tr>')
            rows_ += [f'<tr><td style="padding-left:18px">{lab.get(k, k)}</td><td>{v}</td><td>{100*v/n:.0f} %</td>'
                      f'<td><div style="width:{100*v/n:.0f}%;height:6px;border-radius:3px;background:var(--{X.get("_T", "A")})"></div></td></tr>' for k, v in items]
        gtot = {g_: sum(v for k, v in fins.items() if grp.get(k, 'Autre') == g_) for g_ in order}
        don = donut_svg([('Tir (dont but)', gtot['Tir'], f'var(--{X.get("_T", "A")})'), ('Perte', gtot['Perte'], 'var(--bad)'),
                         ('Faute obtenue', gtot['Faute obtenue'], '#f2a600'), ('Autre', gtot['Autre'], 'var(--line)')],
                        str(X['possessions']), 'possessions')
        return (don + '<table><thead><tr><th>Fin de possession</th><th>Nb</th><th>%</th><th style="width:35%"></th></tr></thead><tbody>'
                + ''.join(rows_) + '</tbody></table>')
    if S.get('types_codes') is not None and 'possession' not in coded:
        secs.append('<section id="possessions"><h2>Possessions et transitions</h2><p class="sub">Aucune ligne « possession » codée : '
                    'possessions, durées, transitions et contre-attaques sont non mesurées (pas zéro). Coder une ligne '
                    '« possession » par attaque pour les obtenir.</p></section>')
    else:
        secs.append('<section id="possessions"><h2>Possessions et transitions</h2><p class="sub">Une possession = une ligne « possession » codée ; durée = écart avec la possession suivante (écarts de plus de 40 s exclus de la moyenne : possession suivante probablement non codée).</p><div class="tiles">'
                + ''.join(f'<div class="tile"><div class="k">{E(X["nom"])} — possessions</div><div class="v">{X["possessions"]}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — durée moyenne</div><div class="v">{f1(X["duree_possession_moy"]," s")}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — tirs / possession</div><div class="v">{f1(X["tirs_par_possession"],"",2)}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — contre-attaques converties</div><div class="v">{X["transitions"]["contre_attaques_buts"]}/{X["transitions"]["contre_attaques"]}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — buts encaissés juste après une perte</div><div class="v">{X["transitions"]["buts_encaisses_apres_perte"]}/{X["transitions"]["possessions_adverses_apres_perte"]}</div></div>'
                          for X in (A, B)) + '</div><div class="grid2">'
                + ''.join(f'<div><h3>{E(X["nom"])}</h3>{poss_table(dict(X, _T=T_))}</div>' for T_, X in (('A', A), ('B', B))) + '</div>'
                + possession_timeline() + '</section>')

    import numpy as _np
    mean_pos = {}
    for (T_, n_), (g_, _k) in (player_heat or {}).items():
        yy_, xx_ = _np.indices(g_.shape)
        att_ = (attack or {}).get(T_)
        # position moyenne en attaque (moitié de bassin attaquée) : en défense et en transition tout se mélange
        m_ = (xx_ >= g_.shape[1] / 2) if att_ == 'droite' else (xx_ < g_.shape[1] / 2) if att_ == 'gauche' else _np.ones_like(g_, bool)
        gg_ = g_ * m_
        if gg_.sum():
            gg_ = gg_ / gg_.sum()
            mean_pos[(T_, n_)] = (float((gg_ * (xx_ + .5)).sum()), float((gg_ * (yy_ + .5)).sum()))

    def network_svg(pz, colour, w=300, T=None):
        import math
        links = pz['reseau'][:14]
        nodes = sorted({a for a, _ in [l[0] for l in links]} | {b for _, b in [l[0] for l in links]})
        if len(nodes) < 2:
            return ''
        mx = max(n for _, n in links)
        known = [n for n in nodes if T and (T, str(n)) in mean_pos]
        spread_ok = len(known) >= 2
        if spread_ok:      # R102 : toujours à l'échelle du bassin (25 × 20 m) ; positions trop proches écartées d'1,6 m
            w = 560
            sc = w / pool.length
            h = pool.width * sc
            P = {n: list(mean_pos[(T, str(n))]) for n in known}
            for _ in range(60):
                moved = False
                for i, a in enumerate(known):
                    for b in known[i + 1:]:
                        dx, dy = P[b][0] - P[a][0], P[b][1] - P[a][1]
                        d = math.hypot(dx, dy) or 0.01
                        if d < 1.6:
                            k = (1.6 - d) / 2 / d
                            P[a][0] -= dx * k; P[a][1] -= dy * k; P[b][0] += dx * k; P[b][1] += dy * k
                            moved = True
                if not moved:
                    break
            unk = [n for n in nodes if n not in P]
            for j, n in enumerate(unk):          # joueuses sans position suivie : rangées au bord, hors bassin utile
                P[n] = [pool.length / 2 + (j - (len(unk) - 1) / 2) * 1.8, 0.9]
            pos = {n: (min(max(P[n][0], .6), pool.length - .6) * sc, h - min(max(P[n][1], .6), pool.width - .6) * sc) for n in nodes}
            out = [f'<svg viewBox="0 0 {w} {h:.0f}" width="100%" style="max-width:{w}px"><rect width="{w}" height="{h:.0f}" fill="var(--water)" rx="4"/>'
                   + f'<rect x="0" y="{h/2-1.5*sc:.0f}" width="4" height="{3*sc:.0f}" fill="var(--text2)"/><rect x="{w-4}" y="{h/2-1.5*sc:.0f}" width="4" height="{3*sc:.0f}" fill="var(--text2)"/>'
                   + ''.join(f'<line x1="{x*sc:.1f}" x2="{x*sc:.1f}" y1="0" y2="{h:.0f}" stroke="{c_}" stroke-dasharray="4 3"/>'
                             for x, c_ in ((2, '#ec4647'), (5, '#f2a600'), (pool.length / 2, 'var(--text2)'), (pool.length - 5, '#f2a600'), (pool.length - 2, '#ec4647')))]
            for (a, b), n in links:
                (x1, y1), (x2, y2) = pos[a], pos[b]
                out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{colour}" stroke-width="{1 + 4 * n / mx:.1f}" opacity=".6"><title>#{E(a)} → #{E(b)} : {n} passe(s)</title></line>')
            for n_, (x, y) in pos.items():
                out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="11" fill="var(--surface)" stroke="{colour}" stroke-width="2"/><text x="{x:.0f}" y="{y+4:.0f}" text-anchor="middle" style="fill:var(--text);font-size:10px">{E(n_)}</text>')
            att = (attack or {}).get(T)
            if att:
                out.append(f'<text x="{w/2:.0f}" y="{h-6:.0f}" text-anchor="middle">attaque {"→" if att == "droite" else "←"}</text>')
            out.append('</svg>')
            return ''.join(out)
        R, c = w / 2 - 28, w / 2
        pos = {n: (c + R * math.cos(2 * math.pi * i / len(nodes) - math.pi / 2), c + R * math.sin(2 * math.pi * i / len(nodes) - math.pi / 2)) for i, n in enumerate(nodes)}
        out = [f'<svg viewBox="0 0 {w} {w}" width="100%" style="max-width:{w}px">']
        for (a, b), n in links:
            (x1, y1), (x2, y2) = pos[a], pos[b]
            out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{colour}" stroke-width="{1 + 4 * n / mx:.1f}" opacity=".55"><title>#{E(a)} → #{E(b)} : {n} passe(s)</title></line>')
        for n_, (x, y) in pos.items():
            out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="13" fill="var(--surface)" stroke="{colour}" stroke-width="2"/><text x="{x:.0f}" y="{y+4:.0f}" text-anchor="middle" style="fill:var(--text);font-size:11px">{E(n_)}</text>')
        out.append('</svg>')
        return ''.join(out)
    def pass_block(T, X):
        pz = X['passes']
        if not pz['passes']:
            return f'<div><h3>{E(X["nom"])}</h3><p class="sub">Aucune passe codée.</p></div>'
        top = ''.join(f'<tr><td>#{E(a)} → #{E(b)}</td><td>{n}</td></tr>' for (a, b), n in pz['reseau'][:8])
        return (f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])} — {pz["reussies"]}/{pz["passes"]} réussies ({p0(pz["pct"])})</h3>'
                f'{network_svg(pz, f"var(--{T})", T=T)}<p class="sub">Plaque tournante : #{E(pz["plaque_tournante"] or "?")} (passes données + reçues).</p>'
                f'<table><thead><tr><th>Liaison la plus utilisée</th><th>Passes</th></tr></thead><tbody>{top}</tbody></table></div>')
    secs.append('<section id="passes"><h2>Passes et réseau de jeu</h2><p class="sub">Épaisseur d\'un trait = nombre de passes réussies entre deux joueuses (numéros de bonnet) ; avec le suivi, chaque joueuse est placée à sa position moyenne en attaque. Bassin à l\'échelle (25 × 20 m, lignes 2 m / 5 m / milieu), but attaqué indiqué par la flèche. Une passe est ratée quand elle est interceptée ou suivie d\'une perte du ballon ; les passes perdues sans perte visible restent comptées réussies : le % est un maximum. Le % individuel n\'est donné qu\'à partir de 5 passes.</p>'
                '<div class="grid2">' + ''.join(pass_block(T, X) for T, X in (('A', A), ('B', B))) + '</div></section>')

    secs.append('<section id="defense"><h2>Défense et gardiennes</h2><table><thead><tr><th>Indicateur</th>'
                f'<th>{E(A["nom"])}</th><th>{E(B["nom"])}</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{l}</td><td>{a}</td><td>{b}</td></tr>' for l, a, b in _keep_rows(
                    ('Arrêts (tirs cadrés adverses)', nc(A['arrets'], 'tir'), nc(B['arrets'], 'tir')), ('% arrêts', p0(A['pct_arrets']), p0(B['pct_arrets'])),
                    ('Contres', nc(A['contres'], 'contre'), nc(B['contres'], 'contre')),
                    ('Interceptions', nc(A['interceptions'], 'interception'), nc(B['interceptions'], 'interception')),
                    ('Exclusions commises', nc(A['exclusions_commises'], 'exclusion'), nc(B['exclusions_commises'], 'exclusion')),
                    ('Penalties concédés', nc(A['penalties_concedes'], 'penalty_concede'), nc(B['penalties_concedes'], 'penalty_concede')),
                    ('Buts encaissés en infériorité', A['inf_buts_encaisses'], B['inf_buts_encaisses']),
                    ('Duels gagnés', f"{A['discipline']['duels_gagnes']}/{A['discipline']['duels']} ({p0(A['discipline']['pct_duels'])})",
                     f"{B['discipline']['duels_gagnes']}/{B['discipline']['duels']} ({p0(B['discipline']['pct_duels'])})"),
                    ('Actions défensives (interc. + contres + duels gagnés)', A['discipline']['actions_defensives'], B['discipline']['actions_defensives']),
                    ('Fautes ordinaires', nc(A['discipline']['fautes'], 'faute'), nc(B['discipline']['fautes'], 'faute')),
                    ('Relances de la gardienne réussies', f"{A['discipline']['relances_reussies']}/{A['discipline']['relances']} ({p0(A['discipline']['pct_relances'])})",
                     f"{B['discipline']['relances_reussies']}/{B['discipline']['relances']} ({p0(B['discipline']['pct_relances'])})"),
                    ('Buts encaissés en contre-attaque', A['transitions']['buts_encaisses_contre_attaque'], B['transitions']['buts_encaisses_contre_attaque'])))
                + '</tbody></table><p class="sub">« – » : type d\'action non codé dans ce match (non mesuré, pas zéro).'
                + (f' Non mesurés dans ce match : {E(", ".join(_keep_rows.hidden))}.' if getattr(_keep_rows, 'hidden', None) else '') + '</p>' + goalkeepers_table(S) + fouls_table(S, (meta or {}).get('video_link')) + '</section>')

    pl = sorted(S['joueuses'].items(), key=lambda kv: (kv[0][0], -kv[1].get('buts', 0)))
    noms_j = (meta or {}).get('noms_joueuses') or {}   # {'A': {'5': 'NOM Prénom'}} (feuille de match)
    def nv(value, *types):
        """None (cellule « – ») quand aucun de ces types n'est codé dans le match : non mesuré, pas zéro."""
        return value if S.get('types_codes') is None or set(types) & coded else None

    def cell(v, fmt=lambda v: f'{v:g}', cls=''):
        c_ = f' class="{cls}"' if cls else ''
        return f'<td data-v="{-999 if v is None else v}"{c_}>{"–" if v is None else ("" if v == 0 and cls == "z" else fmt(v))}</td>'
    # R107 : minutes reconnues = temps où le suivi vidéo reconnaît la joueuse par son numéro (pistes ≥ 10 s)
    reco = {}
    for v in (physics or {}).values():
        lab = str(v.get('label') or '')
        num = ''.join(ch for ch in lab if ch.isdigit())
        if num and '?' not in lab:
            reco[(v['team'], str(int(num)))] = reco.get((v['team'], str(int(num))), 0.0) + v['duree_s'] / 60
    pct_ = lambda v: f'{v:.0f} %'
    def bar(v, mx, T):
        if not v:
            return '<td data-v="0" class="z"></td>'
        return (f'<td data-v="{v}"><div class="mb"><i style="width:{100*v/mx:.0f}%;background:var(--{T})"></i><b>{v:g}</b></div></td>')
    mx_t = max([c.get('tirs', 0) for _, c in pl] + [1])
    mx_p = max([c.get('passes', 0) for _, c in pl] + [1])
    def _tnm(t):
        return bool((S.get('equipes', {}).get(t) or {}).get('tirs_non_mesures'))

    def prow(t, j, c):
        nm = noms_j.get(t, {}).get(str(j), '')
        rm = reco.get((t, str(j)))
        return (f'<tr><td class="pn"><span class="chip" style="background:var(--{t})"></span><b>#{E(j)}</b> {E(nm)}</td>'
                + cell(c.get('minutes'), lambda v: f'{v:.1f}') + cell(rm, lambda v: f'{v:.1f}')
                + f'<td data-v="{c.get("buts", 0)}" class="em">{c.get("buts", 0) or ""}</td>'
                + bar(c.get('tirs', 0), mx_t, t) + cell(c.get('cadres', 0), cls='z') + cell(c.get('non_cadres', 0), cls='z')
                + cell(c.get('tirs_contres', 0), cls='z')
                + cell(100 * c['buts'] / c['tirs'] if c.get('tirs', 0) >= 3 and not _tnm(t) else None, pct_)
                + cell(100 * c['cadres'] / c['tirs'] if c.get('tirs', 0) >= 3 and not _tnm(t) else None, pct_)
                + cell(c.get('passes_dec', 0), cls='z')
                + bar(nv(c.get('passes', 0), 'passe') or 0, mx_p, t) + cell(nv(c.get('passes_ratees', 0), 'passe'), cls='z')
                + cell(100 * c['passes_ok'] / c['passes'] if c.get('passes', 0) >= 5 else None, pct_)
                + cell(nv(c.get('perte', 0), 'perte', 'possession'), cls='z') + cell(nv(c.get('interception', 0), 'interception'), cls='z')
                + cell(nv(c.get('contre', 0), 'contre'), cls='z')
                + cell(nv(c.get('excl_provoquees', 0), 'exclusion', 'penalty_concede'), cls='z') + cell(nv(c.get('exclusion', 0), 'exclusion'), cls='z')
                + f'<td data-v="{c.get("fautes_perso", 0)}">{c.get("fautes_perso", 0) or ""}{" ⛔" if c.get("fautes_perso", 0) >= 3 else ""}</td>'
                + cell(c.get('plus_moins'), lambda v: f'{v:+d}') + '</tr>')

    def team_total(T):
        rows_ = [c for (t, _), c in pl if t == T]
        X = S['equipes'][T]
        att = lambda key: sum(c.get(key, 0) for c in rows_)
        return (f'<tr class="tot"><td>Attribuées à une joueuse / équipe</td><td></td><td></td><td>{att("buts")}/{X["buts"]}</td>'
                f'<td>{att("tirs")}/{X["tirs"]}</td><td>{att("cadres")}/{X["cadres"]}</td><td>{att("non_cadres")}/{X["issues"].get("hors_cadre", 0) + X["issues"].get("poteau", 0)}</td>'
                f'<td>{att("tirs_contres")}/{X["issues"].get("contre", 0)}</td><td></td><td></td><td></td>'
                f'<td>{att("passes")}/{X["passes"].get("passes", att("passes")) if isinstance(X.get("passes"), dict) else att("passes")}</td><td></td><td></td>'
                f'<td>{att("perte")}/{X["pertes"]}</td><td>{att("interception")}/{X["interceptions"]}</td><td>{att("contre")}/{X["contres"]}</td>'
                f'<td colspan="4"></td></tr>')
    head = ('<thead><tr class="grp"><th></th><th colspan="2">Temps</th><th colspan="8">Tir</th><th>Jeu</th><th colspan="3">Passes</th>'
            '<th colspan="3">Ballon</th><th colspan="3">Fautes</th><th></th></tr>'
            '<tr><th>Joueuse</th><th title="Temps de jeu (feuille / entrées-sorties codées)">Jouées</th>'
            '<th title="Temps où le suivi vidéo reconnaît la joueuse par son numéro">Reconnues</th><th>Buts</th><th>Tirs</th>'
            '<th title="But ou arrêt">Cadrés</th><th title="Hors cadre ou poteau">Non cadrés</th><th title="Tirs contrés par un bras adverse">Contrés</th>'
            '<th title="Buts / tirs (dès 3 tirs)">Réussite</th><th title="Tirs cadrés / tirs (dès 3 tirs)">Cadrage</th><th>Passes déc.</th>'
            '<th>Passes</th><th title="Interceptée ou suivie d\'une perte">Ratées</th><th title="Dès 5 passes ; un maximum">Réussies %</th>'
            '<th title="Ballon perdu quand elle le portait">Pertes</th><th title="Ballon récupéré">Récup.</th><th title="Tir adverse contré">Contres</th>'
            '<th>Excl. prov.</th><th>Excl. com.</th><th title="Exclusions + penalties concédés ; 3 = exclue pour le reste du match">F. perso</th><th>+/-</th></tr></thead>')
    tabs_ = ''
    for T in 'AB':
        rr = [(t, j, c) for (t, j), c in pl if t == T]
        if not rr:
            continue
        tabs_ += (f'<h3><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])}</h3>'
                  f'<div style="overflow-x:auto"><table class="sortable ptab">{head}<tbody>'
                  + ''.join(prow(t, j, c) for t, j, c in rr) + f'</tbody><tfoot>{team_total(T)}</tfoot></table></div>')
    note = '' if S.get('temps_de_jeu_disponible') else '<p class="sub">« Jouées » n\'est connu que pour les gardiennes (entrées / sorties codées).</p>'
    secs.append('<section id="joueuses"><h2>Statistiques individuelles</h2><p class="sub">Une case vide = 0 ; « – » = non mesuré. '
                'La dernière ligne de chaque tableau dit combien d\'actions de l\'équipe sont attribuées à une joueuse : le reste '
                'compte pour l\'équipe (numéro non reconnu au moment de l\'action). Cliquer un en-tête pour trier.</p>' + note + tabs_ + '</section>')

    if spatial:
        def sp(T):
            s = spatial.get(T)
            if not s:
                return '<p class="sub">Pas de positions suivies.</p>'
            return ('<table><tbody>' + ''.join(f'<tr><td>{l}</td><td>{v}</td></tr>' for l, v in (
                ('Largeur du bloc (moy. / p10-p90)', f"{s['largeur']['moy']:.1f} m ({s['largeur']['p10']:.1f}-{s['largeur']['p90']:.1f})"),
                ('Profondeur du bloc', f"{s['profondeur']['moy']:.1f} m ({s['profondeur']['p10']:.1f}-{s['profondeur']['p90']:.1f})"),
                ('Surface couverte', f"{s['surface']['moy']:.0f} m²"), ('Étirement (dist. moy. au centre)', f"{s['etirement']['moy']:.1f} m"),
                ('Joueuses dans les 6 m adverses (moy.)', f1(s['joueuses_6m_att'])),
                ('Surnombre dans les 6 m adverses', p0(100 * s['sup_num_6m']) if s['sup_num_6m'] is not None else '–'),
                ('Distance moy. à l\'adversaire la plus proche', f1(s['distance_adv_moy'], ' m')),
                ('Joueuses libres (> 2 m)', p0(100 * s['libres_2m']) if s['libres_2m'] is not None else '–'),
                ('Images analysées', s['images']))) + '</tbody></table>')
        phys = ''
        if physics:
            for T in 'AB':
                tr_ = [v for v in physics.values() if v['team'] == T and v['duree_s'] >= 10]
                if tr_:
                    dist = sum(v['distance_m'] for v in tr_); dur = sum(v['duree_s'] for v in tr_)
                    vp = max((v.get("vitesse_p95") or 0) for v in tr_ if v["duree_s"] >= 60) if any(v["duree_s"] >= 60 for v in tr_) else None
                    phys += (f'<div class="tile"><div class="k"><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])} · distance suivie</div><div class="v">{dist/1000:.1f} km</div></div>'
                             f'<div class="tile"><div class="k"><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])} · vitesse moyenne</div><div class="v">{dist/dur:.2f} m/s</div></div>'
                             f'<div class="tile"><div class="k"><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])} · vitesse de pointe</div><div class="v">{"–" if vp is None else f"{vp:.2f} m/s"}</div></div>')
        # R103 : distances par joueuse identifiée (numéro lu), triables ; estimation sur le temps de jeu = rythme suivi
        # × minutes jouées (feuille / entrées-sorties), affichée comme estimation
        agg_p = {}
        for v in (physics or {}).values():
            lab = str(v.get('label') or '')
            num = ''.join(ch for ch in lab if ch.isdigit())
            if not num or '?' in lab:
                continue
            a = agg_p.setdefault((v['team'], str(int(num)), lab.startswith('G')), dict(d=0.0, s=0.0, vm=0.0, sp=0))
            a['d'] += v['distance_m']; a['s'] += v['duree_s']; a['vm'] = max(a['vm'], v.get('vitesse_p95') or 0.0); a['sp'] += v['sprints']
        noms_p = (meta or {}).get('noms_joueuses') or {}
        dist_rows = []
        for (T, n, gk), a in sorted(agg_p.items(), key=lambda kv: (kv[0][0], -kv[1]['d'])):
            if a['s'] < 30:
                continue
            mins = (S['joueuses'].get((T, n)) or {}).get('minutes')
            rate = a['d'] / (a['s'] / 60)
            est = rate * mins if mins else None
            nm = noms_p.get(T, {}).get(n, '')
            dist_rows.append(f'<tr><td><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])} #{E(n)}{" (G)" if gk else ""} {E(nm)}</td>'
                             f'<td data-v="{a["s"]/60:.1f}">{a["s"]/60:.1f}</td><td data-v="{a["d"]:.0f}">{a["d"]:.0f}</td>'
                             f'<td data-v="{rate:.0f}">{rate:.0f}</td><td data-v="{est or -1:.0f}">{"–" if est is None else f"≈ {est:.0f}"}</td>'
                             f'<td data-v="{a["vm"]:.2f}">{a["vm"]:.2f}</td><td data-v="{a["sp"]}">{a["sp"]}</td></tr>')
        dist_tab = ('<h3>Distances par joueuse</h3><p class="sub">Temps et distance où la joueuse est suivie et reconnue par son numéro '
                    '(une partie du match seulement) ; « estimée » = rythme suivi × minutes jouées. Joueuses du 4e quart-temps non '
                    'comptées quand ses numéros sont peu fiables. Cliquer un en-tête pour trier.</p>'
                    '<div style="overflow-x:auto"><table class="sortable"><thead><tr><th>Joueuse</th><th>Min suivies</th><th>Distance suivie (m)</th>'
                    '<th>Rythme (m/min)</th><th>Distance estimée sur le temps de jeu (m)</th><th>Vitesse de pointe p95 (m/s)</th><th>Sprints ≥1 s</th></tr></thead><tbody>'
                    + ''.join(dist_rows) + '</tbody></table></div>') if dist_rows else ''
        hm = ''
        if heat:
            hm = '<div class="grid2">' + ''.join(f'<div><h3>Occupation — {E(S["noms"][T])}</h3>{heatmap_svg(heat[T], pool, f"var(--{T})", attack=(attack or {}).get(T))}</div>' for T in 'AB') + '</div>'
        secs.append('<section id="spatial"><h2>Occupation de l\'espace et activité physique</h2>'
                    '<p class="sub">Issu du suivi vidéo (positions converties en mètres). Tuiles : valeurs d\'équipe ; tableau : chaque joueuse reconnue par son numéro. « Distance suivie » = somme des pistes d\'au moins 10 s : sous-estime la distance réelle quand des joueuses sortent du champ ou sont masquées.</p>'
                    + (f'<div class="tiles">{phys}</div>' if phys else '') + dist_tab + hm
                    + '<div class="grid2">' + ''.join(f'<div><h3>{E(S["noms"][T])}</h3>{sp(T)}</div>' for T in 'AB') + '</div></section>')

    if player_heat and physics:
        # R85 : fiche de chaque joueuse identifiée par son numéro (suivi vidéo) : temps suivi, distance, rythme,
        # vitesse max, sprints et carte de présence (côtés échangés à la mi-temps : toujours en attaque vers la droite
        # pour l'équipe dont c'est le sens en 1re mi-temps).
        noms_j = (meta or {}).get('noms_joueuses') or {}
        agg = {}
        for v in physics.values():
            lab = str(v.get('label') or '')
            num = ''.join(ch for ch in lab if ch.isdigit())
            if not num or '?' in lab or lab.startswith('G'):
                continue
            a = agg.setdefault((v['team'], str(int(num))), dict(d=0.0, s=0.0, vm=0.0, sp=0))
            a['d'] += v['distance_m']; a['s'] += v['duree_s']; a['vm'] = max(a['vm'], v.get('vitesse_p95') or 0.0); a['sp'] += v['sprints']
        cards = {'A': [], 'B': []}
        for (T, n), a in sorted(agg.items(), key=lambda kv: -kv[1]['s']):
            if a['s'] < 60 or (T, n) not in player_heat:
                continue
            g, _npts = player_heat[(T, n)]
            nom = noms_j.get(T, {}).get(n, '')
            cards[T].append(f'<div class="tile"><div class="k"><b>#{E(n)}</b> {E(nom)}</div>'
                            f'<div style="font-size:12.5px;color:var(--text2)">suivie {a["s"]/60:.1f} min · {a["d"]:.0f} m · '
                            f'{a["d"]/(a["s"]/60):.0f} m/min · v. de pointe {a["vm"]:.1f} m/s · {a["sp"]} sprint(s)</div>'
                            f'{heatmap_svg(g, pool, f"var(--{T})", w=260, attack=(attack or {}).get(T))}</div>')
        if cards['A'] or cards['B']:
            ids_ = [i for i, _ in nav]
            nav.insert(ids_.index('spatial') + 1 if 'spatial' in ids_ else len(nav) - 1, ('fiches', 'Fiches joueuses'))
            secs.append('<section id="fiches"><h2>Fiches joueuses : déplacements et zones de jeu</h2>'
                        '<p class="sub">Joueuses reconnues par leur numéro dans le suivi vidéo (au moins 1 min suivie). « Suivie » = temps '
                        'pendant lequel la joueuse est identifiée, pas son temps de jeu. Carte : présence dans le bassin, chaque équipe '
                        'attaquant toujours le même but (côtés échangés à la mi-temps). Attention : la justesse des numéros affichés est mesurée dans « Couverture & justesse » ; seules les joueuses confirmées par une réponse sont fiables.</p>'
                        + ''.join(f'<details class="more"{" open" if T == "A" else ""}><summary><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])} — {len(cards[T])} fiche(s)</summary>'
                                  f'<div class="tiles" style="grid-template-columns:repeat(auto-fill,minmax(270px,1fr))">{"".join(cards[T])}</div></details>'
                                  for T in 'AB' if cards[T]) + '</section>')

    if snaps:
        from analytics.shot_context import iso_svg, summary
        sm = summary(snaps)
        cards, opts_html = '', ''
        noms_j3 = (meta or {}).get('noms_joueuses') or {}
        for k, sn in enumerate(snaps):
            e = sn['event']
            opts = '; '.join(f"partenaire à {o['distance_but']:.1f} m du but, libre de {o['espace']:.1f} m" for o in sn['options']) or 'aucune partenaire plus proche et libre'
            lab = dict(but='but', arret='arrêté', hors_cadre='hors cadre', contre='contré', poteau='poteau').get(e['issue'], e['issue'])
            who = f'#{e["joueur"]} {noms_j3.get(e["equipe"], {}).get(str(e["joueur"]), "")}'.strip() if e['joueur'] else '#?'
            ttl3 = f'{S["noms"][e["equipe"]]} {who} — {lab} · P{e["periode"]} {int(e["chrono"]//60)}:{int(e["chrono"]%60):02d}'
            opts_html += f'<option value="{k}">{E(ttl3)}</option>'
            cards += (f'<div class="s3d" data-k="{k}"{"" if k == 0 else " hidden"}><h3>{E(ttl3)}</h3>{iso_svg(sn, pool)}'
                      f'<p class="sub">Tir à {sn["distance_tir"]:.1f} m, tireuse libre de {sn["espace_tireuse"]:.1f} m. Options : {E(opts)}.</p></div>')
        # R88 : visionneuse — tous les tirs replacés dans le suivi, un à la fois (liste + précédent / suivant)
        viewer = ('<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0">'
                  '<button type="button" onclick="s3d(-1)">◀</button>'
                  f'<select id="s3dsel" onchange="s3d(0,+this.value)" style="max-width:100%">{opts_html}</select>'
                  '<button type="button" onclick="s3d(1)">▶</button></div>'
                  '<script>let S3K=0;function s3d(step,to){const c=[...document.querySelectorAll(".s3d")];'
                  'S3K=to!==undefined?to:(S3K+step+c.length)%c.length;c.forEach(d=>d.hidden=+d.dataset.k!==S3K);'
                  'document.getElementById("s3dsel").value=S3K}</script>')
        secs.append('<section id="tir3d"><h2>Cartographie 3D des tirs et alternatives</h2>'
                    f'<p class="sub">{sm["tirs_contextualises"]} tirs replacés dans le suivi vidéo ; {sm["tirs_avec_option"]} avec au moins une partenaire plus proche du but et libre (> 2 m), '
                    f'dont {sm["tirs_rates_avec_option"]} tirs non marqués. Trait plein : tir ; pointillés : passes possibles. Choisir un tir dans la liste. Pistes de relecture, pas un jugement automatique.</p>'
                    f'{viewer}<div style="max-width:640px">{cards}</div></section>')

    q = S['qualite']
    coh_items = S.get('coherence') or []
    coh = ('<h3 id="coherence">Contrôles de cohérence</h3>' + (
        '<ul class="warn">' + ''.join(f'<li>{E(m)}</li>' for m in coh_items) + '</ul>' if coh_items
        else '<p class="sub">Aucune incohérence détectée (3e faute personnelle, bonnets 1–14, buts doublés, possessions/tirs, tirs hors bassin).</p>'))
    tq = ''
    if tracking_quality:
        tq = ('<h3>Suivi vidéo</h3><table><tbody>' + ''.join(f'<tr><td>{E(str(k))}</td><td>{E(str(v))}</td></tr>' for k, v in tracking_quality.items()) + '</tbody></table>')
    if coverage:
        secs.append(cov_sec)
    secs.append('<section id="qualite"><h2>Qualité des données et méthode</h2><table><tbody>'
                f'<tr><td>Événements codés</td><td>{q["evenements"]}</td></tr><tr><td>Tirs localisés</td><td>{q["tirs_localises"]}/{q["tirs"]}</td></tr>'
                f'<tr><td>Tirs avec tireuse identifiée</td><td>{q["tirs_avec_tireuse"]}/{q["tirs"]}</td></tr><tr><td>Possessions codées</td><td>{q["possessions_codees"]}</td></tr>'
                '</tbody></table>' + tq + coh +
                '<h3>Définitions</h3><ul class="sub"><li>Réussite au tir = buts / tirs (penalties inclus).</li>'
                '<li>Supériorité % = buts marqués en 6c5 / occasions de supériorité (possessions « superiorite » codées, sinon exclusions adverses).</li>'
                '<li>% arrêts = arrêts / (arrêts + buts encaissés), tirs hors cadre et contrés exclus.</li>'
                '<li>Zones de tir mesurées depuis la ligne de but attaquée ; axe = ±3 m (0-5 m) ou ±4 m (5-8 m) autour du centre du but.</li>'
                '<li>Lignes : 2 m rouge, 5 m jaune, 6 m vert (règles World Aquatics). Périodes de 8 min.</li></ul></section>')

    banner_html = (f'<details><summary>Sources et fiabilité des données</summary><p style="margin:6px 0 0">{E(banner)}</p></details>') if banner else ''
    _tn = [S['equipes'][T]['nom'] for T in 'AB' if S['equipes'][T].get('tirs_non_mesures')]
    if _tn:      # R118
        banner_html = (f'<p class="sub" style="margin:8px 0 0">Tirs non marqués non vus par la vidéo ({E(" et ".join(_tn))}) : '
                       'les « tirs » comptés sont les buts ; réussite et cadrage non mesurés.</p>') + banner_html
    def _kpi(label, a, b, fmt=lambda v: f'{v:g}'):
        if a is None and b is None:
            return ''
        av, bv = a or 0, b or 0
        wa = 100 * av / (av + bv) if av + bv else 50
        return (f'<div class="kpi"><div class="k">{label}</div><div class="vv"><span>{"–" if a is None else fmt(a)}</span><span>{"–" if b is None else fmt(b)}</span></div>'
                f'<div class="sb"><i style="width:{wa:.0f}%;background:var(--A)"></i><i style="width:{100-wa:.0f}%;background:var(--B)"></i></div></div>')
    pc = lambda v: f'{v:.0f} %'
    hero_kpis = (_kpi('Tirs', A['tirs'], B['tirs']) + _kpi('Réussite au tir', A['pct_tir'], B['pct_tir'], pc)
                 + _kpi('Supériorité', A['sup_pct'], B['sup_pct'], pc) + _kpi('Arrêts gardienne', A['pct_arrets'], B['pct_arrets'], pc)
                 + _kpi('Contre-attaques', A['contre_attaques'], B['contre_attaques']) + _kpi('Pertes de balle', A['pertes'], B['pertes']))
    so = S.get('tirs_au_but')
    if so:
        win = so['vainqueur']
        verdict = f" — vainqueur : {E(S['noms'][win])}" if win else ' — séance non conclue dans le codage'
        banner_html = (f'<p class="sub" id="tirsAuBut" style="margin:8px 0 0">Tirs au but : {so["A"]["buts"]}/{so["A"]["tirs"]} – '
                       f'{so["B"]["buts"]}/{so["B"]["tirs"]}{verdict}. Non comptés dans le score ni dans les statistiques du match.</p>') + banner_html
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><style>{CSS}</style></head><body>
<header class="hero"><div class="meta" style="text-align:center">{E(title)} {E(meta.get('competition', ''))} {E(meta.get('date', ''))} {E(meta.get('lieu', ''))}</div>
<div class="board"><span class="tm"><span class="dot" style="background:var(--A)"></span>{E(A['nom'])}</span><span class="big">{A['buts']} – {B['buts']}</span>
<span class="tm b">{E(B['nom'])}<span class="dot" style="background:var(--B)"></span></span></div>
<div class="qs">{''.join(f'<span class="q">P{p} · {A["buts_periode"].get(p, 0)}–{B["buts_periode"].get(p, 0)}</span>' for p in S['periodes'])}</div>
<div class="kpis">{hero_kpis}</div>{banner_html}</header>
<nav>{''.join(f'<a href="#{i}"{" class=\"tech\"" if i in ("couverture", "qualite") else ""}>{l}</a>' for i, l in nav)}{(f'<a href="{E((meta or {})["reconstitution_3d"])}" style="font-weight:700">▶ Reconstitution 3D du match</a>') if (meta or {}).get('reconstitution_3d') else ''}{(f'<a href="{E((meta or {})["telecharger"])}" style="font-weight:700">⬇ Télécharger</a>') if (meta or {}).get('telecharger') else ''}{(f'<a href="#" onclick="fetch(\'{E((meta or {})["enregistrer"])}\',{{method:\'POST\'}}).then(r=>r.json()).then(j=>alert(\'Enregistré dans :\\n\'+j.fichiers.join(\'\\n\'))).catch(e=>alert(\'Échec : \'+e));return false;">Enregistrer dans Téléchargements</a>') if (meta or {}).get('enregistrer') else ''}<button class="modebtn" type="button" onclick="document.body.classList.toggle('coach');this.textContent=document.body.classList.contains('coach')?'Vue complète':'Vue présentation'">Vue présentation</button></nav><main>{''.join(secs)}</main>
<footer>AquaMetric · rapport généré le {date.today():%d/%m/%Y}</footer><script>{SORT_JS}</script></body></html>"""
