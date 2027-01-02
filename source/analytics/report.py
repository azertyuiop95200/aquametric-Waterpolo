"""Rapport HTML autonome (aucune dépendance externe, SVG inline, clair/sombre)."""
import math
import re
import html
from datetime import date

import numpy as np

from analytics.consistency import shootout_winner_acquired
from analytics.events import GOALS_ONLY_TEAM_MIN, SHOOTOUT, SITUATION_LABEL, SITUATIONS, other, period_label, shots_measured

# P3-14 : issues de tir en français dans les infobulles des cartes de tirs (avant : codes bruts « hors_cadre », « arret »).
SHOT_ISSUE_LABEL = {'but': 'but', 'arret': 'arrêt', 'hors_cadre': 'hors cadre', 'contre': 'contré', 'poteau': 'poteau'}
from analytics.pool import SHOT_ZONES, Pool
from analytics.rounding import fixed, half_up
from analytics.rules import exclusion_s, possession_s

E = html.escape


def _date_fr(value) -> str:
    """P3-1194 : date du match « 2026-11-14 » affichée « 14/11/2026 » dans l'en-tête (comme les autres pages) ; autre
    texte (date libre, « J3 ») gardé tel quel."""
    import re as _re
    text = str(value or "").strip()
    m = _re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else text


def _pname(S, team, cap):
    """P2-230 : nom de la joueuse lu dans les fichiers importés, à côté du bonnet (rien si seul le bonnet est connu)."""
    name = (S.get('noms_joueuses') or {}).get((team, cap))
    return f' <span class="player-name">{E(name)}</span>' if name else ''


def _hash(cap):
    """P3-379 : « # » devant un numéro de bonnet seulement. Un fichier qui ne donne que le NOM de la joueuse (« Dupont »)
    affichait « #Dupont », comme s'il s'agissait d'un numéro de bonnet."""
    text = str(cap if cap is not None else '').strip()
    return '#' if (text == '?' or re.fullmatch(r'\d{1,3}(?:[.,]\d+)?', text)) else ''


def _pname_text(S, team, cap):
    """P2-242 : même nom en texte brut (infobulle SVG <title>)."""
    name = (S.get('noms_joueuses') or {}).get((team, cap))
    return f' {name}' if name else ''


def de(name):
    """« de Granville » / « d'Aix » / « d'Équipe B » (P3, passage 146 : « Meilleure période de Équipe B »)."""
    text = str(name or '')
    return ("d'" if text[:1].lower() in 'aeiouyàâäéèêëîïôöùûüœ' else 'de ') + E(text)

def dec(v, nd=1):
    """Nombre décimal écrit à la française (P3-34) : « 6,3 », pas « 6.3 » (rapport entièrement en français)."""
    return fixed(v, nd).replace('.', ',')


def g(v):
    """Comme ``f'{v:g}'`` mais à la française (passage 188) : « 2,5 », pas « 2.5 »."""
    return f'{v:g}'.replace('.', ',')


def f1(v, unit='', nd=1):
    return '–' if v is None else f'{dec(v, nd)}{unit}'


def ratio_or_none(n, total):
    """P1-313 : couverture « n/total » ; « – (aucun tir codé) » quand le total est nul, jamais « 0/0 »."""
    return f'{n}/{total}' if total else '– (aucun tir codé)'


def nb(n, sing, plur=None):
    """« 1 but », « 3 buts », « 0 but » : nombre + mot accordé (P3-19 ; 0 et 1 au singulier en français)."""
    return f"{n} {sing if abs(n) < 2 else (plur or sing + 's')}"


def r0(v):
    """Arrondi à l'entier, moitié vers le haut (P2-192) : « 1/8 = 12,5 % » s'écrit 13 %, comme 3/8 = 37,5 % s'écrit
    38 %. Avant, le format Python (arrondi au pair) donnait 12 % mais 38 %, et 62 % pour 5/8 : incohérent sur les
    dénominateurs courants (8 exclusions, 16 tirs…) et différent des feuilles de stats habituelles."""
    return half_up(v)


def p0(v):
    return '–' if v is None else f'{r0(v)} %'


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
a{color:var(--accent)}nav a{color:var(--text2);text-decoration:none}nav a:hover{color:var(--accent)}
main{max-width:1180px;margin:0 auto;padding:20px 28px 60px}
section{background:var(--surface);border:1px solid var(--grid);border-radius:10px;padding:18px 22px;margin:18px 0;overflow-x:auto}
h2{font-size:18px;margin:0 0 4px}h3{font-size:15px;margin:16px 0 6px}.sub{color:var(--text2);font-size:13px;margin:0 0 12px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}.grid2>*{min-width:0;overflow-x:auto}@media(max-width:820px){.grid2{grid-template-columns:1fr}}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.tile{border:1px solid var(--grid);border-radius:8px;padding:10px 12px}.tile .k{font-size:12px;color:var(--text2)}.tile .v{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right}
th:first-child,td:first-child{text-align:left}td:not(:first-child){white-space:nowrap}th{color:var(--text2);font-weight:600;cursor:pointer;user-select:none}
table.kv td{text-align:left;white-space:normal}table.kv td:first-child{width:45%}
tr:hover td{background:color-mix(in srgb,var(--accent) 6%,transparent)}
.insights li{margin:6px 0}.warn{border-left:3px solid #d28e05;padding:8px 12px;background:color-mix(in srgb,#f2a600 10%,transparent);border-radius:4px;font-size:13.5px}
.cmp{display:grid;grid-template-columns:1fr 170px 1fr;align-items:center;gap:6px;font-size:13.5px;margin:3px 0}
.cmp .l{display:flex;justify-content:flex-end;align-items:center;gap:6px}.cmp .r{display:flex;align-items:center;gap:6px}
.cmp .lab{text-align:center;color:var(--text2)}.bar{height:12px;border-radius:0 4px 4px 0}.cmp .l .bar{border-radius:4px 0 0 4px}
svg text{fill:var(--text2);font-size:11px}.legend{font-size:12.5px;color:var(--text2);display:flex;gap:14px;flex-wrap:wrap;margin:6px 0}
footer{color:var(--text2);font-size:12px;text-align:center;padding:20px}
@media(max-width:820px){main{padding:14px 12px 48px}section{padding:14px 12px}header,nav{padding-left:14px;padding-right:14px}nav{flex-wrap:nowrap;overflow-x:auto;white-space:nowrap}
section table{display:block;max-width:100%;overflow-x:auto}.grid2>*,.tiles>*{min-width:0}.cmp{grid-template-columns:1fr 110px 1fr}#joueuses td:first-child,#joueuses th:first-child{min-width:8.5em;position:sticky;left:0;z-index:1;background:var(--surface)}}
@media print{:root{--bg:#fff;--surface:#fff;--text:#111;--text2:#444;--grid:#ccc;--line:#999;--A:#257de0;--B:#f47230;
--water:#e8f3f7;--good:#0a7d32;--bad:#c0392b;--accent:#0b5cad}
body{background:#fff;color:#111;font-size:12px}nav,.noprint{display:none!important}header{border:0;padding:0 0 8px}
main{max-width:none;padding:0}section{border:1px solid #ccc;padding:10px 12px;margin:10px 0}
section,.grid2>*{overflow:visible}section table{display:table;max-width:none;overflow:visible}div[style*="overflow"]{overflow:visible!important}
td:not(:first-child){white-space:normal}tr:hover td{background:none}
h2,h3{break-after:avoid}tr,.tile,.cmp,svg,.insights li,.warn{break-inside:avoid}
.bar,.chip,.warn,.tile,svg,svg *{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""

# P3-638 : en-têtes atteignables et activables au clavier (Tab puis Entrée / Espace), sens annoncé (aria-sort) ;
# valeurs non mesurées (« – », vide) toujours en fin de tableau, dans les deux sens (avant : comparées comme du texte
# aux nombres, ordre incohérent). P2-968 : la cellule « – » porte data-v="-999" : elle passait encore en tête du tri croissant ;
# colonne prise dans SON tableau (l'indice comptait les en-têtes de tous les tableaux triables) ; « #2 » avant « #10 ».
SORT_JS = """document.querySelectorAll('table.sortable th').forEach(th=>{const i=th.cellIndex;th.tabIndex=0;th.title=th.title||'Trier';
const sort=()=>{const tb=th.closest('table').tBodies[0];const rows=[...tb.rows];const dir=th.dataset.d=th.dataset.d==='1'?'-1':'1';
th.closest('tr').querySelectorAll('th').forEach(h=>h.removeAttribute('aria-sort'));th.setAttribute('aria-sort',dir==='1'?'ascending':'descending');
const val=r=>{const c=r.cells[i];const v=c?(c.dataset.v??c.innerText).trim():'';return v===''||v==='–'||v==='-'||v==='-999'?null:v};
rows.sort((a,b)=>{const x=val(a),y=val(b);if(x===null||y===null)return (x===null)-(y===null);const nx=parseFloat(x),ny=parseFloat(y);
return (isNaN(nx)||isNaN(ny)?x.localeCompare(y,'fr',{numeric:true}):nx-ny)*dir});rows.forEach(r=>tb.appendChild(r))};
th.onclick=sort;th.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();sort()}}});"""


def situation_text(S, code):
    """P2-474 : libellé de situation d'un tir / but pour les infobulles. Aucune situation de jeu codée dans le match
    (colonne absente ou vide, hors penalties) : « Jeu placé (6c6) » n'est que la valeur par défaut d'une cellule vide,
    jamais présentée comme saisie -> « situation non codée »."""
    if code in (None, '', 'jeu_place') and not S.get('situations_tirs_codees', True):
        return 'situation non codée'
    return SITUATION_LABEL.get(code, code or '')


def half_pool_svg(shots, pool, colour, w=360, S=None):
    """Demi-bassin vu du but attaqué (but en haut). x = distance au but, y = largeur."""
    depth = pool.length / 2
    s = w / pool.width
    h = depth * s + 30
    out = [f'<svg viewBox="0 0 {w} {h:.0f}" width="100%" role="img" aria-label="Carte des tirs">',
           f'<rect x="0" y="14" width="{w}" height="{depth*s:.0f}" fill="var(--water)" rx="4"/>']
    for d, col, lab in ((2, '#ec4647', '2 m'), (5, '#f2a600', '5 m'), (6, '#0aac23', '6 m')):
        yy = 14 + d * s
        out.append(f'<line x1="0" x2="{w}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{col}" stroke-width="1.5" stroke-dasharray="5 4"/>'
                   f'<text x="{w-4}" y="{yy-3:.1f}" text-anchor="end">{lab}</text>')
    gx0 = (pool.width / 2 - 1.5) * s
    out.append(f'<rect x="{gx0:.1f}" y="6" width="{3*s:.1f}" height="8" fill="none" stroke="var(--text)" stroke-width="2"/>')
    for e in shots:
        if e['x'] is None:
            continue
        cx, cy = e['y'] * s, 14 + min(e['x'], depth) * s
        tip = E(f"{_hash(e['joueur'] or '?')}{e['joueur'] or '?'} · {SHOT_ISSUE_LABEL.get(e['issue'], e['issue'])} · {situation_text(S or {}, e['situation'])} · {period_label(e['periode'])} {int(e['chrono']//60)}:{int(e['chrono']%60):02d}")
        if e['issue'] == 'but':
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{colour}" stroke="var(--surface)" stroke-width="2"><title>{tip}</title></circle>')
        elif e['issue'] == 'arret':
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="none" stroke="{colour}" stroke-width="2"><title>{tip}</title></circle>')
        else:
            out.append(f'<path d="M{cx-4:.1f},{cy-4:.1f}L{cx+4:.1f},{cy+4:.1f}M{cx+4:.1f},{cy-4:.1f}L{cx-4:.1f},{cy+4:.1f}" stroke="{colour}" stroke-width="2"><title>{tip}</title></path>')
    out.append('</svg>')
    return ''.join(out)


# P3-697 : qualité du suivi vidéo affichée avec des libellés français et des valeurs lisibles (avant : clés internes
# « images_perdues », « erreur_calibration_mesurable True », « separation_couleurs 42.363 », « tailles_clusters [479, 481] »).
TRACKING_QUALITY_LABELS = {
    'images': 'Images analysées', 'images_perdues': 'Images perdues (caméra non retrouvée)',
    'objets_fixes_retires': 'Objets fixes retirés (non-joueuses immobiles)',
    'erreur_calibration_m': 'Écart de calibration (m)',
    'erreur_calibration_mesurable': 'Écart mesuré sur des repères indépendants',
    'precision_calibration': 'Précision de la calibration',
    'separation_couleurs': "Séparation des couleurs d'équipe",
    'tailles_clusters': 'Têtes détectées par couleur de bonnet',
    'moy_joueuses_par_image': 'Joueuses suivies par image (moyenne)',
    'calibration_par_partie': 'Calibration par partie', 'correction_hauteur_tete': 'Correction de hauteur de tête',
    'parties_non_mesurees': 'Parties de la vidéo non mesurées', 'equipes_entre_parties': "Équipes d'une partie à l'autre",
    'changement_de_cote': 'Changement de côté', 'attribution_equipes': 'Attribution des équipes',
    'longueur_bassin': 'Longueur du bassin',
}


def _tq_label(key):
    k = str(key)
    return TRACKING_QUALITY_LABELS.get(k) or (k.replace('_', ' ')[:1].upper() + k.replace('_', ' ')[1:])


def _tq_value(key, v):
    if isinstance(v, bool):
        return 'oui' if v else 'non'
    if v is None:
        return 'non mesuré'
    if isinstance(v, float):
        return dec(v, 2 if str(key) == 'erreur_calibration_m' else 1)
    if isinstance(v, (list, tuple)):
        return ' / '.join(_tq_value(key, x) for x in v)
    return str(v)


def heatmap_svg(grid, pool, colour, w=520):
    ny, nx = grid.shape
    s = w / pool.length
    h = pool.width * s
    m = grid.max() or 1
    cells = []
    for j in range(ny):
        for i in range(nx):
            if grid[j, i] > 0:
                op = 0.08 + 0.85 * grid[j, i] / m
                cells.append(f'<rect x="{i*s:.1f}" y="{h-(j+1)*s:.1f}" width="{s:.1f}" height="{s:.1f}" fill="{colour}" opacity="{op:.2f}"><title>{dec(grid[j,i]*100)} % du temps</title></rect>')
    lines = ''.join(f'<line x1="{x*s:.1f}" x2="{x*s:.1f}" y1="0" y2="{h:.1f}" stroke="{c}" stroke-dasharray="4 3"/>'
                    for x, c in ((2, '#ec4647'), (5, '#f2a600'), (6, '#0aac23'), (pool.length / 2, 'var(--text2)'),
                                 (pool.length - 6, '#0aac23'), (pool.length - 5, '#f2a600'), (pool.length - 2, '#ec4647')))
    return (f'<svg viewBox="0 0 {w} {h:.0f}" width="100%" role="img" aria-label="Carte d\'occupation du bassin (part du temps passé par zone)"><rect width="{w}" height="{h:.0f}" fill="var(--water)" rx="4"/>'
            f'{"".join(cells)}{lines}</svg>')


def score_timeline_svg(S, w=720, h=180):
    tl = S['timeline']
    bornes = S.get('bornes_periodes') or {p: ((p - 1) * 480, p * 480) for p in S['periodes']}
    T = max(max(b[1] for b in bornes.values()), 1)
    mx = max([1] + [max(g['A'], g['B']) for g in tl])
    px = lambda t: 34 + (w - 44) * t / T
    py = lambda v: h - 22 - (h - 40) * v / mx
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Évolution du score au fil du match">']
    for p in S['periodes']:
        x = px(bornes[p][0])
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="10" y2="{h-22}" stroke="var(--grid)"/><text x="{x+4:.1f}" y="{h-6}">{period_label(p)}</text>')
    # P1-133 : période non codée entre deux périodes codées = zone hachurée « non codée » (score inconnu), au lieu d'une
    # courbe continue qui laissait croire à une période sans but.
    for p in ((S.get('deroule_score') or {}).get('periodes_manquantes') or []):
        lo = max([b[1] for q, b in bornes.items() if q < p] or [0])
        hi = min([b[0] for q, b in bornes.items() if q > p] or [lo])
        if hi > lo:
            out.append(f'<rect class="nonCodee" x="{px(lo):.1f}" y="10" width="{px(hi) - px(lo):.1f}" height="{h - 32}" '
                       f'fill="var(--grid)" opacity=".5"><title>{period_label(p)} non codée : score inconnu</title></rect>'
                       f'<text x="{(px(lo) + px(hi)) / 2:.1f}" y="{h / 2:.1f}" text-anchor="middle">{period_label(p)} non codée</text>')
    for v in range(0, mx + 1, max(1, mx // 4)):
        out.append(f'<text x="26" y="{py(v)+4:.1f}" text-anchor="end">{v}</text><line x1="32" x2="{w-10}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="var(--grid)" stroke-width=".6"/>')
    for team, col in (('A', 'var(--A)'), ('B', 'var(--B)')):
        d, cur = f'M{px(0):.1f},{py(0):.1f}', 0
        for g in tl:
            d += f'H{px(g["t"]):.1f}V{py(g[team]):.1f}'
        d += f'H{px(T):.1f}'
        out.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="2"/>')
        for g in tl:
            if g['equipe'] == team:
                out.append(f'<circle cx="{px(g["t"]):.1f}" cy="{py(g[team]):.1f}" r="4" fill="{col}" stroke="var(--surface)" stroke-width="2">'
                           f'<title>{E(S["noms"][team])} {_hash(g["joueur"] or "?")}{E(g["joueur"] or "?")}{E(_pname_text(S, team, g["joueur"]))} → {g["A"]}-{g["B"]} ({E(situation_text(S, g["situation"]))})</title></circle>')
    out.append('</svg>')
    return ''.join(out)


def _mmss(sec):
    sec = max(0, int(round(sec)))
    return f'{sec // 60}:{sec % 60:02d}'


def _gap_from(g):
    """Début d'un morceau non filmé (P2-1474 / P2-1475) : « P2 5:00 » ou, au bord d'une période, « début de P3 »."""
    if g.get('chrono_avant') is None:
        hyp = (f" (si les périodes durent {_mmss(g['duree_supposee'])})"  # P2-1522 ; P3-2032 : début sûr, pas d'hypothèse
               if g.get('duree_supposee') and g.get('debut_sur_min') is None else '')
        return f"début de {period_label(g.get('periode_apres') or g['periode'] + 1)}{hyp}"
    q = g.get('periode_apres')
    if q and q != g['periode'] and g['chrono_avant'] <= 1:
        # P2-1530 : dernière lecture à la fin de la période (« P1 0:00 ») : le morceau manquant commence au début de la suivante
        return f"début de {period_label(q)}"
    return f"{period_label(g['periode'])} {_mmss(g['chrono_avant'])}"


_UNTIL, _FROM = "jusqu'à", "à partir de"


def _gap_at(prep, g):
    """P2-1532 : « jusqu'à P2 5:00 » / « jusqu'au début de P2 », « à partir de P2 5:00 » / « à partir du début de P2 »."""
    where = _gap_from(g)
    if where.startswith('début de '):
        return {"jusqu'à": "jusqu'au", 'à partir de': 'à partir du'}[prep] + ' ' + where
    return f"{prep} {where}"


def _switch_tail(sw):
    """« , au passage du fichier 1 au fichier 2 « Q2.mp4 » » (P2-2550) ; P2-2584 : match YouTube en plusieurs liens :
    « , au passage de la vidéo 1 à la vidéo 2 (lien suivant du match) » ; '' sinon."""
    if not (isinstance(sw, dict) and sw.get('from') and sw.get('to')):
        return ''
    if sw.get('link'):
        return f", au passage de la vidéo {sw['from']} à la vidéo {sw['to']} (lien suivant du match)"
    name = f" « {sw['name']} »" if sw.get('name') else ''
    return f", au passage du fichier {sw['from']} au fichier {sw['to']}{name}"


def _gap_span(g):
    """Morceau non filmé : « P2 5:00 → 3:20 », « P1 3:00 → fin de P1 », « début de P2 → P2 6:30 », « P1 3:00 → P2 6:30 »."""
    p, q = g['periode'], g.get('periode_apres') or g['periode']
    # P2-2091 : passage d'une partie du lien YouTube que la dernière capture n'a pas atteint (il est dans le lien)
    tail = f" (fin de la partie {g['non_capture']} du lien, pas encore capturée)" if g.get('non_capture') else ''
    if not tail and g.get('non_capture_fin'):  # P3-2160 : morceau dont seule une partie est dans le lien (pas capturée)
        tail = f" (dont la fin de la partie {g['non_capture_fin']} du lien, pas encore capturée)"
    if not tail:
        # P2-2550 : morceau au passage d'un fichier vidéo importé au suivant (vidéo assemblée : fichiers qui ne se suivent pas)
        tail = _switch_tail(g.get('passage_fichiers'))
    if p == q:
        return f"{period_label(p)} {_mmss(g['chrono_avant'])} → {_mmss(g['chrono_apres'])}{tail}"
    end = f"fin de {period_label(p)}" if g.get('chrono_apres') is None else f"{period_label(q)} {_mmss(g['chrono_apres'])}"
    if g.get('chrono_apres') is None and g.get('debut_suivant_si') is not None:
        # P2-2561 : le début de la période suivante manque peut-être aussi (comme le candidat de la page résultat)
        from analytics.cli import SHORTEST_PERIOD_S
        end += (f" (et début de {period_label(q)} : une période dure au moins {_mmss(SHORTEST_PERIOD_S)})"
                if g.get('debut_suivant_sur') else
                f" (et début de {period_label(q)} si les périodes durent plus de {_mmss(g['debut_suivant_si'])})")
    return f"{_gap_from(g)} → {end}{tail}"


def _gap_state_txt(g, what):
    """« P2 5:00 → 3:20 non filmé (1:40 de jeu, non codé) » ; P2-2560 : morceau au passage d'un fichier importé au suivant :
    « début de P2 → P2 5:56 non filmé, au passage du fichier 1 au fichier 2 « Q2.mp4 » (2:04 de jeu, …) » (le passage
    suit « non filmé », jamais « « Q2.mp4 » non filmé », qui se lirait comme le fichier non filmé)."""
    state = 'non vu' if g.get('non_capture') or g.get('non_capture_fin') else 'non filmé'
    span = _gap_span(g)
    tail = _switch_tail(g.get('passage_fichiers'))
    if tail:
        if span.endswith(tail):
            return f"{span[:-len(tail)]} {state}{tail} ({_gap_len(g)}, {what})"
    return f"{span} {state} ({_gap_len(g)}, {what})"


def _secs_txt(x):
    """« 27 s » sous la minute, « 1:05 » au-delà."""
    x = int(round(float(x)))
    return f"{x} s" if x < 60 else _mmss(x)


def _start_missing_txt(dv: dict) -> str:
    """P3-1991 : quantité du début de période non filmé (borne basse ``missing_play_s`` du diagnostic, comme la page
    résultat « au moins 330 s de jeu ») : « (au moins 5:30 de jeu) » ; absente ou illisible : rien."""
    try:
        low = float(dv.get("missing_play_s"))
    except (TypeError, ValueError):
        return ""
    if low < 1:
        return ""
    try:  # P3-2192 : début borné par un chrono lu plus loin, durée non réglée / 8:00 non confirmée : quantité supposée
        hyp = float(dv.get("missing_if_default_s"))
    except (TypeError, ValueError):
        hyp = None
    if hyp is not None and hyp - low >= 1:
        return (f" (au moins {_mmss(int(round(low)))} de jeu, {_mmss(int(round(hyp)))} si les périodes durent 8:00 : "
                f"{_unset_length_short(dv)})")
    return f" (au moins {_mmss(int(round(low)))} de jeu)"


def _link_where(v: dict) -> str:
    return f"de la partie {v['part']} du lien" if v.get('part') else "du lien"


def _link_start_txt(dv: dict) -> str:
    """Lacune 650 (2) : lien YouTube capturé depuis un curseur court, durée de période connue : début de la période
    sûrement hors du lien (``analysis_diagnostics.capture_start_outside_link``) ; le temps est mesuré à partir du chrono
    le plus haut que le début du lien peut montrer (``clock``)."""
    p = period_label(dv['period'])
    return (f"début de {p} hors {_link_where(dv)} jusqu'à {p} {_mmss(dv['clock'])} au plus tôt (première lecture du "
            f"tableau à {p} {_mmss(dv['first_clock'])}, {_mmss(dv['origin'])} de vidéo avant le curseur : au moins "
            f"{_mmss(dv['missing_play_s'])} de jeu non filmées)")


def _link_start_assumed_txt(sv: dict) -> str:
    """Lacune 650 (2) : même cas, durée de période non réglée : quantité sous l'hypothèse, borne sûre si elle existe ;
    rien n'est borné (comme P2-1880)."""
    p, L = period_label(sv['period']), _mmss(sv['period_length_s'])
    amount = (f"au moins {_mmss(sv['sure_missing_s'])} de jeu non filmées, {_mmss(sv['missing_play_s'])} si les périodes "
              f"durent {L}" if sv.get('sure') else
              f"{_mmss(sv['missing_play_s'])} de jeu non filmées si les périodes durent {L}")
    return (f"début de {p} {'' if sv.get('sure') else 'peut-être '}hors {_link_where(sv)} (première lecture du "
            f"tableau à {p} {_mmss(sv['first_clock'])}, {_mmss(sv['origin'])} de vidéo avant le curseur, "
            f"{_unset_length_short(sv)} : {amount})")


def _unset_length_short(sv: dict) -> str:
    """P2-2180 : « durée de période non réglée », ou, réglage 8:00 par défaut enregistré mais qu'aucun chrono lu au-delà
    de 7:00 ne confirme (``defaut_non_confirme``), « durée de période de 8:00 non confirmée »."""
    return "durée de période de 8:00 non confirmée" if sv.get('defaut_non_confirme') else "durée de période non réglée"


def _gap_len(g):
    """P3-1980 : durée d'un morceau non filmé : « 0:30 de jeu » ; si la vidéo a avancé entre les deux lectures du tableau
    (fin de période coupée quelques secondes après la dernière lecture), le jeu au chrono n'est pas entièrement non filmé :
    « 0:30 de jeu au chrono, dont au moins 27 s non filmées » (même borne que la page résultat)."""
    span = g['fin'] - g['debut']
    if g.get('debut_sur_min') is not None and g.get('duree_supposee'):
        # P3-2032 : début de période sûrement absent, durée supposée : borne sûre, puis quantité sous l'hypothèse.
        return (f"au moins {_mmss(g['debut_sur_min'])} de jeu, {_mmss(span)} si les périodes durent "
                f"{_mmss(g['duree_supposee'])}")
    low = g.get('non_filme_min')
    if low is not None and span - float(low) >= 1:
        return f"{_mmss(span)} de jeu au chrono, dont au moins {_secs_txt(low)} non filmées"
    return f"{_mmss(span)} de jeu"



def _span_unit(S):
    """P2-2540 : « s de vidéo » ; match YouTube capturé lien par lien : « s de la chronologie du match » (pas une vidéo)."""
    return "s de la chronologie du match" if S.get('chronologie_liens') else "s de vidéo"


def _link_switch_txt(win):
    """P2-2540 : « , au passage de la vidéo 1 à la vidéo 2 » quand la fenêtre va d'un lien du match au suivant."""
    sw = (win or {}).get('passage_liens')
    return f", au passage de la vidéo {sw[0]} à la vidéo {sw[1]} (lien suivant du match)" if sw else ''

def _duplicate_goal_groups(S):
    """P3-2170 : buts codés de la même équipe à la même période et au même chrono (doublon probable, contrôle de
    cohérence 4 de ``consistency``) : [(équipe, période, chrono, nombre)], dans l'ordre de la liste des buts."""
    from collections import Counter
    tl = [g for g in S.get('timeline') or [] if g.get('equipe') in ('A', 'B')]
    seen = Counter((g['equipe'], g.get('periode'), int(g.get('chrono') or 0)) for g in tl)
    out = []
    for g in tl:
        k = (g['equipe'], g.get('periode'), int(g.get('chrono') or 0))
        if seen.get(k, 0) > 1 and k not in [o[:3] for o in out]:
            out.append(k + (seen[k],))
    return out


def _other_team_piece_txt(S, cut):
    """P3-2172 : morceau absent de la vidéo où le tableau montre un but d'une équipe, alors que le but codé dans ce morceau
    est de l'autre équipe."""
    n = S['noms']
    lack = [T for T in cut.get('autre_equipe') or [] if T in n]
    who = ' et '.join(E(n[T]) for T in lack)
    coded = nb(cut.get('codes_autre') or cut.get('codes') or 0, 'but codé', 'buts codés')
    return (f"{nb(cut['buts'], 'but')} marqué{'s' if cut['buts'] > 1 else ''} pendant un morceau absent de la vidéo "
            f"({_gap_span(cut)}), d'après le tableau, par {who} ; {coded} dans ce morceau pour l'autre équipe "
            f"(équipe du but codé à vérifier)")


def _unread_alt(sv):
    """P3-2662 : fichier(s) sans lecture du tableau avant la première lecture (P1-2312) : le déroulé disait « 0:30 de jeu si
    les périodes durent 8:00 » (compté depuis le début de la vidéo) ; l'en-tête, « au moins 0:30 …, 2:00 si ce fichier
    montre une période d'avant ». Même alternative ici ('' sans fichier non lu, ou début sûrement absent)."""
    uf = (sv or {}).get('unread_files') or {}
    if not uf.get('files') or not uf.get('missing_if_earlier_s') or sv.get('sure'):
        return ''
    files = ', '.join(str(i) for i in uf['files'])
    many = len(uf['files']) > 1
    if uf.get('q1'):
        return (f"{_mmss(uf['missing_if_earlier_s'])} si {'les fichiers' if many else 'le fichier'} {files} "
                f"{'ne montrent' if many else 'ne montre'} pas de jeu de {period_label(sv['period'])}")
    return (f"{_mmss(uf['missing_if_earlier_s'])} si {'les fichiers' if many else 'le fichier'} {files} "
            f"{'montrent' if many else 'montre'} une période d'avant")


def score_flow_html(S):
    """Déroulé du score (P2-33) : en tête, égalisations, plus grand écart, temps passé en tête (buts codés)."""
    d = S.get('deroule_score')
    if not d:
        return ''
    n = S['noms']
    parts = [f"{nb(d['changements_en_tete'], 'changement')} d'équipe en tête", nb(d['egalisations'], 'égalisation'),
             "plus grand écart : " + ', '.join(f"+{d['ecart_max'][T]} pour {E(n[T])}" if d['ecart_max'][T]
                                               else f"{E(n[T])} jamais en tête" for T in 'AB')]
    t = d.get('temps')
    if t:
        fv = S.get('fin_video') if d.get('fin_filmee') is not None else None
        dv = S.get('debut_video') if d.get('debut_filme') is not None else None
        sv = None if dv else S.get('debut_video_suppose')  # P2-1880
        bounds = ([_link_start_txt(dv) if dv.get('hors_lien') else
                   f"vidéo commencée à {period_label(dv['period'])} {_mmss(dv['clock'])}"] if dv else []) + (
            [_link_start_assumed_txt(sv)] if sv and sv.get('hors_lien') else
            [f"début de {period_label(sv['period'])} {'' if sv.get('sure') else 'peut-être '}non filmé (première "
             f"lecture du tableau à {period_label(sv['period'])} {_mmss(sv['clock'])}, {_unset_length_short(sv)}"
             + (f" : {_mmss(sv['missing_play_s'])} de jeu si les périodes durent {_mmss(sv['period_length_s'])}"  # P3-1970
                if sv.get('missing_play_s') and sv.get('period_length_s') and not _unread_alt(sv) else
                f" : au moins {_mmss(sv['missing_play_s'])} de jeu si les périodes durent {_mmss(sv['period_length_s'])}, "
                f"{_unread_alt(sv)}" if sv.get('missing_play_s') and sv.get('period_length_s') else '') + ")"]
            if sv else []) + (  # P3-1960 : « sure » : chrono lu à l'ouverture plus court que toute période
            [f"vidéo arrêtée à {period_label(fv['period'])} {_mmss(fv['clock'])}, suite non filmée"] if fv else [])
        ov = S.get('codage_apres_video')
        if ov and (d.get('coupure_non_filmee') or {}).get('debut', ov['fin'] + 1) <= ov['fin']:
            ov = None  # P2-1537 : déroulé mesuré jusqu'à une coupure AVANT l'arrêt de la vidéo : ce temps n'est pas compté
        if ov:  # P2-1536 : codage poursuivi après l'arrêt de la vidéo : ce temps compté n'est pas filmé
            bounds.append(f"vidéo arrêtée à {period_label(ov['period'])} {_mmss(ov['clock'])} : "
                          f"{_mmss(ov.get('non_filme') or 0)} de jeu comptées ensuite jusqu'à la fin de "
                          f"{period_label(ov.get('last_period') or ov['period'])}, non filmées")  # P3-2061
        cut = d.get('coupure_non_filmee')
        if cut and cut.get('tableau'):  # P2-1509 : but lu au tableau (filmé), absent du codage à ce moment
            from analytics.scoreboard_clock import _fr as _sc_fr
            b = cut['tableau']
            who = f" de {E(n[b['equipe']])}" if b.get('equipe') in n else ''
            how = ("codé pour l'autre équipe (ou absent du codage)" if b.get('autre_equipe')
                   else "absent du codage à ce moment")
            bounds.append(f"mesuré {_gap_at(_UNTIL, cut)} : but{who} lu au tableau ({b['avant'][0]}–{b['avant'][1]} → "
                          f"{b['apres'][0]}–{b['apres'][1]}, entre {_sc_fr(round(b['debut_s'], 1))} s et {_sc_fr(round(b['fin_s'], 1))} "
                          f"{_span_unit(S)}{_link_switch_txt(b)}) {how}, score codé faux ensuite")
        elif cut and cut.get('code_plus_tard'):  # P2-2040 : but du morceau codé seulement après lui
            bounds.append(f"mesuré {_gap_at(_UNTIL, cut)} : "
                          f"{nb(cut['buts'], 'but')} marqué{'s' if cut['buts'] > 1 else ''} pendant un morceau absent de la vidéo "
                          f"({_gap_span(cut)}), d'après le tableau, "
                          + (f"{nb(cut['codes'], 'codé')} dedans et {nb(len(cut['code_plus_tard']), 'codé')} seulement après "
                             if cut.get('codes') else f"et codé{'s' if cut['buts'] > 1 else ''} seulement après ")
                          + f"({_late_goals_txt(S, cut)} : chrono codé à vérifier), score codé faux de ce morceau à ce but")
        elif cut and cut.get('autre_equipe'):  # P3-2172 : but du morceau codé dedans pour l'autre équipe
            bounds.append(f"mesuré {_gap_at(_UNTIL, cut)} : {_other_team_piece_txt(S, cut)}, score codé faux ensuite")
        elif cut:  # P2-1474 : but marqué pendant un morceau non filmé, absent du codage : score codé faux ensuite
            bounds.append(f"mesuré {_gap_at(_UNTIL, cut)} : "
                          f"{nb(cut['buts'], 'but')} marqué{'s' if cut['buts'] > 1 else ''} pendant un morceau absent de la vidéo "
                          f"({_gap_span(cut)}) "
                          f"et absent{'s' if cut['buts'] > 1 else ''} du codage, score codé faux ensuite")
        holes = d.get('trous_non_filmes') or []
        if holes:  # P2-1474 : but codé pendant un morceau non filmé : instant exact non vu, équipe en tête inconnue
            # P3-2032 : début de période sûrement absent mais durée supposée : la quantité reste sous l'hypothèse
            hyp = next((f" si les périodes durent {_mmss(h['duree_supposee'])}" for h in holes
                        if h.get('debut_sur_min') is not None and h.get('duree_supposee')), '')
            seen = 'non vues' if all(h.get('non_capture') for h in holes) else 'non filmées'  # P2-2091
            total = float(t.get('non_filme') or 0)
            # P3-2133 (sonde 653 : 2ᵉ fichier commencé à P2 5:00, première lecture P2 4:56 à 3,2 s) : « hors 2:04 non
            # filmées » alors que la vidéo a avancé entre les deux lectures (les points clés : « dont au moins 2:01 non
            # filmées ») : même borne qu'un morceau où le score n'a pas changé (P3-1980).
            low = sum(float(h['non_filme_min']) if h.get('non_filme_min') is not None else h['fin'] - h['debut']
                      for h in holes)
            amount = (f"{_mmss(total)} de jeu au chrono, dont au moins {_secs_txt(low)} {seen},"
                      if not hyp and seen == 'non filmées' and total - low >= 1 else f"{_mmss(total)} {seen}{hyp}")
            bounds.append(f"hors {amount} où le score a changé ("
                          + ', '.join(_gap_span(h) for h in holes) + ")")
        quiet = d.get('trous_score_inchange') or []
        if quiet:  # P2-1498 : temps mesuré qui inclut des morceaux non filmés (score inchangé au tableau)
            q = sum(g['fin'] - g['debut'] for g in quiet)
            lows = [float(g['non_filme_min']) if g.get('non_filme_min') is not None else g['fin'] - g['debut'] for g in quiet]
            # P3-1980 : vidéo écoulée entre les deux lectures : une partie de ce temps au chrono a pu être filmée
            lo = (f", au moins {_secs_txt(sum(lows))} non filmées," if q - sum(lows) >= 1 else '')
            # P3-2082 (sonde 648) : début de période sûrement absent, durée supposée (P3-2032 : son libellé ne porte plus
            # l'hypothèse) : la quantité reste sous l'hypothèse, avec la borne sûre (« 6:30 … si les périodes durent 8:00,
            # au moins 1:30 »), comme le bandeau du morceau absent.
            qhyp = next((f" si les périodes durent {_mmss(g['duree_supposee'])}" for g in quiet
                         if g.get('debut_sur_min') is not None and g.get('duree_supposee')), '')
            if qhyp and not lo:
                sure = sum(float(g['debut_sur_min']) if g.get('debut_sur_min') is not None and g.get('duree_supposee')
                           else g['fin'] - g['debut'] for g in quiet)
                qhyp += f" (au moins {_mmss(int(round(sure)))})"
            else:
                qhyp = ''
            known = (f", dont {_mmss(q)} {'au chrono non vues' if lo else 'non vues' if all(g.get('non_capture') for g in quiet) else 'non filmées'}{qhyp}{lo} où le score lu au tableau n'a pas changé ("
                     + ', '.join(_gap_span(g) for g in quiet) + ")")
            scope = (f"sur {_mmss(t['total'])} de jeu{known} : {', '.join(bounds)}" if bounds
                     else f"sur {_mmss(t['total'])} de périodes codées{known}")
        else:
            # P2-1509 : seule borne = but lu au tableau absent du codage : rien ne dit que tout ce temps est filmé
            only_board = (bool(cut and cut.get('tableau')) and not (fv or dv or holes)) or bool(ov)
            word = 'périodes codées' if only_board else 'jeu' if sv else 'jeu filmé'  # P2-1880 : début peut-être non filmé
            scope = (f"sur {_mmss(t['total'])} de {word} : {', '.join(bounds)}"
                     if bounds else f"sur {_mmss(t['total'])} de périodes codées")
        parts.append(f"temps de jeu en tête : {E(n['A'])} {_mmss(t['A'])}, {E(n['B'])} {_mmss(t['B'])}, "
                     f"égalité {_mmss(t['egalite'])} ({scope})")
    elif d.get('duree_contredite'):  # P1-2590 : durée réglée contredite par le tableau lu : temps écoulés faux
        c = d['duree_contredite']
        parts.append(f"temps passé en tête et plus longue période sans marquer non mesurés (le tableau lu par la vidéo "
                     f"affiche {period_label(c['period'])} {_mmss(c['clock'])}, plus que les périodes de "
                     f"{_mmss(c['length'])} réglées : temps de jeu calculés sur une durée sans doute fausse — vérifier la "
                     "durée dans « Coder le match »)")
    elif d.get('periodes_manquantes'):
        gaps = ', '.join(f'{period_label(p)}' for p in d['periodes_manquantes'])
        parts.append(f'temps passé en tête et plus longue période sans marquer non mesurés ({gaps} {"non codée" if len(d['periodes_manquantes']) < 2 else "non codées"} : '
                     f'score inconnu pendant ce temps)')
    elif d.get('buts_hors_bornes_video'):  # P2-1713
        o, fv, dv = d['buts_hors_bornes_video'], S.get('fin_video'), S.get('debut_video')
        why = []
        if o.get('apres'):
            where = f", vidéo arrêtée à {period_label(fv['period'])} {_mmss(fv['clock'])}" if fv else ''
            why.append(f"{nb(o['apres'], 'but codé', 'buts codés')} après le dernier chrono lu au tableau{where} : non "
                       "filmé ou chrono codé à vérifier")
        if o.get('avant'):
            where = (f", lien commencé au plus tôt à {period_label(dv['period'])} {_mmss(dv['clock'])}" if dv and dv.get('hors_lien')
                     else f", vidéo commencée à {period_label(dv['period'])} {_mmss(dv['clock'])}" if dv else '')
            why.append(f"{nb(o['avant'], 'but codé', 'buts codés')} avant le premier chrono lu au tableau{where} : non "
                       "filmé ou chrono codé à vérifier")
        parts.append(f"temps passé en tête et plus longue période sans marquer non mesurés ({' ; '.join(why)})")
    else:
        parts.append('temps passé en tête non mesuré (bornes des périodes inconnues)')
    runs = d.get('serie_max')
    if runs:
        parts.append(f"plus longue série de buts sans réponse : {E(n['A'])} {runs['A']}, {E(n['B'])} {runs['B']}")
    dr = d.get('disette_max')
    if dr:
        parts.append(f"plus longue période sans marquer (temps de jeu) : {E(n['A'])} {_mmss(dr['A'])}, "
                     f"{E(n['B'])} {_mmss(dr['B'])}")
    lm = d.get('derniere_minute')
    if lm is None and d.get('fin_filmee') is None and (d.get('coupure_non_filmee') or {}).get('tableau'):
        other = d['coupure_non_filmee']['tableau'].get('autre_equipe')
        parts.append("buts dans la dernière minute d'une période non mesurés (but lu au tableau "
                     + ("codé pour l'autre équipe)" if other else "absent du codage)"))
    elif lm is None and d.get('fin_filmee') is None and (d.get('coupure_non_filmee') or d.get('trous_non_filmes')):
        parts.append("buts dans la dernière minute d'une période non mesurés (but marqué pendant un morceau non filmé)")
    if lm is None and d.get('fin_filmee') is not None:
        parts.append("buts dans la dernière minute d'une période non mesurés (fin de période non filmée)")
    if lm:
        parts.append(f"buts dans la dernière minute d'une période : {E(n['A'])} {lm['A']}, {E(n['B'])} {lm['B']}")
    shifts = d.get('buts_decales') or []
    if shifts:  # P2-1514 : but codé au mauvais moment (même total que le tableau) : déroulé calculé au chrono codé
        from analytics.scoreboard_clock import _fr as _sc_fr
        items = []
        for g in shifts[:5]:
            who = f" de {E(n[g['equipe']])}" if g.get('equipe') in n else ''
            seen = (f"{period_label(g['periode'])} {_mmss(g['chrono_avant'])}" if g['chrono_avant'] == g['chrono_apres']
                    else f"entre {period_label(g['periode'])} {_mmss(g['chrono_avant'])} et {_mmss(g['chrono_apres'])}")
            items.append(f"but{who} codé à {period_label(g['periode'])} {_mmss(g['chrono_code'])}, lu au tableau {seen} "
                         f"({g['avant'][0]}–{g['avant'][1]} → {g['apres'][0]}–{g['apres'][1]}, entre "
                         f"{_sc_fr(round(g['debut_s'], 1))} s et {_sc_fr(round(g['fin_s'], 1))} {_span_unit(S)}"
                         f"{_link_switch_txt(g)})")
        more = f" et {len(shifts) - 5} autre(s)" if len(shifts) > 5 else ''
        parts.append('<span id="butsDecales">chrono codé différent du tableau : ' + ' ; '.join(items) + more
                     + " — temps en tête, plus longue période sans marquer et buts de dernière minute calculés d'après "
                       "le chrono codé, à vérifier</span>")
    dups = _duplicate_goal_groups(S)
    if dups:  # P3-2170 : écarts, séries et temps en tête comptent chaque but du doublon probable
        items = [f"{k} buts de {E(n[T])} codés au même instant ({period_label(p)} {_mmss(c)})" for T, p, c, k in dups]
        parts.append('<span id="butsDoublons">à vérifier : ' + ' ; '.join(items) + ' — doublon probable, compté'
                     + ('s' if len(dups) > 1 else '') + " tel quel dans les écarts, les séries et le temps en tête</span>")
    head = 'Déroulé du score (buts codés)'
    if d.get('periodes_manquantes'):
        # Score de départ supposé 0–0 et buts des périodes absentes inconnus : écarts et changements en tête partiels.
        head += (f" — {', '.join(f'{period_label(p)}' for p in d['periodes_manquantes'])} {'non codée' if len(d['periodes_manquantes']) < 2 else 'non codées'}, écarts et changements en tête "
                 f"calculés sur les seules périodes codées")
    if d.get('coupure_non_filmee'):  # P2-1511 : changements en tête, égalisations, écarts, séries comptés jusque-là
        late = d['coupure_non_filmee'].get('code_plus_tard')  # P2-2040
        head += (f" {_gap_at(_UNTIL, d['coupure_non_filmee'])} (score codé faux ensuite"
                 + (f", jusqu'au {_late_goals_txt(S, d['coupure_non_filmee'])})" if late else ")"))
    return f'<p class="sub" id="derouleScore">{head} : ' + ' · '.join(parts) + '.</p>'


def _late_goals_txt(S, cut):
    """P2-2040 : « but de Lille codé P2 0:50 » (buts d'un morceau absent de la vidéo codés après lui)."""
    items = [f"but de {E(S['noms'].get(x['equipe'], x['equipe']))} codé {period_label(x['periode'])} {_mmss(x['chrono'] or 0)}"
             for x in cut.get('code_plus_tard') or []]
    return ', '.join(items)


def after_timeouts_html(S):
    """Suite des temps morts (P2-34) ; rien si aucun temps mort codé (non mesuré)."""
    d = S.get('apres_temps_mort')
    if not d:
        return ''
    if S.get('types_codes') is not None and 'tir' not in S['types_codes']:
        return ''  # P1-244 : aucun tir codé, tirs / buts qui suivent inconnus
    n = S['noms']

    def part(T, r):
        head = f"{E(n[T])} : {nb(r['temps_morts'], 'temps mort', 'temps morts')}, suivi{'s' if r['temps_morts'] > 1 else ''} "
        if not shots_measured(S, T) and (S.get('qualite') or {}).get('tirs', GOALS_ONLY_TEAM_MIN) >= GOALS_ONLY_TEAM_MIN:
            # P1-257 (seuil GOALS_ONLY_TEAM_MIN comme P1-251 : un extrait de 1–2 buts reste lu tel quel) : buts seuls codés pour l'équipe — un tir manqué après le temps mort n'est pas dans le codage :
            # « suivi d'un tir » serait sous-compté ; seuls les buts qui suivent sont connus.
            return head + f"d'un but dans les 35 s : {r['suivis_but']} (tirs manqués non codés : suite en tir non mesurée)"
        return (head + f"d'un tir dans les 35 s : {r['suivis_tir']}, d'un but : {r['suivis_but']}"
                + (f" (dont {r['sans_tir_fin_periode']} sans tir à moins de 35 s de la fin d'une période : fenêtre "
                   "incomplète)" if r.get('sans_tir_fin_periode') else '')
                + (f" (dont {r['sans_tir_fin_video']} sans tir à moins de 35 s de la fin de la vidéo : suite non filmée, "
                   "non mesurée)" if r.get('sans_tir_fin_video') else ''))
    txt = ' · '.join(part(T, r) for T, r in d.items() if r['temps_morts'])
    return ('<p class="sub" id="apresTempsMort">Après temps mort (1er tir de l\'équipe qui l\'a demandé, même période) — '
            + txt + '.</p>')


def after_exclusions_html(S):
    """Suite des exclusions (P2-43) ; rien si aucune exclusion codée (non mesuré)."""
    d = S.get('apres_exclusion')
    if not d or S.get('equipes_non_codees'):  # P1-245 : buts / exclusions d'une équipe inconnus
        return ''
    if S.get('types_codes') is not None and 'tir' not in S['types_codes']:
        return ''  # P1-244 : aucun tir codé, tirs / buts qui suivent inconnus
    n = S['noms']
    txt = ' · '.join(f"{E(n[T])} : {nb(r['exclusions'], 'exclusion adverse', 'exclusions adverses')}, suivie{'s' if r['exclusions'] > 1 else ''} d'un but marqué dans les {exclusion_s(S)} s : "
                     f"{r['suivies_but']} ({p0(100 * r['suivies_but'] / r['exclusions'])}), d'un but encaissé : "
                     f"{r['suivies_but_encaisse']}"
                     + (f" (dont {r['fenetre_incomplete']} à moins de {exclusion_s(S)} s de la fin d'une période sans période suivante codée : fenêtre incomplète)"
                        if r.get('fenetre_incomplete') else '')
                     + (f" (dont {r['fenetre_fin_video']} à moins de {exclusion_s(S)} s de la fin de la vidéo : suite non filmée, "
                        "non mesurée)" if r.get('fenetre_fin_video') else '') for T, r in d.items() if r['exclusions'])
    return (f'<p class="sub" id="apresExclusion">Après exclusion (premier but hors penalty dans les {exclusion_s(S)} s de jeu, même '
            'période ; ne prouve pas que le surnombre durait encore) — ' + txt + '.' + rejected_goals_note(S) + '</p>')


def rejected_goals_note(S):
    """P3-1620 : buts rejetés au dernier import (chrono illisible, instant non daté au tableau…) : absents des actions, donc des
    suites d'exclusion (« suivies d'un but 0/1 » peut venir d'un but rejeté qui suivait l'exclusion). Leur instant est
    inconnu : rien n'est compté ni deviné, la limite est dite à côté du chiffre."""
    rej = S.get('buts_rejetes') or {}
    parts = [f"{E(S['noms'][T]) if T in ('A', 'B') else 'équipe non reconnue'} {n}" for T, n in sorted(rej.items()) if n]
    if not parts:
        return ''
    total = sum(rej.values())
    return (f" {nb(total, 'but rejeté', 'buts rejetés')} au dernier import ({', '.join(parts)}, instant inconnu) "
            f"{'n’est' if total == 1 else 'ne sont'} pas compté{'' if total == 1 else 's'} ici : "
            "une exclusion peut avoir été suivie d'un but rejeté — à recoder pour le savoir.")


def simultaneous_note(S):
    """P1-891 : exclusions simultanées, dites à côté des supériorités (sinon « exclusions obtenues » ≠ occasions sans raison)."""
    n = S.get('exclusions_simultanees') or 0
    if not n:
        return ''
    return (f'<p class="sub" id="exclusionsSimultanees">{nb(n, "exclusion simultanée", "exclusions simultanées")} (une joueuse de '
            'chaque équipe au même instant de jeu) : égalité numérique, comptée'
            f'{"s" if n > 1 else ""} dans les fautes personnelles et les exclusions, mais pas comme occasion de supériorité '
            '(règle World Aquatics 10.9). Si les deux fautes ont eu lieu à des moments différents, corriger leur chrono.</p>')


def shot_timing_html(S):
    """Moment du tir dans la possession (P2-36) ; rien si aucune équipe n'a de possession codée."""
    if S.get('types_codes') is not None and 'tir' not in S['types_codes']:
        return ''  # P1-312 : aucun tir codé -> tableau de zéros trompeur (« 0 | 0 | 0 »), section absente
    rows = []
    for T in 'AB':
        m = S['equipes'][T].get('moment_tir')
        if not m:
            continue
        if shots_measured(S, T):
            cells = ''.join(f'<td>{b["buts"]}/{b["tirs"]} ({p0(b["pct"])})</td>' if b['tirs'] else '<td>0</td>'
                            for b in m['tranches'].values())
        else:  # P1-256 : buts seuls codés pour l'équipe -> « n/– », jamais « 3/3 (100 %) ».
            cells = ''.join(f'<td>{b["buts"]}/–</td>' if b['buts'] else '<td>–</td>' for b in m['tranches'].values())
        rows.append(f'<tr><td><span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])}</td>{cells}'
                    f'<td>{m["non_rattaches"]}</td></tr>')
    if not rows:
        return ''
    from analytics.advanced import SHOT_TIMING_BANDS
    head = ''.join(f'<th>{label}</th>' for _, _, label in SHOT_TIMING_BANDS)
    return ('<h3 id="momentTir">Moment du tir dans la possession</h3><div style="overflow-x:auto"><table><thead><tr>'
            f'<th>Équipe</th>{head}<th>Non rattachés</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
            '<p class="sub">Buts/tirs selon le temps écoulé depuis le début de la possession codée (même équipe, même '
            'période ; penalties exclus). « Non rattachés » : pas de possession codée dans les 35 s précédentes (plus si une exclusion adverse a relancé le temps de possession) '
            '(possession probablement non codée) — jamais placés dans une tranche.'
            + ('' if all(shots_measured(S, T) for T in ('A', 'B')) else
               ' « n/– » : seuls les buts sont codés pour cette équipe (tirs manqués inconnus).') + '</p>')


def _vclock(seconds):
    """P3-377 : « m:ss », ou « h:mm:ss » dès une heure de vidéo (plus de « ▶ 65:10 »)."""
    t = max(0, int(seconds))
    return f'{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}' if t >= 3600 else f'{t // 60}:{t % 60:02d}'


def _video_play(link, vs, parts=None):
    """Lien « ▶ m:ss » vers l'instant vidéo codé. P2-247 : vidéo assemblée depuis plusieurs fichiers
    (``parts`` = [{index, offset}] du manifeste) → ajoute le fichier d'origine et l'instant dans ce fichier."""
    if not link or vs is None:
        return '–'
    out = f'<a href="{E(link)}{vs:.0f}" title="Revoir à {vs:.0f} s">▶ {_vclock(vs)}</a>'
    timed = sorted((p for p in parts or [] if isinstance(p.get('offset'), (int, float))), key=lambda p: p['offset'])
    if len(timed) >= 2:
        part = next((p for p in reversed(timed) if vs >= p['offset']), None)
        local = vs - part['offset'] if part is not None else 0
        last = part is timed[-1] if part is not None else False
        if last and isinstance(part.get('duration'), (int, float)) and local > part['duration'] + 0.5:
            part = None  # au-delà de la dernière partie connue : rien n'est deviné
        if part is not None:
            out += (f'<br><span class="sub video-part">{E(part.get("kind") or "fichier")} {E(str(part.get("index") or timed.index(part) + 1))} · '
                    f'{_vclock(local)}</span>')
    return out


def _board_play(link, period, clock, readings, parts=None):
    """P2-1480 : but codé SANS instant vidéo (capture d'un lien, fichier de stats sans video_s) : lien « ≈ ▶ m:ss »
    vers le premier instant où le tableau lu affiche sa période et son chrono (``video_second_at``, comme la chronologie
    unifiée, P2-1479), fenêtre écrite et « à vérifier » ; rien n'est écrit dans le codage. '' si rien ne le situe."""
    if not link or not readings:
        return ''
    from analytics.scoreboard_clock import video_second_at
    try:
        placed = video_second_at(period, float(clock), readings)
    except (TypeError, ValueError, OverflowError):
        return ''
    if not placed:
        return ''
    vs, low, high = float(math.floor(placed['second'])), placed['low'], placed['high']  # lien et libellé à la même seconde
    window = (f"vers {_fr1(low)} s" if high - low < 0.5 else f"entre {_fr1(low)} et {_fr1(high)} s")
    play = _video_play(link, vs, parts).replace('▶', '≈ ▶', 1).replace(
        f'title="Revoir à {vs:.0f} s"',
        f'title="Instant vidéo non codé : situé d\'après le chrono lu au tableau ({window}), à vérifier"', 1)
    return (play + '<br><span class="sub board-placed">instant non codé : d\'après le chrono lu au tableau '
            f'({E(window)}), à vérifier</span>')


def _play_cell(link, row, readings, parts=None):
    """Lien vidéo d'une ligne codée : son instant codé, sinon (P2-1480 / P2-1481) l'instant situé d'après le tableau lu
    (jamais pour un tir au but), sinon « – »."""
    vs = row.get('video_s')
    play = _video_play(link, vs, parts)
    if vs is None and row.get('chrono') is not None and row.get('situation') != SHOOTOUT:
        play = _board_play(link, row.get('periode'), int(row.get('chrono') or 0), readings, parts) or play
    return play


def _fr1(x):
    return f'{float(x):.1f}'.replace('.', ',')


def goals_table(S, video_link=None, video_parts=None, board_readings=None):
    """Liste des buts (instant, buteuse, passeuse, situation, score) avec lien vers l'instant vidéo codé.
    ``board_readings`` (P2-1480) : lectures fiables du tableau de la vidéo du match (non périmée) pour situer un but
    codé sans instant vidéo."""
    tl = S['timeline']
    if not tl:
        return ''
    link = str(video_link or '')
    rows = []
    # P2-1510 : but absent du codage (lu au tableau, P2-1509, ou marqué pendant un morceau non filmé, P2-1474) : le score
    # codé des buts suivants est faux ; avant, « 2–0 » affiché sans réserve alors que le tableau montrait 2–1.
    cut = (S.get('deroule_score') or {}).get('coupure_non_filmee')
    after = [g for g in tl if cut and g.get('t') is not None and g['t'] > cut['debut']]
    late = {(x['equipe'], x['periode'], x['chrono'], x['t']) for x in (cut or {}).get('code_plus_tard') or []}
    if late:  # P2-2040 : but du morceau codé plus tard : score juste à partir de ce but (lui compris)
        until = max(x[3] for x in late)
        after = [g for g in after if g['t'] < until and (g.get('equipe'), g.get('periode'), g.get('chrono'), g['t']) not in late]
    # P2-1515 : but codé au mauvais moment (P2-1514) : chrono lu au tableau pour ce but affiché dans sa ligne
    shifted = {}
    for sh in (S.get('deroule_score') or {}).get('buts_decales') or []:
        shifted.setdefault((sh.get('equipe'), sh.get('periode'), sh.get('chrono_code')), sh)
    moved = {}
    for mv in S.get('buts_video_decales') or []:
        moved.setdefault((mv.get('equipe'), mv.get('periode'), mv.get('chrono_code'), mv.get('video_code')), mv)
    off_video = {(o.get('equipe'), o.get('periode'), o.get('chrono'), o.get('video_s')): o
                 for o in S.get('buts_hors_video') or []}
    dup_keys = {k[:3] for k in _duplicate_goal_groups(S)}  # P3-2170
    dup_seen = set()
    for g in tl:
        c = int(g.get('chrono') or 0)
        sh = shifted.pop((g.get('equipe'), g.get('periode'), g.get('chrono')), None)
        when_note = ''
        if sh:
            pl = period_label(sh['periode'])
            seen = (f"à {pl} {_mmss(sh['chrono_avant'])}" if sh['chrono_avant'] == sh['chrono_apres']
                    else f"entre {pl} {_mmss(sh['chrono_avant'])} et {_mmss(sh['chrono_apres'])}")
            when_note = f' <span class="sub butDecale">chrono codé ; but lu au tableau {seen}, à vérifier</span>'
        dk = (g.get('equipe'), g.get('periode'), c)
        if dk in dup_keys:  # P3-2170 : même équipe, même chrono qu'un autre but codé
            if dk in dup_seen:
                when_note += (' <span class="sub butDoublon">même équipe et même chrono qu\'un but codé au-dessus : '
                              'doublon probable, à vérifier</span>')
            dup_seen.add(dk)
        play = _play_cell(link, g, board_readings, video_parts)
        if (g.get('equipe'), g.get('periode'), g.get('chrono'), g.get('t')) in late:  # P2-2040
            when_note += (f' <span class="sub butCodeTard">chrono codé après le morceau absent de la vidéo '
                          f'({E(_gap_span(cut))}) où le tableau montre ce but : chrono codé à vérifier</span>')
        mv = moved.pop((g.get('equipe'), g.get('periode'), g.get('chrono'), g.get('video_s')), None)
        if mv:  # P2-1518 : instant vidéo codé loin du but lu au tableau (chrono codé juste)
            seen = (f"à {_fr1(mv['debut_s'])} s" if mv['debut_s'] == mv['fin_s']
                    else f"entre {_fr1(mv['debut_s'])} s et {_fr1(mv['fin_s'])} s")
            play += (f' <span class="sub videoDecalee">instant vidéo codé ; but lu au tableau {seen} '
                     f'{_span_unit(S)[2:]}, à vérifier</span>')
        ov = S.get('codage_apres_video')
        if ov and g.get('t') is not None and g['t'] > ov['fin'] + 10:  # P2-1536 : but codé après l'arrêt de la vidéo
            play += (f' <span class="sub apresVideo">codé après la fin de la vidéo ({period_label(ov["period"])} '
                     f'{_mmss(ov["clock"])}) : but non filmé, non vérifiable par la vidéo</span>')
        off = off_video.get((g.get('equipe'), g.get('periode'), g.get('chrono'), g.get('video_s')))
        if off and off.get('saut'):  # P3-1680 : instant vidéo au saut de la vidéo, chrono dans le passage absent
            a, b = off['saut']['avant'], off['saut']['apres']
            sw = off['saut'].get('passage_liens')
            if sw:  # P2-2540 : fin d'un lien YouTube du match, début du suivant : pas un saut dans une vidéo
                play += (f' <span class="sub horsVideo">instant codé au passage de la vidéo {sw[0]} à la vidéo {sw[1]} '
                         f'(lien suivant du match ; tableau lu {period_label(a[1])} {_mmss(a[2])} à {_fr1(a[0])} s puis '
                         f'{period_label(b[1])} {_mmss(b[2])} à {_fr1(b[0])} s de la chronologie du match) : chrono codé '
                         'dans le moment du match filmé par aucun des deux liens, ce but ne se voit pas à cet instant, '
                         'à vérifier</span>')
            else:
                play += (f' <span class="sub horsVideo">instant vidéo au saut de la vidéo (tableau lu '
                         f'{period_label(a[1])} {_mmss(a[2])} à {_fr1(a[0])} s puis {period_label(b[1])} {_mmss(b[2])} à '
                         f'{_fr1(b[0])} s) : chrono codé dans le passage absent, ce but ne se voit pas à cet instant, '
                         'à vérifier</span>')
        elif off and off.get('vu'):  # P2-2272 : le tableau montre ce but à l'instant vidéo codé
            vu = off['vu']
            play += (f' <span class="sub horsVideo">chrono codé dans un morceau absent de la vidéo '
                     f'({E(_gap_span(off["morceau"]))}), alors qu\'à l\'instant vidéo codé le tableau montre ce but '
                     f'({vu["avant"][0]}-{vu["avant"][1]} → {vu["apres"][0]}-{vu["apres"][1]} entre {_fr1(vu["debut"])} s '
                     f'et {_fr1(vu["fin"])} {"s de la chronologie du match" if S.get("chronologie_liens") else "s"}) : le but se voit à cet instant, c\'est le chrono codé qui est à vérifier</span>')
        elif off:  # P2-1527 : chrono codé dans un morceau absent de la vidéo : le lien ne montre pas ce but
            play += (f' <span class="sub horsVideo">chrono codé dans un morceau absent de la vidéo '
                     f'({E(_gap_span(off["morceau"]))}) : ce but ne se voit pas à cet instant, à vérifier</span>')
        passer = (_hash(g['passeuse']) + E(g['passeuse']) + _pname(S, g['equipe'], g['passeuse'])) if g.get('passeuse') else '–'
        if g.get('passeuse') and g.get('passeuse_deduite'):  # P1-162
            passer += (' <span class="sub" title="déduite de la passe réussie codée vers la buteuse juste avant le but">'
                       '(passe codée)</span>')
        rows.append(f'<tr><td>{period_label(g["periode"])} {c // 60:02d}:{c % 60:02d}{when_note}</td>'
                    f'<td><span class="chip" style="background:var(--{g["equipe"]})"></span>{E(S["noms"][g["equipe"]])}</td>'
                    f'<td>{_hash(g["joueur"] or "?")}{E(g["joueur"] or "?")}{_pname(S, g["equipe"], g["joueur"])}</td><td>{passer}</td>'
                    f'<td>{E(SITUATION_LABEL.get(g["situation"], g["situation"]))}</td><td><b>{g["A"]}–{g["B"]}</b>'
                    + (' <span class="sub">score codé, à vérifier</span>' if any(g is x for x in after) else '')
                    + f'</td><td>{play}</td></tr>')
    note = ''
    if late and not after:  # P2-2040 : aucun autre but entre le morceau et le but codé plus tard
        note = (f'<p class="sub warn" id="butCodeApresMorceau">{nb(cut["buts"], "but")} marqué'
                f'{"s" if cut["buts"] > 1 else ""} pendant un morceau absent de la vidéo ({E(_gap_span(cut))}), d\'après le '
                f'tableau, codé{"s" if cut["buts"] > 1 else ""} seulement après ({_late_goals_txt(S, cut)}) : chrono codé à '
                'vérifier ; le score codé correspond au dernier score lu au tableau.</p>')
    elif after and late:
        note = (f'<p class="sub warn" id="scoreCodeFauxApres">Score codé faux {_gap_at(_FROM, cut)} ({nb(cut["buts"], "but")} '
                f'marqué{"s" if cut["buts"] > 1 else ""} pendant un morceau absent de la vidéo ({E(_gap_span(cut))}), '
                f'codé{"s" if cut["buts"] > 1 else ""} seulement au {_late_goals_txt(S, cut)}) : colonne « Score » '
                f'{"du but" if len(after) == 1 else f"des {len(after)} buts"} d\'avant ce but à vérifier.</p>')
    elif after:
        if cut.get('tableau'):
            b = cut['tableau']
            who = f" de {E(S['noms'][b['equipe']])}" if b.get('equipe') in S['noms'] else ''
            why = (f"but{who} {b['avant'][0]}–{b['avant'][1]} → {b['apres'][0]}–{b['apres'][1]} lu au tableau, "
                   + ("codé pour l'autre équipe" if b.get('autre_equipe') else "absent du codage"))
        elif cut.get('autre_equipe'):  # P3-2172
            why = _other_team_piece_txt(S, cut)
        else:
            why = (f"{nb(cut['buts'], 'but')} marqué{'s' if cut['buts'] > 1 else ''} pendant un morceau absent de la vidéo "
                   f"({_gap_span(cut)}) et absent{'s' if cut['buts'] > 1 else ''} du codage")
        note = (f'<p class="sub warn" id="scoreCodeFauxApres">Score codé faux {_gap_at(_FROM, cut)} ({why}) : '
                f'colonne « Score » {"du but suivant" if len(after) == 1 else f"des {len(after)} buts suivants"} à '
                'vérifier.</p>')
    return ('<h3 id="listeButs">Liste des buts</h3><div style="overflow-x:auto"><table><thead><tr><th>Instant</th><th>Équipe</th>'
            '<th>Buteuse</th><th>Passe déc.</th><th>Situation</th><th>Score</th><th>Vidéo</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>' + note + assist_coverage_note(S) + uncoded_situations_note(S))


def uncoded_situations_note(S):
    """P1-376 : aucune situation de jeu codée (hors penalties) -> « Jeu placé (6c6) » n'est que la valeur par défaut
    d'une colonne vide : le dire, au lieu de laisser croire que chaque but a été vérifié en 6 contre 6."""
    if S.get('situations_tirs_codees', True) or not any(g.get('situation') == 'jeu_place' for g in S['timeline']):
        return ''
    return ('<p class="sub" id="situationsJeuPlaceDefaut">Aucune situation de jeu n\'est codée (supériorité, contre-attaque…, '
            'hors penalties) : « Jeu placé (6c6) » est la valeur par défaut d\'une colonne vide, non vérifiée. '
            'Coder la colonne « situation » pour distinguer les phases.</p>')


def situations_default_note(S, goals_known=True):
    """P2-474 : tableau « Situation / Buts/tirs » d'un match où aucune situation de jeu n'est codée : la ligne « Jeu
    placé (6c6) » réunit tous les tirs hors penalty (valeur par défaut d'une cellule vide), pas des tirs vérifiés à 6
    contre 6 — le dire sous le tableau."""
    if not goals_known or S.get('situations_tirs_codees', True):
        return ''
    return ('<p class="sub" id="situationsTirsParDefaut">Aucune situation de jeu n\'est codée sur les tirs (supériorité, '
            'contre-attaque…, hors penalties) : la ligne « Jeu placé (6c6) » réunit tous les tirs hors penalty (valeur par '
            'défaut d\'une colonne vide), sans vérification du 6 contre 6. Coder la colonne « situation » pour distinguer '
            'les phases.</p>')


def assist_coverage_note(S):
    """P2-120 : part des buts (hors penalties / tirs au but) portant une passe décisive, par équipe dont les passes
    décisives sont mesurées. Un but sans passeuse peut être une passe non codée OU une action individuelle : le
    codage ne permet pas de trancher, le rapport le dit au lieu de laisser lire « 0 passe déc. » comme un fait."""
    from analytics.events import SHOOTOUT, player_stat_measured
    parts, uncoded = [], []
    for T in 'AB':
        goals = [g for g in S.get('timeline') or [] if g['equipe'] == T and g.get('situation') not in ('penalty', SHOOTOUT)]
        if not goals:
            continue
        if not player_stat_measured(S, T, (), assist=True):
            # P3-581 : équipe dont aucune passeuse n'est codée -> citée (sinon simplement omise, lue comme oubli).
            uncoded.append(f'{E(S["noms"][T])} : passeuses non codées ({len(goals)} but{"s" if len(goals) > 1 else ""}'
                           ' sans mesure de passe décisive)')
            continue
        with_pass = sum(1 for g in goals if g.get('passeuse'))
        missing = len(goals) - with_pass
        parts.append(f'{E(S["noms"][T])} : {with_pass} but{"s" if with_pass > 1 else ""} sur {len(goals)} avec passe décisive codée'
                     + (f' ; {missing} sans passeuse (passe non codée ou action individuelle : indiscernable)'
                        if missing else ''))
    if not parts:
        return ''
    return ('<p class="sub" id="couverturePassesDec">Passes décisives (hors penalties) — ' + ' · '.join(parts + uncoded)
            + '.</p>')


def fouls_table(S, video_link=None, video_parts=None, board_readings=None):
    """Exclusions et penalties concédés (instant, fautive, provoquée par, but adverse dans les 20 s, lien vidéo).
    ``board_readings`` : P2-1481, faute codée sans instant vidéo située d'après le tableau lu (comme P2-1480)."""
    rows_in = S.get('fautes_graves') or []
    if not rows_in:
        return ''
    link = str(video_link or '')
    rows = []
    # P1-311 : buts adverses inconnus (aucun tir codé, ou équipe adverse sans action codée) -> « – », pas « non ».
    types = S.get('types_codes')
    no_shots = types is not None and 'tir' not in types
    uncoded = set(S.get('equipes_non_codees') or [])
    # P2-478 : précision codée (note : « brutalité », « raison : coup de coude ») et exclusion pour le reste du match
    # (3e faute personnelle, brutalité…) — colonne affichée seulement si au moins une ligne en a une.
    def precision(f):
        parts = []
        if f.get('definitive'):
            parts.append('exclue pour le reste du match (3e faute personnelle)' if f.get('fautes_perso', 0) >= 3
                         else 'exclue pour le reste du match')
        if f.get('simultanee'):
            parts.append('exclusion simultanée des deux équipes (pas de supériorité)')  # P1-891
        if f.get('note'):
            parts.append(f['note'])
        return ' — '.join(parts)
    show_precision = any(precision(f) for f in rows_in)
    for f in rows_in:
        c = int(f.get('chrono') or 0)
        play = _play_cell(link, f, board_readings, video_parts)
        kind = 'Penalty concédé' if f['type'] == 'penalty_concede' else 'Exclusion'
        rows.append(f'<tr><td>{period_label(f["periode"])} {c // 60:02d}:{c % 60:02d}</td>'
                    f'<td><span class="chip" style="background:var(--{f["equipe"]})"></span>{E(S["noms"][f["equipe"]])}</td>'
                    f'<td>{kind}</td><td>{(_hash(f["joueur"]) + E(f["joueur"]) + _pname(S, f["equipe"], f["joueur"])) if f.get("joueur") else "–"}</td>'
                    f'<td>{(_hash(f["provoquee_par"]) + E(f["provoquee_par"]) + _pname(S, "B" if f["equipe"] == "A" else "A", f["provoquee_par"])) if f.get("provoquee_par") else "–"}</td>'
                    f'<td>{"–" if f.get("simultanee") or no_shots or ("B" if f["equipe"] == "A" else "A") in uncoded else "oui" if f["but_adverse_20s"] else ("non (fin de période)" if c < exclusion_s(S) and not f.get("suite_codee") else "non mesuré (fin de vidéo)" if f.get("fin_video") else "non")}</td>'
                    + (f'<td>{E(precision(f)) or "–"}</td>' if show_precision else '')
                    + f'<td>{play}</td></tr>')
    return ('<h3 id="listeExclusions">Exclusions et penalties</h3><div style="overflow-x:auto"><table><thead><tr><th>Instant</th>'
            f'<th>Équipe fautive</th><th>Faute</th><th>Fautive</th><th>Provoquée par</th><th>But adverse ≤ {exclusion_s(S)} s</th>'
            + ('<th>Précision codée</th>' if show_precision else '') + '<th>Vidéo</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
            f'<p class="sub">« But adverse ≤ {exclusion_s(S)} s » : but codé de l\'équipe adverse dans les {exclusion_s(S)} s de jeu suivantes (pour une exclusion '
            'en fin de période, début de la période suivante compris : l\'exclusion continue après la pause) '
            '(durée maximale d\'une exclusion ; après une exclusion, seul le premier but compte — un but met fin à l\'exclusion — '
            'et les buts sur penalty sont exclus : ils suivent une autre faute ; pour un penalty concédé, tout but adverse '
            'de la fenêtre compte, à commencer par le penalty converti) ; '
            f'« non (fin de période) » : faute à moins de {exclusion_s(S)} s de la fin de la période, sans période suivante codée, fenêtre incomplète ; '
            + (f'« non mesuré (fin de vidéo) » : faute à moins de {exclusion_s(S)} s de la fin de la vidéo qui a servi au codage, '
               'suite non filmée ; ' if any(f.get('fin_video') for f in rows_in) else '') +
            '« – » = non codé'
            + (', ou exclusion simultanée des deux équipes (égalité numérique)' if any(f.get('simultanee') for f in rows_in) else '')
            + '.</p>')


def annotated_actions(S, events, video_link=None, video_parts=None, board_readings=None):
    """P2-479 : actions dont le codage porte une note (raison d'une perte, « brutalité », « vu en vidéo »…), dans l'ordre
    du jeu. Avant, ces notes n'apparaissaient que dans le CSV / l'export : jamais dans le rapport. Texte repris tel que
    codé, rien n'est déduit ; '' si aucune note."""
    from analytics.events import ISSUE_LABEL, TYPE_LABEL, coded_label
    rows_in = sorted((e for e in events or [] if str(e.get('note') or '').strip()), key=lambda e: e.get('t') or 0)
    if not rows_in:
        return ''
    link = str(video_link or '')
    rows = []
    for e in rows_in:
        c = int(e.get('chrono') or 0)
        T = e.get('equipe')
        team = (f'<span class="chip" style="background:var(--{T})"></span>{E(S["noms"][T])}' if T in ('A', 'B') else '–')
        who = ((_hash(e['joueur']) + E(e['joueur']) + (_pname(S, T, e['joueur']) if T in ('A', 'B') else ''))
               if e.get('joueur') else '–')
        action = coded_label(e.get('type'), TYPE_LABEL) + (f' · {coded_label(e.get("issue"), ISSUE_LABEL)}' if e.get('issue') else '')
        rows.append(f'<tr><td>{period_label(e["periode"])} {c // 60:02d}:{c % 60:02d}</td><td>{team}</td><td>{who}</td>'
                    f'<td>{E(action)}</td><td>{E(str(e["note"]).strip())}</td>'
                    f'<td>{_play_cell(link, e, board_readings, video_parts)}</td></tr>')
    return ('<section id="annotees"><h2>Actions annotées</h2><p class="sub">Notes saisies au codage ou dans le fichier '
            'importé (raison d\'une perte, nature d\'une faute…), reprises telles quelles, dans l\'ordre du jeu.</p>'
            '<div style="overflow-x:auto"><table><thead><tr><th>Instant</th><th>Équipe</th><th>Joueuse</th><th>Action</th>'
            '<th>Note</th><th>Vidéo</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div></section>')


def player_fouls_table(S):
    """Fautes personnelles par joueuse et par période (P2-40) ; 3e faute = exclusion définitive (instant écrit)."""
    d = S.get('fautes_joueuse_periode') or {}
    if not d:
        return ''
    pers = sorted({p for v in d.values() for p in v['periodes']} | set(S.get('periodes') or []))  # P2-518 : toutes les périodes codées
    head = ''.join(f'<th>{period_label(p)}</th>' for p in pers)
    rows = []
    for (t, j), v in sorted(d.items(), key=lambda kv: (kv[0][0], -kv[1]['total'], kv[0][1])):
        cells = ''.join(f'<td>{v["periodes"].get(p, 0) or "–"}</td>' for p in pers)
        fin = v.get('definitive')
        third = f'{period_label(fin[0])} {int(fin[1] or 0) // 60:02d}:{int(fin[1] or 0) % 60:02d}' if fin else '–'
        rows.append(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                    f'{cells}<td><b>{v["total"]}</b>{" ⛔" if v["total"] >= 3 or fin else ""}</td><td>{third}</td></tr>')
    return ('<h3 id="fautesJoueusePeriode">Fautes personnelles par joueuse et par période</h3><div style="overflow-x:auto">'
            f'<table><thead><tr><th>Joueuse</th>{head}<th>Total</th><th>Exclusion définitive</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>'
            '<p class="sub">Exclusions + penalties concédés codés avec la fautive ; une faute sans fautive codée n\'est '
            'attribuée à personne ; « – » : aucune faute codée de la joueuse dans la période. Exclusion définitive : '
            '3e faute personnelle, brutalité, exclusion avec remplacement ou exclusion définitive codée (instant écrit).</p>')


def player_situations_table(S):
    """Tirs par joueuse et par situation (P2-35) : buts/tirs dans chaque situation codée du match + tirs cadrés."""
    d = S.get('tirs_joueuse_situation') or {}
    if not d:
        return ''
    sits = [s for s in SITUATIONS if any(s in v for v in d.values())]
    head = ''.join(f'<th>{E(SITUATION_LABEL[s])}</th>' for s in sits)
    rows = []
    for (t, j), v in sorted(d.items(), key=lambda kv: (kv[0][0], -sum(c['buts'] for c in kv[1].values()), kv[0][1])):
        tirs = sum(c['tirs'] for c in v.values())
        cadres = sum(c['cadres'] for c in v.values())
        # P1-254 : buts seuls codés (match P1-243 ou équipe P1-251) -> « 3/– », cadrés « – » (pas « 3/3 (100 %) »).
        known = shots_measured(S, t)
        cells = ''.join((f'<td>{v[s]["buts"]}/{v[s]["tirs"] if known else "–"}</td>') if s in v else '<td>–</td>' for s in sits)
        rows.append(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                    f'{cells}<td>{f"{cadres}/{tirs} ({p0(100 * cadres / tirs)})" if known else "–"}</td></tr>')
    return ('<h3 id="tirsJoueuseSituation">Tirs par joueuse et par situation</h3><div style="overflow-x:auto"><table>'
            f'<thead><tr><th>Joueuse</th>{head}<th>Cadrés</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
            '<p class="sub">Buts/tirs par situation codée (situation non saisie = jeu placé'
            + ('' if S.get('situations_tirs_codees', True) else  # P2-474
               ' ; aucune situation de jeu n\'est codée dans ce match : la colonne « Jeu placé (6c6) » réunit tous les '
               'tirs hors penalty, sans vérification du 6 contre 6')
            + ') ; cadrés = buts + arrêts. '
            'Seuls les tirs dont la tireuse est codée sont comptés ; « – » : aucun tir de la joueuse dans cette situation.'
            + ('' if all(shots_measured(S, T) for T in ('A', 'B')) else
               ' « n/– » : seuls les buts sont codés pour cette équipe (tirs manqués inconnus).') + '</p>')


def player_zones_table(S):
    """Tirs localisés par joueuse et par zone (P2-38) : buts/tirs ; rien si aucun tir localisé avec tireuse."""
    d = S.get('tirs_joueuse_zone') or {}
    if not d:
        return ''
    zones = [z for z in SHOT_ZONES if any(z in v for v in d.values())]
    head = ''.join(f'<th>{E(z)}</th>' for z in zones)
    rows = []
    for (t, j), v in sorted(d.items(), key=lambda kv: (kv[0][0], -sum(c['tirs'] for c in kv[1].values()), kv[0][1])):
        known = shots_measured(S, t)  # P1-254
        cells = ''.join(f'<td>{v[z]["buts"]}/{v[z]["tirs"] if known else "–"}</td>' if z in v else '<td>–</td>' for z in zones)
        rows.append(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>{cells}</tr>')
    return ('<h3 id="tirsJoueuseZone">Tirs localisés par joueuse et par zone</h3><div style="overflow-x:auto"><table>'
            f'<thead><tr><th>Joueuse</th>{head}</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
            '<p class="sub">Buts/tirs par zone (repère du but attaqué) ; seuls les tirs localisés dont la tireuse est codée '
            'sont comptés (penalties exclus) ; « – » : aucun tir de la joueuse dans cette zone.'
            + ('' if all(shots_measured(S, T) for T in ('A', 'B')) else
               ' « n/– » : seuls les buts sont codés pour cette équipe (tirs manqués inconnus).') + '</p>')


def goalkeepers_table(S):
    """Arrêts par gardienne (tirs cadrés subis codés avec la colonne « gardienne »)."""
    gks = [(k, c) for k, c in S['joueuses'].items() if c.get('gk_cadres')]
    if not gks:
        return ('<p class="sub" id="gardiennes">Arrêts par gardienne non mesurés : renseigner la colonne « gardienne » '
                '(bonnet de la gardienne adverse) sur les tirs cadrés.</p>')
    gsit = S.get('gardiennes_situation') or {}

    def gk_sits(k):
        v = gsit.get(k) or {}
        return ' · '.join(f'{E(situation_text(S, sit))} {v[sit]["arrets"]}/{v[sit]["cadres"]}'  # P2-474
                          for sit in SITUATIONS if sit in v) or '–'
    # P1-251 : seuls les buts de l'adversaire codés -> arrêts, tirs cadrés subis et % inconnus (buts encaissés gardés).
    rows = ''.join(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                   f'<td>{c.get("gk_arrets", 0)}</td><td>{c.get("gk_buts", 0)}</td><td>{c["gk_cadres"]}</td>'
                   f'<td>{p0(100 * c.get("gk_arrets", 0) / c["gk_cadres"])}</td><td>{gk_sits((t, j))}</td></tr>'
                   if shots_measured(S, other(t)) else
                   f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                   f'<td>–</td><td>{c.get("gk_buts", 0)}</td><td>–</td><td>–</td><td>–</td></tr>'
                   for (t, j), c in sorted(gks, key=lambda kv: kv[0]))
    return ('<h3 id="gardiennes">Par gardienne</h3><table><thead><tr><th>Gardienne</th><th>Arrêts</th><th>Buts encaissés</th>'
            f'<th>Tirs cadrés subis</th><th>% arrêts</th><th>Arrêts / cadrés par situation</th></tr></thead><tbody>{rows}</tbody></table>'
            '<p class="sub">Seuls les tirs où la gardienne est codée sont comptés (le total équipe ci-dessus reste la référence).</p>'
            + goalkeepers_zone_table(S))


def goalkeepers_zone_table(S):
    """Arrêts / tirs cadrés subis par gardienne et par zone de tir (P2-44) ; rien sans tir cadré localisé."""
    d = S.get('gardiennes_zone') or {}
    if not d:
        return ''
    zones = [z for z in SHOT_ZONES if any(z in v for v in d.values())]
    head = ''.join(f'<th>{E(z)}</th>' for z in zones)
    rows = ''.join(f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                   + ''.join(f'<td>{v[z]["arrets"]}/{v[z]["cadres"]}</td>' if z in v else '<td>–</td>' for z in zones) + '</tr>'
                   for (t, j), v in sorted(d.items()) if shots_measured(S, other(t)))  # P1-251
    if not rows:
        return ''
    return ('<h3 id="gardiennesZone">Arrêts par gardienne et par zone de tir</h3><div style="overflow-x:auto"><table>'
            f'<thead><tr><th>Gardienne</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
            '<p class="sub">Arrêts / tirs cadrés subis, tirs localisés hors penalty (zone vue du but attaqué) ; '
            '« – » : aucun tir cadré subi dans cette zone.</p>')


def cmp_row(label, a, b, fmt=g, higher_better=True):
    av, bv = a or 0, b or 0
    m = max(av, bv, 1e-9)
    wa, wb = 100 * av / m, 100 * bv / m
    return (f'<div class="cmp"><div class="l"><span>{"–" if a is None else fmt(a)}</span><div class="bar" style="width:{wa*.8:.0f}%;background:var(--A)"></div></div>'
            f'<div class="lab">{E(label)}</div><div class="r"><div class="bar" style="width:{wb*.8:.0f}%;background:var(--B)"></div>'
            f'<span>{"–" if b is None else fmt(b)}</span></div></div>')


def _serie(n):
    """Fin de phrase « plus longue série » : « 1 buts consécutifs » n'a pas de sens (P3-5)."""
    return f"plus longue série : {n} buts consécutifs" if n >= 2 else "jamais deux buts de suite sans réponse adverse"


SHOTS_ONLY_ROWS = ('Tirs', 'Réussite au tir %', 'Tirs cadrés %', 'Arrêts gardienne', 'Arrêts %')


def _files_period_goals_notes(S, ranked, regular):
    """P2-2726 (sonde 712 `sonde_deux_fichiers.py --duree 8:00 --code-lille 6:30 --feuilles ecart --tableaux juste --xlsx
    fichiers`) : « Granville marque autant dans chaque période (1 but) » alors que les feuilles par joueuse de période importées
    lui donnent 2 buts en P1 : la meilleure période / la régularité ne valent que pour les buts codés. Pour chaque équipe dont
    elles sont dites (``ranked``) et chaque fichier qui donne les buts par quart : périodes CODÉES où le fichier compte autrement
    que le codage. Constat « à vérifier » ; rien n'est corrigé."""
    out, found = [], {}
    for f in S.get('buts_periodes_fichiers') or []:
        per_file = f.get('periodes') or {}
        for T in ranked:
            X = S['equipes'][T]
            coded = {p: v for p, v in (X.get('buts_periode') or {}).items() if regular(p)}
            diffs = []
            if f.get('mi_temps'):  # P2-2732 : fichier par mi-temps — MT1 = P1 + P2, MT2 = P3 + P4, seulement si les deux quarts sont codés
                coded = {int(p): int(v or 0) for p, v in coded.items() if str(p).isdigit()}
                for h, (q1, q2) in ((1, (1, 2)), (2, (3, 4))):
                    v = (per_file.get(h) or per_file.get(str(h)) or {}).get(T)
                    if q1 not in coded or q2 not in coded or not isinstance(v, int) or isinstance(v, bool):
                        continue
                    c = coded[q1] + coded[q2]
                    if v != c:
                        diffs.append(f"{v} but{'s' if v > 1 else ''} en {'1re' if h == 1 else '2e'} mi-temps "
                                     f"({period_label(q1)} + {period_label(q2)} : {c} codé{'s' if c > 1 else ''})")
                coded = {}
            for p in sorted(coded, key=lambda q: int(q) if str(q).isdigit() else 99):
                try:
                    v = (per_file.get(int(p)) or per_file.get(str(p)) or {}).get(T)
                except (TypeError, ValueError):
                    v = None
                if isinstance(v, int) and v != int(coded[p] or 0):
                    diffs.append(f"{v} but{'s' if v > 1 else ''} en {period_label(p)} ({int(coded[p] or 0)} codé"
                                 f"{'s' if int(coded[p] or 0) > 1 else ''})")
            if diffs:
                found.setdefault((T, tuple(diffs)), []).append(str(f.get('doc') or ''))
    # P3-2733 (sonde 713) : feuilles par joueuse et tableau d'équipes qui comptent pareil -> une seule phrase, les deux cités
    for (T, diffs), docs in found.items():
        who = ' et '.join(f"les {d}" if d.startswith('feuilles') else f"le {d}" for d in docs)
        out.append(f"D'après {who}, {E(S['equipes'][T]['nom'])} marque {', '.join(diffs)} : meilleure période et "
                   "régularité ci-dessus ne valent que pour les buts codés — à vérifier.")
    return out


def insights(S, spatial=None):
    A, B = S['equipes']['A'], S['equipes']['B']
    out = []
    shots_ok = {T: shots_measured(S, T) for T in ('A', 'B')}  # P1-253
    for T, X, O in (('A', A, B), ('B', B, A)):
        n = X['nom']
        if S.get('equipes_non_codees'):
            pass  # P1-245 : surnombres inconnus (fautes / buts d'une équipe non codés)
        elif X['sup_occasions'] and X.get('sup_buts_inconnus'):
            # P1-242 : occasions connues (exclusions adverses), buts en supériorité non codés -> pas de « 0 % ».
            shots_coded = 'tir' in (S.get('types_codes') or ['tir'])
            follow = ''
            r = (S.get('apres_exclusion') or {}).get(T) or {}
            if shots_coded and r.get('exclusions'):
                # P3-2611 (lacune 700) : « buts en supériorité non mesurés » à côté de « exclusions adverses suivies d'un but
                # dans les 18 s : 1/1 » plus bas : les deux sont vrais (colonne situation non codée / fait chronologique) ;
                # rapprochés ici pour ne pas se lire comme une contradiction.
                follow = (f" D'après les chronos, {r['suivies_but']}/{r['exclusions']} exclusion"
                          f"{'s' if r['exclusions'] > 1 else ''} adverse{'s' if r['exclusions'] > 1 else ''} "
                          f"suivie{'s' if r['exclusions'] > 1 else ''} d'un but {de(n)} dans les {exclusion_s(S)} s — "
                          "sans preuve que le surnombre durait encore.")
            out.append(f"<b>{E(n)}</b> obtient {nb(X['sup_occasions'], 'occasion')} de supériorité ; buts en supériorité "
                       + ("non mesurés (aucun tir codé)." if not shots_coded  # P1-311
                          else "non mesurés (aucun tir ni possession codé « superiorite »)." + follow))
        elif X['sup_occasions']:
            # P1-259 : occasions relevées au nombre de buts (exclusions non codées) -> « au moins n », pas de %.
            def conv(Y):
                if Y.get('sup_occasions_plancher'):
                    # P1-272 : plancher dû à une brutalité (4 min de supériorité qu'un but n'interrompt pas).
                    why = ('brutalité : 4 min de supériorité, attaques ratées non comptées' if Y.get('sup_occasions_plancher_brutalite')
                           else 'exclusions non toutes codées')
                    return (f"{Y['sup_buts']} supériorité{'s' if Y['sup_buts'] > 1 else ''} sur au moins {Y['sup_occasions']} "
                            f"({why}, % non mesuré)")
                late = int(Y.get('sup_occasions_fin_periode') or 0)
                # P2-1504 : occasion sur exclusion à moins de 18 s de la fin d'une période (surnombre écourté), dite
                # dans la section Supériorité mais pas ici : « 0/1 supériorités (0 %) » se lisait comme un échec entier.
                tail = (f", dont {late} écourtée{'s' if late > 1 else ''} par la fin de période" if late else '')
                return f"{Y['sup_buts']}/{Y['sup_occasions']} supériorités ({p0(Y['sup_pct'])}{tail})"
            vs = (f" ; adversaire : {conv(O)}" if O['sup_occasions'] else '')
            out.append(f"<b>{E(n)}</b> convertit {conv(X)}{vs}.")
        z = X['par_zone']
        if z and X['buts']:
            close = sum(v['buts'] for k, v in z.items() if k.startswith(('0-2', '2-5')))
            # Dénominateur = buts localisés : un but sans coordonnées n'est ni « près » ni « loin ».
            located = sum(v['buts'] for v in z.values())
            big = [(k, v) for k, v in z.items() if v['tirs'] >= 4]
            # P1-166 : « la plus rentable » n'a de sens qu'en comparant au moins deux zones et avec au moins un but ;
            # sinon (une seule zone ≥ 4 tirs, ou 0 but partout) on ne qualifie pas une zone à 0 % de « rentable ».
            best = max(big, key=lambda kv: kv[1]['pct'] or 0) if len(big) >= 2 else None
            if best and not best[1]['buts']:
                best = None
            # P1-173 : « la plus rentable » doit aussi dépasser strictement les autres zones à ≥ 4 tirs (pas d'égalité)
            # et la réussite moyenne des tirs localisés de l'équipe ; sinon une zone à 1/4 (25 %) serait « rentable ».
            if best:
                b_pct = best[1]['buts'] / best[1]['tirs']
                others = [v['buts'] / v['tirs'] for k, v in big if k != best[0]]
                loc_shots = sum(v['tirs'] for v in z.values())
                avg = (located / loc_shots) if loc_shots else 0
                if any(o >= b_pct for o in others) or b_pct <= avg:
                    best = None
            vol = max(z.items(), key=lambda kv: kv[1]['tirs'])
            # P2-333 : à égalité de tirs, toutes les zones ex æquo sont citées (avant : la première du dictionnaire
            # était seule « la plus utilisée », alors qu'une autre zone comptait autant de tirs).
            tied = [k for k, v in z.items() if v['tirs'] == vol[1]['tirs']]
            # Penalties hors zones (P1-128) : ni « localisés », ni « non localisés » ; signalés à part.
            pen_goals = (X.get('par_situation') or {}).get('penalty', {}).get('buts', 0)
            unlocated = X['buts'] - pen_goals - located
            where = (f"{close}/{located} buts localisés marqués à moins de 5 m"
                     + (f" ({nb(unlocated, 'but non localisé', 'buts non localisés')})" if unlocated else '')
                     + (f", hors {nb(pen_goals, 'penalty', 'penalties')}" if pen_goals else '')) if located else "aucun but localisé"
            # P1-253 : feuille de buteuses (≥ GOALS_ONLY_TEAM_MIN buts, aucun tir manqué) -> la zone compte des buts.
            unit = ('tir' if shots_ok[T] or (X['tirs'] < GOALS_ONLY_TEAM_MIN and S.get('tirs_manques_mesures') is False)
                    else 'but')  # P1-276 : 2 buts seuls d'une équipe signalée = des buts
            many = vol[1]['tirs'] > 1
            used = (f"zone la plus utilisée : {vol[0]} ({vol[1]['tirs']} {unit}{'s' if many else ''})" if len(tied) == 1
                    else f"zones les plus utilisées, à égalité : {', '.join(tied[:-1])} et {tied[-1]} "
                         f"({vol[1]['tirs']} {unit}{'s' if many else ''} chacune)")
            out.append(f"{E(n)} : {where} ; {used}"
                       + (f", la plus rentable (≥ 4 tirs) : {best[0]} ({best[1]['buts']}/{best[1]['tirs']})." if best else '.'))
        if X['contre_attaques'] and S.get('contre_attaques_codees') is False:
            # P1-84 : situation codée sur les seuls tirs (aucune possession en contre-attaque) : le comparatif dit « non
            # codé » ; on ne cite que les buts, le nombre de contre-attaques (plancher = buts, P1-71) n'est pas mesuré.
            if X['contre_attaques_buts']:
                out.append(f"{E(n)} : {nb(X['contre_attaques_buts'], 'but codé', 'buts codés')} en contre-attaque (nombre de "
                           f"contre-attaques non mesuré : situation non codée sur les possessions).")
        elif X['contre_attaques'] and X.get('contre_attaques_possessions_non_codees'):
            # P1-346 : une partie des possessions sans situation (fichier qui n'en code pas) : minimum, pas un total.
            k = X['contre_attaques_possessions_non_codees']
            out.append(f"{E(n)} : au moins {nb(X['contre_attaques'], 'contre-attaque')}, {nb(X['contre_attaques_buts'], 'but')} "
                       f"({nb(k, 'possession', 'possessions')} sans situation codée : contre-attaques éventuelles non comptées).")
        elif X['contre_attaques']:
            out.append(f"{E(n)} : {nb(X['contre_attaques'], 'contre-attaque')}, {nb(X['contre_attaques_buts'], 'but')}.")
        if X['pertes'] and X['possessions'] and X.get('pct_pertes') is not None:
            lost = X.get('pertes_perimetre_possessions', X['pertes'])
            f30 = X.get('fins_30s') or 0
            out.append(f"{E(n)} perd le ballon sur {p0(X['pct_pertes'])} de ses possessions codées ({nb(lost, 'perte')} sur "
                       f"{X['possessions']} possession{'s' if X['possessions'] > 1 else ''}"
                       + (f", hors {nb(f30, f'fin des {possession_s(S)} s', f'fins des {possession_s(S)} s')} comptée{'s' if f30 > 1 else ''} à part" if f30 else '')
                       # P2-212 : pertes codées dans des périodes sans possession codée, exclues du % (sinon « 0 perte »
                       # à côté de « Pertes de balle 1 » au comparatif, sans explication).
                       + (f" ; {nb(X['pertes'] - lost, 'autre perte codée', 'autres pertes codées')} dans des périodes "
                          f"sans possession codée, hors de ce %" if X['pertes'] > lost else '')
                       + ").")
        elif X['pertes'] and X['possessions'] and X.get('pertes_possessions_incoherent'):
            lost, can_lose = X['pertes_possessions_incoherent']
            out.append(f"{E(n)} : {nb(lost, 'perte codée', 'pertes codées')} pour {nb(can_lose, 'possession', 'possessions')} "
                       f"codée{'s' if can_lose > 1 else ''} pouvant finir par une perte (les autres se terminent par un but, "
                       f"un tir, une exclusion…) — possessions incomplètement codées, % de pertes non mesuré.")
        mt = X.get('moment_tir')
        if mt and shots_measured(S, T):  # P1-256 : pas de comparaison de réussite sur des buts seuls.
            linked = sum(b['tirs'] for b in mt['tranches'].values())
            late = mt['tranches'].get('20 s et plus') or {}
            if linked >= 6 and late.get('tirs'):
                # P1-167 : « souvent forcés » était affirmé même quand ces tirs réussissaient mieux que les autres ;
                # on compare désormais aux tirs pris avant 20 s de possession (même équipe, même match).
                early_t = linked - late['tirs']
                early_g = sum(b['buts'] for b in mt['tranches'].values()) - late['buts']
                head = (f"{E(n)} prend {late['tirs']}/{linked} tirs rattachés à une possession après 20 s de possession "
                        f"({nb(late['buts'], 'but')}, {p0(late['pct'])})")
                if early_t >= 3:
                    early_pct = 100.0 * early_g / early_t
                    late_pct = 100.0 * late['buts'] / late['tirs']
                    verdict = (" : tirs de fin de possession, moins réussis que les tirs pris plus tôt" if late_pct < early_pct
                               else " : réussite au moins égale aux tirs pris plus tôt, pas de signe de tirs forcés")
                    out.append(f"{head}{verdict} ({p0(early_pct)} avant 20 s).")
                else:
                    out.append(f"{head}.")
    diff = (A['exclusions_obtenues'] - B['exclusions_obtenues'])
    one_side = S.get('exclusions_un_seul_cote') or {}
    for T, n_other in one_side.items():
        # P1-335 : « Bilan des exclusions favorable (+12) » affirmé alors que les exclusions d'une équipe ne sont pas codées.
        out.append(f"Exclusions codées d'un seul côté : {E(S['noms'][other(T)])} {nb(n_other, 'exclusion')} commises, "
                   f"{E(S['noms'][T])} aucune — celles {de(S['noms'][T])} probablement non codées : bilan des exclusions, "
                   f"supériorités {de(S['noms'][other(T)])} et infériorités {de(S['noms'][T])} non mesurés (à vérifier).")
    # P1-347 : supériorités sans exclusion codée (plancher hors brutalité) = exclusions obtenues sous-comptées.
    missing_excl = lambda X: bool(X.get('sup_occasions_plancher') and not X.get('sup_occasions_plancher_brutalite'))
    if diff and not S.get('equipes_non_codees') and not one_side:  # P1-245, P1-335
        lead, trail = (A, B) if diff > 0 else (B, A)
        if missing_excl(trail):
            out.append(f"Bilan des exclusions non établi : {E(lead['nom'])} en a obtenu {abs(diff)} de plus dans le codage, mais "
                       f"{E(trail['nom'])} a des attaques en supériorité sans exclusion adverse codée (exclusions "
                       f"{de(lead['nom'])} probablement non toutes codées) — à vérifier.")
        else:
            gap = f"au moins +{abs(diff)}" if missing_excl(lead) else f"+{abs(diff)}"
            out.append(f"Bilan des exclusions favorable à <b>{E(lead['nom'])}</b> ({gap}) : chaque exclusion offre jusqu'à {exclusion_s(S)} s de jeu à 6 contre 5 (fin anticipée sur but ou récupération du "
                           "ballon par l'équipe en infériorité), principale situation spéciale du jeu.")
    ax = S.get('apres_exclusion') or {}
    parts = [f"{E(S['noms'][T])} {r['suivies_but']}/{r['exclusions']}"
             + (f" (dont {r['fenetre_incomplete']} en fin de période, fenêtre incomplète)" if r.get('fenetre_incomplete') else '')
             + (f" (dont {r['fenetre_fin_video']} en fin de vidéo, suite non filmée)" if r.get('fenetre_fin_video') else '')
             for T, r in ax.items() if r['exclusions']]
    if parts and (S.get('types_codes') is None or 'tir' in S['types_codes']) and not S.get('equipes_non_codees'):  # P1-244 : buts inconnus sans tir codé
        out.append(f"Exclusions adverses suivies d'un but dans les {exclusion_s(S)} s (hors penalty) : " + ' · '.join(parts) + '.'
                   + rejected_goals_note(S))  # P3-1620
    # P1-132 : période non codée AVANT la dernière codée (buts de cette période inconnus) -> « chaque période codée »
    # et séries signalées partielles. Codage arrêté en cours de match : bandeau « périodes non codées » (P1-58).
    gap = bool((S.get('deroule_score') or {}).get('periodes_manquantes'))
    each = 'chaque période codée' if gap else 'chaque période'
    serie = (lambda n: _serie(n) + ' (périodes codées seulement)') if gap else _serie
    # P2-2050 (sonde 645) : but marqué pendant un morceau absent de la vidéo et absent du codage (score codé faux ensuite) :
    # le déroulé compte les séries jusque-là (« plus longue série de buts sans réponse : Granville 1 »), les points clés
    # disaient « plus longue série : 2 buts consécutifs » par-dessus le but non codé de l'autre équipe -> mêmes séries.
    cut = (S.get('deroule_score') or {}).get('coupure_non_filmee')
    series = S['meilleure_serie']
    if cut and (S.get('deroule_score') or {}).get('serie_max'):
        series = S['deroule_score']['serie_max']
        # P3-2602 (sonde 700, lien YouTube en 2 parties) : but du morceau codé plus tard (P2-2040) : « ensuite » seul disait
        # le score codé faux jusqu'à la fin ; le déroulé dit « jusqu'au but de Lille codé P2 0:50 » : mêmes mots ici.
        until = f", jusqu'au {_late_goals_txt(S, cut)}" if cut.get('code_plus_tard') else ''
        serie = (lambda n, base=serie, until=until: base(n) + f" (séries comptées {_gap_at(_UNTIL, cut)} : score codé faux "
                 f"ensuite{until})")
    def _regular(p):
        try:
            return int(p) <= 4
        except (TypeError, ValueError):
            return True
    n_before = len(out)
    ranked = []  # P2-2680 : équipes dont la meilleure période / régularité est dite
    for T in 'AB':
        X = S['equipes'][T]
        # P2-1189 : une prolongation (3 à 5 min) n'est pas comparable à une période de 8 min : « Meilleure période : Prol. 1 »
        # ou « P1, P3 et P4 à égalité » (Prol. sans but) comparaient des durées différentes -> périodes réglementaires seules.
        per = {p: v for p, v in X['buts_periode'].items() if _regular(p)}
        has_ot = len(per) < len(X['buts_periode'])
        reg_note = ' (périodes réglementaires ; prolongations, plus courtes, non comparées)' if has_ot else ''
        if per:
            g = max(per.values())
            best = [p for p, v in sorted(per.items()) if v == g]
            if g and len(best) < len(per):
                which = (f"{period_label(best[0])} ({g} but{'s' if g > 1 else ''})" if len(best) == 1 else
                         f"{', '.join(f'{period_label(p)}' for p in best[:-1])} et {period_label(best[-1])} à égalité ({g} but{'s' if g > 1 else ''} chacune)")
                out.append(f"Meilleure période {de(X['nom'])}{reg_note} : {which} ; {serie(series[T])}.")
                ranked.append(T)
            elif g and len(best) > 1:
                out.append(f"{E(X['nom'])} marque autant dans {each.replace('période', 'période réglementaire') if has_ot else each} ({g} but{'s' if g > 1 else ''}) ; "
                           f"{serie(series[T])}.")
                ranked.append(T)
    # P2-1218 : codage arrêté avant la fin (P3, P4 sans aucune action APRÈS la dernière codée) : « meilleure période » et
    # « marque autant dans chaque période » ne comparent que les périodes codées -> réserve dite juste après.
    tail = [p for p in ((S.get('qualite') or {}).get('periodes_non_codees') or [])
            if p not in set((S.get('deroule_score') or {}).get('periodes_manquantes') or [])]
    if tail and len(out) > n_before:
        lab = ', '.join(period_label(p) for p in tail)
        out.append(f"{'Périodes' if len(tail) > 1 else 'Période'} {lab} sans aucune action codée : meilleure période et "
                   f"régularité ci-dessus ne comparent que les périodes codées (score de {'ces périodes' if len(tail) > 1 else 'cette période'} inconnu"
                   + (f" ; vidéo arrêtée à {period_label(S['fin_video_non_codee']['period'])} "
                      f"{_mmss(S['fin_video_non_codee']['clock'])} : moments filmés non codés jusque-là, suite non filmée"
                      if S.get('fin_video_non_codee') else '') + ").")
    # P2-1500 : vidéo arrêtée (commencée) en cours de période, bornant le codage (P2-1468 / P2-1469) : cette période n'est
    # codée qu'en partie — « meilleure période » / « marque autant dans chaque période » la comparent à des périodes entières.
    cut = [f"{period_label(v['period'])} codée seulement {w} {_mmss(v['clock'])} ({why})"
           for v, w, why in ((S.get('debut_video'), 'à partir de', 'début de période hors du lien' if (S.get('debut_video') or {}).get('hors_lien') else 'début de période non filmé'),
                             (S.get('fin_video'), "jusqu'à", 'vidéo arrêtée, suite non filmée')) if v]
    partial = {v['period'] for v in (S.get('debut_video'), S.get('fin_video')) if v}
    sv = None if S.get('debut_video') else S.get('debut_video_suppose')
    if sv and sv.get('sure'):
        # P3-2083 (sonde 648) : début de période SÛREMENT non filmé (chrono lu à l'ouverture plus court que toute période,
        # P3-1960), durée non réglée : la période n'est pas entière (avant : « comparent une période incomplète à des
        # périodes entières », alors que P1 commence à 1:30) ; « peut-être » non filmé : rien n'est affirmé.
        try:
            cut.insert(0, f"{period_label(sv['period'])} codée seulement à partir de {_mmss(sv['clock'])} (début de période "
                          + ("hors du lien)" if sv.get('hors_lien') else "non filmé)"))
            partial.add(int(sv['period']))
        except (TypeError, ValueError, KeyError):
            pass
    holes = [(g, False) for g in S.get('trous_video_sans_but') or []] + [(g, True) for g in S.get('trous_video_avec_but') or []]

    def _hole_key(item):
        # P3-2684 (sonde 708) : morceaux dans l'ordre du match (avant : sans but puis avec but, « P2 4:30 → fin de P2 ;
        # début de P3 → … ; début de P2 → P2 5:58 ») : temps de jeu du début du morceau ; sans lui, ordre d'origine.
        try:
            return float(item[0].get('debut'))
        except (TypeError, ValueError, AttributeError):
            return float('inf')
    holes.sort(key=_hole_key)
    for g, scored in holes:
        # P2-1523 : morceau absent de la vidéo, aucune action codée dedans (P2-1501 / P2-1522) : période(s) codée(s) en partie
        # P2-1529 : idem pour un morceau où le score a changé (but(s) marqué(s) hors de la vidéo)
        try:
            p, q = int(g['periode']), int(g.get('periode_apres') or g['periode'])
        except (TypeError, ValueError, KeyError):
            continue
        spans = ({q} if g.get('chrono_avant') is None else {p} if g.get('chrono_apres') is None else set(range(p, q + 1)))
        partial |= spans
        if scored:
            n = int(g.get('buts') or 0)
            what = (f"{n} but{'s' if n > 1 else ''} marqué{'s' if n > 1 else ''} pendant ce morceau, selon le tableau"
                    if n else "score changé pendant ce morceau, selon le tableau")
            cut.append(_gap_state_txt(g, what))
        else:
            cut.append(_gap_state_txt(g, "non codé"))
    if cut and len(out) > n_before:
        # P2-1521 : deux fichiers vidéo (Q1 commencée à 1:30, Q2 arrêtée à 6:30) : AUCUNE période codée n'est entière.
        compared = {p for T in 'AB' for p in (S['equipes'][T].get('buts_periode') or {}) if _regular(p)}
        if compared and compared <= partial:
            what = "comparent des périodes toutes incomplètes (aucune période codée n'est entière)"
        elif len(partial) > 1:
            entire = len(compared - partial)
            what = f"comparent des périodes incomplètes à {'une période entière' if entire == 1 else 'des périodes entières'}"
            # P3-2072 (sonde 647) : la seule période « entière » est celle où le codage continue après l'arrêt de la vidéo
            # (P2-1536) : codée jusqu'au bout, mais filmée seulement jusqu'à l'arrêt — pas « entière » sans réserve.
            ov0 = S.get('codage_apres_video') or {}
            try:
                ovp = set(range(int(ov0['period']), int(ov0.get('last_period') or ov0['period']) + 1)) if ov0 else set()
            except (TypeError, ValueError, KeyError):
                ovp = set()
            rest = compared - partial
            if rest and rest <= ovp:
                labs = ', '.join(period_label(p) for p in sorted(rest))
                many = len(rest) > 1
                what = (f"comparent des périodes incomplètes à {labs}, codée{'s' if many else ''} jusqu'au bout mais "
                        f"filmée{'s' if many else ''} seulement jusqu'à {period_label(ov0['period'])} {_mmss(ov0['clock'])}")
        else:
            what = "comparent une période incomplète à des périodes entières"
        joined = ' ; '.join(cut)  # P3-2063 : phrase qui commence par « début de P2 → … » : majuscule
        out.append(joined[:1].upper() + joined[1:] + f" : meilleure période et régularité ci-dessus {what}.")
    # P2-1540 : vidéo arrêtée pendant le temps codé, codage poursuivi au-delà (P2-1536) : les buts codés après l'arrêt de la
    # vidéo comptent dans « meilleure période » / « régularité » sans être filmés -> réserve dite dans les points clés.
    ov = S.get('codage_apres_video')
    if ov and ov.get('buts') and len(out) > n_before:
        n_ov = int(ov['buts'])
        out.append(f"Vidéo arrêtée à {period_label(ov['period'])} {_mmss(ov['clock'])} : {n_ov} but{'s' if n_ov > 1 else ''} "
                   f"codé{'s' if n_ov > 1 else ''} ensuite, non filmé{'s' if n_ov > 1 else ''} (non vérifiable{'s' if n_ov > 1 else ''} "
                   "par la vidéo ni par le tableau de score), compté" + ('s' if n_ov > 1 else '')
                   + " dans la meilleure période et la régularité ci-dessus.")
    # P2-2680 (sonde 708) : but rejeté à l'import (chrono invalide…) : absent de buts_periode -> « Granville marque autant
    # dans chaque période (1 but) » alors qu'un 2e but de Granville, rejeté, n'est pas compté : la limite est dite.
    rej = S.get('buts_rejetes') or {}
    hit = [T for T in ranked if int(rej.get(T) or 0) > 0]
    unknown = int(rej.get('?') or 0) if ranked else 0
    if hit or unknown:
        parts = [f"{E(S['noms'][T])} {int(rej[T])}" for T in hit] + ([f"équipe non reconnue {unknown}"] if unknown else [])
        total = sum(int(rej[T]) for T in hit) + unknown
        out.append(f"{nb(total, 'but rejeté', 'buts rejetés')} au dernier import ({', '.join(parts)}, instant inconnu) "
                   f"{'n’est' if total == 1 else 'ne sont'} pas compté{'' if total == 1 else 's'} dans la meilleure période et la "
                   "régularité ci-dessus — à recoder pour les établir.")
    out.extend(_files_period_goals_notes(S, ranked, _regular))  # P2-2726
    for T in 'AB':
        X = S['equipes'][T]
        pz, c, tr = X.get('passes', {}), X.get('choix_tir', {}), X.get('transitions', {})
        if pz.get('passes'):
            # Passes codées sans passeuse : aucune plaque tournante mesurée -> on ne l'invente pas (« #? », P3-6).
            hub = f", jeu articulé autour de la {_hash(pz['plaque_tournante'])}{E(pz['plaque_tournante'])}" if pz.get('plaque_tournante') else ''
            out.append(f"{E(X['nom'])} : {pz['reussies']}/{pz['passes']} passes réussies ({p0(pz['pct'])}){hub}.")
        if not shots_ok[T]:
            pass  # P1-253 : buts seuls codés pour cette équipe -> ni finition ni part de « tirs » (ce sont des buts)
        elif c.get('tirs_localises', 0) >= 5 and c.get('buts_attendus_match') is not None:
            d = c['buts'] - c['buts_attendus_match']
            low = (f"{p0(c['part_tirs_faible_rendement'])} des tirs pris de +8 m ou des ailes à 5-8 m (zones "
                   "habituellement moins rentables, penalties exclus).")
            if c.get('tirs_localises_adverses', 5) >= 5 and all(shots_ok.values()):
                # P1-172 : référence = réussite des deux équipes réunies sur ce match (écarts en partie compensés).
                out.append(f"Finition {de(X['nom'])} : {signed1(d)} {'but' if abs(round(float(d), 1)) < 2 else 'buts'} par rapport à la réussite des deux "
                           "équipes réunies dans les mêmes zones sur ce match (référence interne : l'avance de l'une est en "
                           f"partie le retard de l'autre) ; {low}")
            else:
                # P1-172 : moins de 5 tirs adverses localisés -> la référence serait la réussite de l'équipe elle-même.
                out.append(f"Choix de tir {de(X['nom'])} : {low}")
            # P1-171 : avant, « zones à faible rendement » affirmé comme un fait du match, parfois à côté de « zone la
            # plus rentable : 5-8 m aile » dans les mêmes points clés : c'est une référence générale, dite comme telle.
        if tr.get('possessions_adverses_apres_perte'):
            gap = tr.get('pertes_sans_possession_adverse_codee') or 0
            gap_txt = (f" ({gap} autre{'s' if gap > 1 else ''} perte{'s' if gap > 1 else ''} suivie{'s' if gap > 1 else ''} "
                       f"d'une nouvelle possession {de(X['nom'])} sans possession adverse codée entre les deux : "
                       "non comptée" + ("s" if gap > 1 else "") + ")") if gap else ""
            out.append(f"Après une perte {de(X['nom'])}, l'adversaire marque sur {tr['buts_encaisses_apres_perte']}/{tr['possessions_adverses_apres_perte']} possessions : indicateur du repli défensif{gap_txt}.")
    if spatial:
        for T in 'AB':
            s = spatial.get(T)
            if s and s.get('sup_num_6m') is not None:
                # P1-93 : aucune adversaire suivie = marquage non mesuré (None), jamais « 0 % de joueuses libres ».
                free = (f" ; joueuses à plus de 2 m d'une adversaire : {p0(100 * s['libres_2m'])}"
                        if s.get('libres_2m') is not None else '')
                out.append(f"{E(S['noms'][T])} est en surnombre dans la zone des 6 m adverse {p0(100*s['sup_num_6m'])} du temps suivi"
                           f"{free}.")
    return out



def signed1(d):
    """P3-16 : écart signé à une décimale ; « ±0.0 » au lieu de « -0.0 » / « +0.0 » quand l'écart arrondi est nul."""
    r = round(float(d), 1)
    return '±0,0' if r == 0 else f'{r:+.1f}'.replace('.', ',')


def _capped_situation_goals_note(A, B):
    """Buts en supériorité / contre-attaque lus sur des possessions « but » mais écartés des tableaux par situation
    (plafond P1-154 : jamais plus que les tirs « but » de la période). Lacune passage 73 : « 2 contre-attaques, 0 but »
    s'affichait sans dire pourquoi."""
    labels = (('superiorite', 'en supériorité'), ('contre_attaque', 'en contre-attaque'))
    parts = []
    for X in (A, B):
        c = X.get('buts_situation_hors_score') or {}
        items = [f'{c[k]} {lab}' for k, lab in labels if c.get(k)]
        if items:
            parts.append(f'{X["nom"]} : {" et ".join(items)}')
    if not parts:
        return ''
    return (' Ces buts de possession ne sont pas comptés dans les tableaux par situation, plafonnés aux tirs « but » '
            'codés (' + E(' ; '.join(parts)) + ').')

def _duree_min(sec):
    """« 8 min », « 7 min 30 s » : durée d'une période écrite en clair."""
    sec = int(round(sec))
    m, s = divmod(sec, 60)
    return f'{m} min' + (f' {s:02d} s' if s else '')


def periods_note(events=None, period_s=None, overtime_s=None, assumed=False):
    """Durée des périodes réellement réglée pour le match (jeunes 4 x 7 / 4 x 6, prolongations) : avant, la méthode
    affichait toujours « Périodes de 8 min », faux pour un match de jeunes ou une prolongation de 3 min."""
    from analytics.events import PERIOD_S
    reg = period_s or PERIOD_S
    note = f'Périodes de {_duree_min(reg)}'
    if assumed:  # P3-2623 : durée non réglée (ou 8:00 par défaut non confirmé par le tableau lu) : supposée, pas mesurée
        note += (" (durée supposée : non réglée pour ce match, ou réglage par défaut non confirmé par le tableau lu — "
                 "la régler dans « Coder le match » si elle diffère)")
    if any(_int_period(e.get('periode')) >= 5 for e in (events or [])):
        note += f' ; prolongations de {_duree_min(overtime_s or reg)}'
    return note + '.'


def _int_period(p):
    try:
        return int(p)
    except (TypeError, ValueError):
        return 0


def shots_rejected_notes(S, rows, rejected):
    """P1-716 (b) : [(équipe, phrase)] pour chaque équipe dont des tirs NON marqués ont été rejetés au dernier import
    (issue ambiguë : « raté » = arrêté ou hors cadre ?) alors que sa réussite au tir est affichée. Ces tirs manquent au
    nombre de tirs : la réussite affichée (si l'équipe a marqué) est SURESTIMÉE (mesuré : 7/12 affiché 70 % au lieu de 7/12 = 58 %). La
    réussite en les comptant est exacte (ce sont des tirs non marqués) ; cadrage et arrêts restent inconnus pour eux."""
    if not isinstance(rejected, dict):
        return []
    shown = {'A': False, 'B': False}
    for label, a, b, _ in rows:
        if label == 'Réussite au tir %':
            shown = {'A': a is not None, 'B': b is not None}
    out = []
    for T in ('A', 'B'):
        try:
            n = int(rejected.get(T) or 0)
        except (TypeError, ValueError):
            continue
        X = S['equipes'][T]
        if n <= 0 or not shown[T] or not X.get('tirs') or not X.get('buts'):
            continue  # sans but, la réussite reste 0 % : rien de surestimé (les tirs rejetés restent dits au bandeau)
        goals, shots = int(X['buts']), int(X['tirs'])
        out.append((T, f'Réussite au tir de {E(X["nom"])} surestimée : {nb(n, "tir non marqué rejeté", "tirs non marqués rejetés")} '
                       f'au dernier import (issue ambiguë, à recoder : arret, hors_cadre, contre, poteau) '
                       f'{"n’est" if n == 1 else "ne sont"} pas compté{"" if n == 1 else "s"}. En '
                       f'{"le" if n == 1 else "les"} comptant : {goals}/{shots + n} = {p0(100 * goals / (shots + n))} '
                       f'(affiché : {goals}/{shots} = {p0(X["pct_tir"])}).'))
    return out


def on_target_rejected_notes(S, rows, rejected):
    """P2-1503 : un tir non marqué rejeté (issue ambiguë « raté » : arrêté ou hors cadre ?) manque aussi au cadrage de
    l'équipe qui tire et aux arrêts de la gardienne ADVERSE : « Arrêts % 0 % » / « Tirs cadrés % 100 % » étaient affichés
    sans réserve (seule la réussite au tir était dite surestimée). Phrases avec l'intervalle exact (tous arrêtés / tous
    hors cadre) ; rien quand ni le cadrage ni les arrêts adverses ne sont affichés."""
    if not isinstance(rejected, dict):
        return []
    shown = {}
    for label, a, b, _ in rows:
        if label in ('Tirs cadrés %', 'Arrêts %'):
            shown[label] = {'A': a is not None, 'B': b is not None}
    out = []
    for T in ('A', 'B'):
        try:
            n = int(rejected.get(T) or 0)
        except (TypeError, ValueError):
            continue
        if n <= 0:
            continue
        O = 'B' if T == 'A' else 'A'
        X, Y = S['equipes'][T], S['equipes'][O]
        parts = []
        if shown.get('Tirs cadrés %', {}).get(T) and X.get('tirs') and X.get('cadres') is not None:
            c, t = int(X['cadres']), int(X['tirs'])
            parts.append(f'cadrage de {E(X["nom"])} entre {c}/{t + n} = {p0(100 * c / (t + n))} (tous hors cadre) et '
                         f'{c + n}/{t + n} = {p0(100 * (c + n) / (t + n))} (tous arrêtés), affiché {p0(X["pct_cadre"])}')
        if (shown.get('Arrêts %', {}).get(O) and Y.get('pct_arrets') is not None and Y.get('arrets') is not None
                and X.get('cadres')):
            sv, faced = int(Y['arrets']), int(X['cadres'])  # tirs cadrés reçus = tirs cadrés de l'équipe qui tire
            if faced:
                parts.append(f'arrêts de la gardienne de {E(Y["nom"])} entre {sv}/{faced} = {p0(100 * sv / faced)} '
                             f'(tous hors cadre) et {sv + n}/{faced + n} = {p0(100 * (sv + n) / (faced + n))} '
                             f'(tous arrêtés), affiché {p0(Y["pct_arrets"])}')
        if parts:
            out.append((T, f'{nb(n, "tir non marqué", "tirs non marqués")} de {E(X["nom"])} '
                           f'{"rejeté" if n == 1 else "rejetés"} au dernier import (arrêté{"" if n == 1 else "s"} ou hors cadre ?) '
                           f'{"manque" if n == 1 else "manquent"} aussi au ' + ' ; '.join(parts) + '.'))
    return out


def rejected_caps_note(S, caps):
    """P1-716 (c) : tireuses dont un tir non marqué a été rejeté à l'import (issue ambiguë) : leurs tirs et leur %
    individuels sont calculés sans ce tir, donc leur réussite est surestimée. Dit au-dessus du tableau des joueuses."""
    if not isinstance(caps, dict):
        return ''
    parts = []
    for T in ('A', 'B'):
        lst = caps.get(T)
        if isinstance(lst, list) and lst:
            counts = {}
            for c in lst[:14]:
                counts[str(c)] = counts.get(str(c), 0) + 1
            parts.append(f'{E(S["equipes"][T]["nom"])} : ' + ', '.join(
                f'n°{E(c)}' + (f' ({n} tirs)' if n > 1 else '') for c, n in counts.items()))
    if not parts:
        return ''
    return ('<p class="warn" id="rejectedShotsPlayers">Tirs non marqués rejetés au dernier import (issue ambiguë, non '
            'comptés) : ' + ' ; '.join(parts) + '. Tirs et % de ces joueuses calculés sans eux : réussite '
            'individuelle surestimée tant qu\'ils ne sont pas recodés.</p>')


def build(S, *, title='Rapport de match', meta=None, spatial=None, physics=None, heat=None, pool=None, tracking_quality=None, banner=None, events=None, coverage=None, snaps=None,
          period_s=None, overtime_s=None):
    pool = pool or Pool()
    A, B = S['equipes']['A'], S['equipes']['B']
    meta = meta or {}
    secs = []
    nav = [('cles', 'Points clés'), ('couverture', 'Couverture'), ('comparatif', 'Comparatif'), ('score', 'Score'),
           ('periodes', 'Par période'), ('tirs', 'Tirs'), ('situations', 'Supériorité / infériorité'), ('possessions', 'Possessions'),
           ('passes', 'Passes & réseau'), ('defense', 'Défense & gardiennes'), ('joueuses', 'Joueuses')]
    if spatial:
        nav.append(('spatial', 'Occupation & physique'))
    if snaps:
        nav.append(('tir3d', 'Tirs en 3D'))
    annotated = annotated_actions(S, events, meta.get('video_link'), meta.get('video_parts'), meta.get('lectures_tableau'))
    if annotated:
        nav.append(('annotees', 'Actions annotées'))
    nav.append(('qualite', 'Qualité des données'))

    ins = insights(S, spatial)
    secs.append(f'<section id="cles"><h2>Points clés</h2><p class="sub">Générés automatiquement à partir des données ; à valider par le staff.</p>'
                f'<ul class="insights">{"".join(f"<li>{i}</li>" for i in ins) or "<li>Pas assez de données codées.</li>"}</ul></section>')
    if coverage:
        badge = {'Mesuré': ('var(--good)', '●'), 'Partiel': ('#d28e05', '◐'), 'Non mesuré': ('var(--text2)', '○')}
        # P1-1215 : codage arrêté avant la fin (en-tête « Score partiel ») : « Buts et score ● Mesuré » laissait croire au score
        # du match entier. Statut inchangé (mesuré sur les périodes codées), précisé au-dessus du tableau.
        from analytics.events import missing_regular_periods
        cov_gaps = missing_regular_periods(events or [])
        cov_gap = ('<p class="warn" id="couverturePeriodes">' + E(
            ('Périodes ' if len(cov_gaps) > 1 else 'Période ') + ', '.join(period_label(p) for p in cov_gaps)
            + ' sans aucune action codée'
            + ' : « Mesuré » et « Partiel » ne valent que pour les périodes codées (statistiques du match partielles, '
            'rien n\'est complété).') + '</p>') if cov_gaps else ''
        secs.append('<section id="couverture"><h2>Couverture des 12 familles statistiques</h2>'
                    '<p class="sub">Une valeur non mesurée n\'est jamais remplacée par zéro. Colonne de droite : ce qu\'il faut coder ou mesurer pour la compléter.</p>'
                    + cov_gap +
                    '<table><thead><tr><th>Famille</th><th style="text-align:left">Statut</th><th style="text-align:left">Données nécessaires</th></tr></thead><tbody>'
                    + ''.join(f'<tr><td>{E(r["famille"])}</td><td style="text-align:left;color:{badge[r["statut"]][0]}">{badge[r["statut"]][1]} {r["statut"]}</td>'
                              f'<td style="text-align:left;white-space:normal">{E(r["prerequis"])}</td></tr>' for r in coverage) + '</tbody></table></section>')

    rows = [('Buts', A['buts'], B['buts'], None), ('Tirs', A['tirs'], B['tirs'], None),
            ('Réussite au tir %', A['pct_tir'], B['pct_tir'], p0),
            ('Tirs cadrés %', A['pct_cadre'], B['pct_cadre'], p0),
            ('Possessions', A['possessions'], B['possessions'], None),
            ('Buts / possession', A['buts_par_possession'], B['buts_par_possession'], lambda v: dec(v, 2)),
            ('Exclusions obtenues', A['exclusions_obtenues'], B['exclusions_obtenues'], None),
            ('Supériorité %', A['sup_pct'], B['sup_pct'], p0),
            ('Contre-attaques', A['contre_attaques'], B['contre_attaques'], None),
            ('Interceptions', A['interceptions'], B['interceptions'], None),
            ('Pertes de balle', A['pertes'], B['pertes'], None), ('Contres', A['contres'], B['contres'], None),
            ('Arrêts gardienne', A['arrets'], B['arrets'], None), ('Arrêts %', A['pct_arrets'], B['pct_arrets'], p0),
            ('Sprints gagnés', A['sprints'], B['sprints'], None)]
    if A.get('fins_30s') or B.get('fins_30s'):
        # P2-209 : fins des 30 s comptées à part (non incluses dans « Pertes de balle »), affichées pour ne pas les perdre.
        i = next(k for k, r in enumerate(rows) if r[0] == 'Pertes de balle') + 1
        rows.insert(i, (f'Fins des {possession_s(S)} s (hors pertes)', A.get('fins_30s', 0), B.get('fins_30s', 0), None))
    if A.get('pertes_30s') or B.get('pertes_30s'):
        # P2-661 : part des pertes codées comme dépassement des 30 s (lignes « perte » de raison fin_30s), déjà comprise
        # dans « Pertes de balle » ; « – » pour une équipe sans aucune ligne « perte » (rien de mesuré).
        i = next(k for k, r in enumerate(rows) if r[0] == 'Pertes de balle') + 1
        rows.insert(i, (f'dont dépassements des {possession_s(S)} s', A.get('pertes_30s', 0) if A.get('pertes_lignes') else None,
                        B.get('pertes_30s', 0) if B.get('pertes_lignes') else None, None))
    # Une ligne dont le type d'événement n'est jamais codé dans le match affiche « – (non codé) », jamais 0 – 0.
    coded = set(S.get('types_codes') or [])

    def nc(value, *types):
        """Valeur, ou « – » (non codé) quand aucun de ces types n'est codé dans le match."""
        if 'contre' in types and S.get('contres_mesures'):
            return value  # contres mesurés aussi par les tirs d'issue « contre » (P1-46, P2-60 : actions défensives)
        if types == ('exclusion',) and S.get('exclusions_mesurees'):
            return value  # exclusions d'équipe mesurées aussi par les possessions « exclusion_obtenue » (P1-181)
        if types == ('penalty_concede',) and S.get('penalties_mesures'):
            return value  # penalties mesurés aussi par les tirs de penalty codés (P1-72, P1-81)
        return value if S.get('types_codes') is None or set(types) & coded else '–'
    sit_known = S.get('situations_codees') is not False
    shots_known = S.get('tirs_manques_mesures') is not False
    # P1-251 : par équipe (feuille de buteuses d'une seule équipe) ; arrêts de T = tirs adverses mesurés.
    shots_t = {T: shots_measured(S, T) for T in ('A', 'B')}
    # P1-244 : aucun tir codé (feuille de fautes seule…) : buts et score inconnus, jamais « 0 – 0 ».
    goals_known = S.get('types_codes') is None or 'tir' in S['types_codes']
    # P1-310 : aucun tir codé -> arrêts inconnus aussi (avant : « Arrêts 0/0 » par période sur une feuille de fautes).
    saves_t = {T: goals_known and shots_t[other(T)] for T in ('A', 'B')}
    # P1-245 : équipe sans aucune action codée : ses buts / tirs / fautes inconnus (score, surnombres, arrêts adverses).
    uncoded = list(S.get('equipes_non_codees') or [])

    one_side = S.get('inconnus_un_cote') or {}
    fouls_only = set(S.get('equipes_non_codees_fautes') or [])

    def fouls_kept(team, label):
        """P2-210 : équipe « non codée » dont les fautes commises le sont (codage de l'autre équipe) : ses exclusions /
        penalties concédés restent affichés (mesurés), le reste de sa colonne reste « – »."""
        return team in fouls_only and label in ('Exclusions commises', 'Penalties concédés')

    def excl_obtained_known(team):
        """P1-303 : exclusions obtenues d'une équipe codée dont l'adversaire « non codé » a ses fautes codées : mesurées."""
        return team not in uncoded and other(team) in fouls_only

    def side_nc(value, team, t):
        """P1-300 : « – » aussi quand ce type n'est codé que pour l'autre équipe (duels, relances)."""
        return '–' if team in (one_side.get(t) or []) else nc(value, t)

    def defense_sum(value, team=None):
        """P1-160 : somme interceptions + contres + duels gagnés ; quand une partie seulement est codée, la somme est
        marquée partielle (avant, « 7 » avec interceptions et duels non codés se lisait comme le total complet)."""
        parts = (('interceptions', 'interception'), ('contres', 'contre'), ('duels', 'duel'))
        missing = [label for label, t in parts if nc(1, t) == '–' or (t == 'duel' and team in (one_side.get(t) or []))]
        if len(missing) == len(parts):
            return '–'
        return f"{value} (hors {', '.join(missing)} : non codé{'s' if len(missing) > 1 else ''})" if missing else value

    def snc(value, sup_team=None):
        """Valeur de supériorité / infériorité, ou « – » quand aucune situation ni exclusion n'est codée (P1-41), ou
        quand une équipe n'a aucune action codée (P1-245 : ses fautes et ses buts font les surnombres des deux équipes).
        P2-211 : ``sup_team`` = supériorité de cette équipe codée, dont l'adversaire a ses fautes codées (P1-303) : mesurée."""
        return value if sit_known and (not uncoded or (sup_team and excl_obtained_known(sup_team))) else '–'
    if not sit_known:
        rows = [('Supériorité % (non codé)', None, None, f) if l == 'Supériorité %' else (l, a, b, f) for l, a, b, f in rows]
    # P1-242 : aucun tir / possession codé en supériorité ou infériorité, mais un but suit de près une exclusion
    # adverse : buts en supériorité de cette équipe (et buts encaissés en infériorité par l'adversaire) inconnus.
    sup_unknown = {T: bool(sit_known and S['equipes'][T].get('sup_buts_inconnus')) for T in ('A', 'B')}
    if any(sup_unknown.values()):
        rows = [('Supériorité % (buts non codés)', None if sup_unknown['A'] else a, None if sup_unknown['B'] else b, f)
                if l == 'Supériorité %' else (l, a, b, f) for l, a, b, f in rows]

    def sup_cell(unknown, goals, opps, pct_value=None, label='buts non codés', floor=False, brutality=False, sup_team=None):
        """« buts/occasions[ · %] », ou « –/occasions · buts non codés » quand les buts en surnombre sont inconnus.
        P1-259 : ``floor`` = occasions relevées au nombre de buts (exclusions non codées) -> « 2/≥2 · % non mesuré »."""
        if unknown:
            # P1-335 : occasions non relevées non plus (plancher nul : exclusions non codées) -> « –/– », pas « –/0 ».
            return snc(f"–/{'–' if floor and not opps else opps}" + ('' if pct_value is False else f" · {label}"), sup_team)
        if floor and not opps:
            # P1-314 : aucune exclusion ni possession 6c5 codée : occasions non relevées, jamais « 0/0 ».
            return snc(f"{goals}/–" + ('' if pct_value is False else " · occasions non mesurées (exclusions non codées)"), sup_team)
        if floor:
            # P1-272 : ``brutality`` = plancher expliqué par une brutalité (plusieurs buts pour une exclusion codée).
            why = 'brutalité : 4 min de surnombre' if brutality else 'exclusions non codées'
            return snc(f"{goals}/≥{opps}" + ('' if pct_value is False else f" · % non mesuré ({why})"), sup_team)
        return snc(f"{goals}/{opps}" + ('' if pct_value is False else f" · {p0(pct_value)}"), sup_team)
    # P1-45 : contre-attaques non mesurées quand aucune possession ne porte de situation (ancien snapshot : inchangé).
    ca_known = S.get('contre_attaques_codees') is not False or S.get('types_codes') is None

    def cnc(value):
        return value if ca_known else '–'

    def ca_goals_nc(value):
        # P1-210 : buts en contre-attaque mesurés aussi par les tirs codés « contre_attaque » (sans possession codée).
        if S.get('buts_contre_attaque_mesures'):
            return value
        return cnc(nc(value, 'possession'))

    def ca_ratio(X):
        # P1-346 : possessions sans situation codée -> minimum, pas un total mesuré.
        return '%s/%s%s' % (X['transitions']['contre_attaques_buts'], X['transitions']['contre_attaques'],
                            ' (minimum)' if X.get('contre_attaques_possessions_non_codees') else '')
    if not ca_known:
        rows = [('Contre-attaques (non codé)', None, None, f) if l == 'Contre-attaques' else (l, a, b, f) for l, a, b, f in rows]
    elif A.get('contre_attaques_possessions_non_codees') or B.get('contre_attaques_possessions_non_codees'):
        # P1-346 : possessions sans situation codée (fichier qui n'en code pas) -> minimum.
        rows = [('Contre-attaques (minimum : possessions sans situation)', a, b, f) if l == 'Contre-attaques'
                 else (l, a, b, f) for l, a, b, f in rows]
    # P1-243 : seuls des buts codés (aucun tir manqué) : tirs, réussite, cadrage et arrêts non mesurés.
    if not goals_known:
        rows = [('Buts (non codé)', None, None, f) if l == 'Buts' else (l, a, b, f) for l, a, b, f in rows]
    if not shots_known:
        rows = [(f'{l} (buts seuls codés)', None, None, f) if l in SHOTS_ONLY_ROWS else (l, a, b, f) for l, a, b, f in rows]
    elif not all(shots_t.values()):
        known = lambda T, l: saves_t[T] if l.startswith('Arrêts') else shots_t[T]
        rows = [(f'{l} (buts seuls codés pour une équipe)', a if known('A', l) else None, b if known('B', l) else None, f)
                if l in SHOTS_ONLY_ROWS and not (known('A', l) and known('B', l)) else (l, a, b, f) for l, a, b, f in rows]
    if S.get('types_codes') is not None:
        needs = {'Tirs': {'tir'}, 'Possessions': {'possession'}, 'Exclusions obtenues': {'exclusion'}, 'Contre-attaques': {'possession'},
                 'Interceptions': {'interception'}, 'Pertes de balle': {'perte', 'possession'}, 'Contres': {'contre'},
                 'Arrêts gardienne': {'tir'}, 'Sprints gagnés': {'sprint'}}
        if S.get('contres_mesures'):
            needs.pop('Contres')
        if S.get('exclusions_mesurees'):
            needs.pop('Exclusions obtenues')
        rows = [(f'{l} (non codé)', None, None, f) if l in needs and not needs[l] & coded else (l, a, b, f)
                for l, a, b, f in rows]
    poss_unknown = set(S.get('possessions_inconnues') or [])
    if poss_unknown:  # P1-298 : possessions d'une seule équipe codées -> « – » chez l'autre, jamais 0
        # Pertes aussi quand l'équipe n'a aucune ligne « perte » : ses pertes ne pouvaient venir que des possessions.
        loss_rows = set(S.get('pertes_inconnues') or [])
        unknown_rows = lambda T, l: T in poss_unknown and (l.split(' (')[0] in ('Possessions', 'Buts / possession', f'Fins des {possession_s(S)} s')
                                                         or (T in loss_rows and l.split(' (')[0] == 'Pertes de balle'))
        rows = [(l, None if unknown_rows('A', l) else a, None if unknown_rows('B', l) else b, f) for l, a, b, f in rows]
    excl_unknown = set(S.get('exclusions_un_seul_cote') or {})
    if excl_unknown:  # P1-335 : exclusions obtenues = exclusions commises par l'adversaire, non codées -> « – », pas 0
        rows = [(l, None if other('A') in excl_unknown and l.split(' (')[0] == 'Exclusions obtenues' else a,
                 None if other('B') in excl_unknown and l.split(' (')[0] == 'Exclusions obtenues' else b, f)
                for l, a, b, f in rows]
    loss_only = set(S.get('pertes_inconnues') or []) - poss_unknown
    if loss_only:  # P1-306 : lignes « perte » d'une seule équipe, aucune possession codée pour l'autre -> « – », pas 0
        rows = [(l, None if 'A' in loss_only and l.split(' (')[0] == 'Pertes de balle' else a,
                 None if 'B' in loss_only and l.split(' (')[0] == 'Pertes de balle' else b, f) for l, a, b, f in rows]
    if uncoded:
        # P1-245 : colonne de l'équipe non codée vide ; chez l'autre, ce qui dépend des actions adverses aussi.
        dep = ('Exclusions obtenues', 'Supériorité %', 'Arrêts gardienne', 'Arrêts %')
        # P1-303 : exclusions obtenues de l'équipe codée = fautes commises de l'adversaire, codées (P1-301 / P2-210).
        # P2-211 : idem pour sa supériorité (occasions = ces exclusions, buts = ses tirs codés en supériorité).
        hide = lambda T, l: T in uncoded or (l.split(' (')[0] in dep and not (l.split(' (')[0] in ('Exclusions obtenues', 'Supériorité %')
                                                                             and excl_obtained_known(T)))
        rows = [(l, None if hide('A', l) else a, None if hide('B', l) else b, f) for l, a, b, f in rows]
    rejected_notes = shots_rejected_notes(S, rows, meta.get('tirs_non_marques_rejetes'))
    on_target_notes = on_target_rejected_notes(S, rows, meta.get('tirs_non_marques_rejetes'))
    if on_target_notes:  # P2-1503 : cadrage de l'équipe qui tire, arrêts de la gardienne adverse
        rows = [(l + ' (sans les tirs rejetés)', a, b, f) if l in ('Tirs cadrés %', 'Arrêts %') else (l, a, b, f)
                for l, a, b, f in rows]
    if rejected_notes:
        # P1-716 (b) : tirs non marqués rejetés à l'import (issue ambiguë) : réussite au tir SURESTIMÉE, dit sur place.
        rows = [(l + ' (surestimée : tirs rejetés)', a, b, f) if l == 'Réussite au tir %' else
                (l + ' (sans les tirs rejetés)', a, b, f) if l == 'Tirs' else (l, a, b, f) for l, a, b, f in rows]
        idx = next(i for i, s in enumerate(secs) if s.startswith('<section id="cles">'))
        secs[idx] = secs[idx].replace('<ul class="insights">', '<ul class="insights">' + ''.join(
            f'<li class="rejectedShotsPoint">{n}</li>' for _, n in rejected_notes), 1)
    secs.append('<section id="comparatif"><h2>Comparatif des équipes</h2>'
                f'<div class="legend"><span><span class="chip" style="background:var(--A)"></span>{E(A["nom"])}</span>'
                f'<span><span class="chip" style="background:var(--B)"></span>{E(B["nom"])}</span></div>'
                + ''.join(cmp_row(l, a, b, f or g) for l, a, b, f in rows)
                + ''.join(f'<p class="sub rejectedShotsNote">{n}</p>' for _, n in rejected_notes)
                + ''.join(f'<p class="sub rejectedOnTargetNote">{n}</p>' for _, n in on_target_notes)
                + ''.join(f'<p class="sub bppIncoherent">Buts / possession non affiché pour {E(X["nom"])} : '
                          f'{nb(X["buts_par_possession_incoherent"][0], "but")} dans les périodes à possessions codées pour '
                          f'{nb(X["buts_par_possession_incoherent"][1], "possession")} pouvant finir par un but (les autres '
                          'finissent par une perte, un tir raté, le temps de possession écoulé ou la fin de période) : possessions incomplètement codées.</p>'
                          for X in (A, B) if X.get('buts_par_possession_incoherent'))
                + '</section>')

    # P1-134 : période absente entre deux périodes codées = colonne « non codée » (« – »), pas une colonne manquante.
    gaps = set((S.get('deroule_score') or {}).get('periodes_manquantes') or [])
    cols = sorted(set(S['periodes']) | gaps)
    per = ''.join(f'<th>{period_label(p)}</th>' if p not in gaps else f'<th title="Période non codée">{period_label(p)} (non codée)</th>' for p in cols)
    tr = lambda X: f'<tr><td>{E(X["nom"])}</td>' + ''.join(f'<td>{X["buts_periode"].get(p, 0)}</td>' if p not in gaps else '<td>–</td>' for p in cols) + f'<td><b>{X["buts"]}</b></td></tr>'
    if uncoded:
        secs.append('<section id="score"><h2>Évolution du score</h2><p class="sub" id="scoreNonCode">'
                    + E(' et '.join(S['noms'][T] for T in uncoded)) + ' : aucune action codée, buts inconnus — score et '
                    'déroulé (temps en tête, séries) non mesurés. Buts codés : '
                    + ' · '.join(f'{E(X["nom"])} {X["buts"]}' for T, X in (('A', A), ('B', B)) if T not in uncoded)
                    + '.</p></section>')
    elif goals_known:
        secs.append(f'<section id="score"><h2>Évolution du score</h2><p class="sub">Survoler un point pour la buteuse et la situation.</p>'
                    f'{score_timeline_svg(S)}{score_flow_html(S)}<table><thead><tr><th>Équipe</th>{per}<th>Total</th></tr></thead><tbody>{tr(A)}{tr(B)}</tbody></table>'
                    f'{goals_table(S, meta.get("video_link"), meta.get("video_parts"), meta.get("lectures_tableau"))}</section>')
    elif meta.get('score_feuille'):  # P2-972 : le score est dans l'en-tête : ne pas écrire ici qu'il est « non mesuré »
        secs.append(f'<section id="score"><h2>Évolution du score</h2><p class="sub" id="scoreNonCode">Score final {E(S["noms"]["A"])} {E(meta["score_feuille"])} '
                    f'{E(S["noms"]["B"])}, d\'après ' + {"tableau d'équipes": "le tableau d'équipes importé", "feuille de totaux et tableau d'équipes": "la feuille de totaux et le tableau d'équipes importés (pour chaque équipe, le fichier qui compte le plus de buts)"}.get(meta.get("score_feuille_source") or "", "la feuille importée") + '. Déroulé du score (temps en tête, séries, égalisations) non mesuré : la feuille ne donne '
                    'pas l\'instant de chaque but. Importer un journal des buts avec le quart et le chrono, ou coder les buts, pour l\'obtenir.</p>'
                    + (f'<p class="sub warn" id="scoreFeuilleDoute">{E(meta["score_feuille_doute"])}</p>' if meta.get('score_feuille_doute') else '')
                    + '</section>')  # P1-2421
    elif meta.get('buts_feuille'):  # P2-972 : feuille de totaux d'une seule équipe : ses buts SONT importés, seul le score manque
        secs.append(f'<section id="score"><h2>Évolution du score</h2><p class="sub" id="scoreNonCode">{E(meta["buts_feuille"])}</p></section>')
    else:
        secs.append('<section id="score"><h2>Évolution du score</h2><p class="sub" id="scoreNonCode">Aucun tir codé dans ce '
                    'match : buts et score non mesurés (« – », pas 0 – 0). Importer aussi la feuille des tirs / buts, ou coder '
                    'les tirs, pour les obtenir.</p></section>')

    def saves_cell(r, T):
        return f'{r.get("arrets", 0)}/{r.get("cadres_adverses", 0)}' if saves_t[T] and not uncoded else '–'  # P1-243, P1-245, P1-251

    def per_table(T, X):
        pp = X['par_periode']
        return ('<table><thead><tr><th>Période</th><th>Buts</th><th>Encaissés</th><th>Tirs</th><th>%</th><th>Possessions</th>'
                '<th>Excl. obtenues</th><th title="Buts en supériorité / occasions (possessions 6c5 codées, sinon exclusions adverses)">Sup.</th><th>Pertes</th>'
                '<th title="Arrêts de la gardienne / tirs cadrés adverses de la période">Arrêts</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{period_label(p)}</td><td>{r["buts"] if goals_known else "–"}</td><td>{r["encaisses"] if goals_known and not uncoded else "–"}</td><td>{r["tirs"] if shots_t[T] and goals_known else "–"}</td><td>{p0(r["pct"]) if shots_t[T] else "–"}</td>'
                          f'<td>{nc(r["possessions"], "possession") if T not in poss_unknown else "–"}</td><td>{nc(r["exclusions_obtenues"], "exclusion") if (not uncoded or excl_obtained_known(T)) and other(T) not in excl_unknown else "–"}</td>'
                          f'<td>{sup_cell(X.get("sup_buts_inconnus"), r["sup_buts"], r["sup_occasions"], False, floor=r.get("sup_occasions_plancher"), sup_team=T)}</td>'
                          f'<td>{nc(r["pertes"], "perte", "possession") if T not in (S.get("pertes_inconnues") or []) else "–"}</td>'
                          f'<td>{saves_cell(r, T)}</td></tr>'
                          if (r := pp.get(p)) is not None else
                          f'<tr class="nonCodee"><td>{period_label(p)}</td><td colspan="9">non codée (aucun événement)</td></tr>'
                          for p in sorted(set(pp) | gaps))
                + '</tbody></table>' + ('' if (S.get('types_codes') is None or {'possession', 'exclusion', 'perte'} <= coded) and sit_known
                                        else '<p class="sub">« – » : type d\'action non codé dans ce match (non mesuré, pas zéro).</p>'))
    secs.append('<section id="periodes"><h2>Dynamique par période</h2><div class="grid2">'
                + ''.join(f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])}</h3>'
                          # P2-302 : aucun événement codé du tout -> pas de ligne « P1 » de tirets inventée.
                          f'{per_table(T, X) if T not in uncoded and S.get("types_codes") != [] else "<p class=sub>Aucune action codée (non mesuré).</p>"}</div>'
                          for T, X in (('A', A), ('B', B)))
                + '</div></section>')

    shots = [e for e in (events or []) if e['type'] == 'tir']
    def zone_table(T, X):
        # P1-255 : buts seuls codés pour l'équipe (P1-243 / P1-251) -> « n/– » et « – », pas « 3/3 · 100 % ».
        if not shots_t[T]:
            body = ''.join(f'<tr><td>{z}</td><td>{X["par_zone"][z]["buts"]}/–</td><td>–</td></tr>'
                           for z in SHOT_ZONES if z in X['par_zone'])
        else:
            body = ''.join(f'<tr><td>{z}</td><td>{X["par_zone"][z]["buts"]}/{X["par_zone"][z]["tirs"]}</td><td>{p0(X["par_zone"][z]["pct"])}{" <span class=sub>(n faible)</span>" if X["par_zone"][z]["tirs"] < 4 else ""}</td></tr>'
                           for z in SHOT_ZONES if z in X['par_zone'])
        return f'<table><thead><tr><th>Zone</th><th>Buts/tirs</th><th>%</th></tr></thead><tbody>{body or "<tr><td colspan=3>Tirs non localisés</td></tr>"}</tbody></table>' + ('<p class="sub">Penalties exclus des zones (comptés dans « par situation »).</p>' if body and X.get('par_situation', {}).get('penalty') else '')
    def coded_zone_table(T):
        # P2-231 : zone de tir ÉCRITE dans le fichier importé (« Centre », « Aile gauche », « Zone 4 ») : comptée telle
        # quelle, jamais convertie en position (le découpage dépend de l'outil de codage). Penalties et tirs au but exclus.
        from analytics.events import SHOOTOUT
        rows = {}
        for e in shots:
            if e['equipe'] != T or not e.get('zone') or e.get('situation') in ('penalty', SHOOTOUT):
                continue
            r = rows.setdefault(e['zone'].casefold(), {'label': e['zone'], 'buts': 0, 'tirs': 0})
            r['tirs'] += 1
            r['buts'] += e['issue'] == 'but'
        if not rows:
            return ''
        total = sum(1 for e in shots if e['equipe'] == T and e.get('situation') not in ('penalty', SHOOTOUT))
        zoned = sum(r['tirs'] for r in rows.values())
        body = ''.join(f'<tr><td>{E(r["label"])}</td>'
                       + (f'<td>{r["buts"]}/{r["tirs"]}</td><td>{p0(100 * r["buts"] / r["tirs"])}'
                          f'{" <span class=sub>(n faible)</span>" if r["tirs"] < 4 else ""}</td>' if shots_t[T]
                          else f'<td>{r["buts"]}/–</td><td>–</td>') + '</tr>'
                       for r in sorted(rows.values(), key=lambda r: (-r['tirs'], r['label'].casefold())))
        what = ('tir' if shots_t[T] else 'but') + ('s' if zoned > 1 else '')  # P3-90 : « 1 tir », pas « 1 tirs »
        return (f'<table class="coded-zones"><thead><tr><th>Zone codée (fichier)</th><th>Buts/tirs</th><th>%</th></tr></thead>'
                f'<tbody>{body}</tbody></table><p class="sub">Zones telles qu\'écrites dans le fichier importé '
                f'({zoned} {what} sur {total} hors penalty' + (' ; les autres sans zone' if zoned < total else '')
                + ') : non converties en position sur le terrain.</p>')

    def choice(T, X):
        c = X['choix_tir']
        if not c['tirs_localises'] or not shots_t[T]:
            return ''  # P1-253 : buts seuls codés pour cette équipe -> ni choix de tir ni finition (ce sont des buts)
        exp = c['buts_attendus_match']
        low = f'{p0(c["part_tirs_faible_rendement"])} des tirs pris de +8 m ou des ailes à 5-8 m (penalties exclus).'
        if not all(shots_t.values()):
            # P1-253 : référence des zones faussée par les buts seuls de l'adversaire (100 % dans chaque zone).
            return (f'<p class="sub" id="choixTirNonCompare"><b>Choix de tir</b> : écart à la référence non mesuré '
                    f'(seuls les buts de l\'adversaire sont codés : la réussite de référence par zone serait faussée) ; {low}</p>')
        if c.get('tirs_localises_adverses', 5) < 5:
            # P1-172 : référence presque entièrement faite des tirs de l'équipe -> écart non significatif.
            return (f'<p class="sub" id="choixTirNonCompare"><b>Choix de tir</b> : écart à la référence non mesuré '
                    f'(moins de 5 tirs adverses localisés : la référence serait la réussite de l\'équipe elle-même) ; {low}</p>')
        return (f'<p class="sub"><b>Choix de tir</b> : {c["buts"]} but{"s" if c["buts"] > 1 else ""} pour {dec(exp)} attendus à la réussite des deux équipes réunies dans les mêmes zones sur ce match '
                f'({signed1(c["buts"] - exp)} ; référence interne, les écarts des deux équipes se compensent en partie) ; {low}</p>')
    # P3-17 : accord singulier / pluriel (« 1 contrés », « 4 poteau » avant).
    LAB = dict(but=('but', 'buts'), arret=('arrêté', 'arrêtés'), hors_cadre=('hors cadre', 'hors cadre'),
               contre=('contré', 'contrés'), poteau=('poteau', 'poteaux'))
    def issues(X):
        return ' · '.join(f'{v} {LAB.get(k, (k, k))[v > 1]}' for k, v in X['issues'].most_common())
    def shot_head(T, X):
        # P1-243 / P1-251 : sans tir manqué codé (match ou équipe), « n buts » (pas « n/n (100 %) »).
        return f'{X["buts"]}/{X["tirs"]} ({p0(X["pct_tir"])})' if shots_t[T] else nb(X['buts'], 'but')
    if not goals_known:
        # P1-311 : aucun tir codé (codage vide, feuille de fautes seule) : avant, « Équipe — 0/0 (–) » et un demi-bassin vide
        # par équipe, comme si les tirs avaient été codés sans aucune tentative.
        secs.append('<section id="tirs"><h2>Tirs : où, comment, avec quelle réussite</h2><p class="sub" id="tirsNonCodes">'
                    'Aucun tir codé dans ce match : tirs, zones, distances et réussite non mesurés (« – », pas zéro). Coder '
                    'les tirs (avec leur position x, y) ou importer la feuille des tirs pour les obtenir.</p></section>')
    else:
        secs.append('<section id="tirs"><h2>Tirs : où, comment, avec quelle réussite</h2>'
                + ('' if shots_known else '<p class="sub" id="butsSeulsCodes">Seuls des buts sont codés (aucun tir arrêté, '
                   'hors cadre, contré ou sur le poteau) : nombre de tirs, réussite, cadrage et arrêts non mesurés (« – »). '
                   'Par zone et par situation : buts seuls (« n/– »).</p>')
                + ('' if not shots_known or all(shots_t.values()) else
                   '<p class="sub" id="butsSeulsCodesEquipe">' + E(' et '.join(S['noms'][T] for T in ('A', 'B') if not shots_t[T]))
                   + ' : seuls des buts sont codés (aucun tir manqué, alors que l\'adversaire en a) — nombre de tirs, réussite '
                   'et cadrage de cette équipe, et arrêts de la gardienne adverse, non mesurés (« – »). Par zone et par situation : '
                   'ses buts seuls (« n/– »).</p>')
                + '<p class="sub">Vue depuis le but attaqué. ● but · ○ arrêt · ✕ hors cadre / contré / poteau. Survoler pour le détail.</p><div class="grid2">'
                + ''.join(f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])}'
                          '</h3><p class="sub">Aucune action codée (non mesuré).</p></div>' if T in uncoded else
                          f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])} — {shot_head(T, X)}</h3>'
                          f'{half_pool_svg([e for e in shots if e["equipe"]==T], pool, f"var(--{T})", S=S)}'
                          f'<p class="sub">{E(issues(X))} · distance moyenne {f1(X["distance_tir_moy"]," m")} (hors penalty)</p>{zone_table(T, X)}{coded_zone_table(T)}{choice(T, X)}</div>'
                          for T, X in (('A', A), ('B', B))) + '</div></section>')

    def sit_table(T, X):
        known = shots_t[T]  # P1-255
        return ('<table><thead><tr><th>Situation</th><th>Buts/tirs</th><th>%</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{SITUATION_LABEL[s]}</td><td>{v["buts"]}/{v["tirs"] if known else "–"}</td><td>{p0(v["pct"]) if known else "–"}</td></tr>'
                          for s, v in X['par_situation'].items())
                + '</tbody></table>')
    secs.append('<section id="situations"><h2>Supériorité, infériorité et situations de tir</h2>'
                + ('' if sit_known else '<p class="sub" id="situationsNonCodees">Aucune exclusion ni situation '
                   '« supériorité » / « infériorité » codée : supériorité et infériorité sont non mesurées '
                   '(« – », pas zéro). Coder les exclusions ou ces situations dans la colonne « situation » pour les obtenir.</p>')
                + ('' if not any(sup_unknown.values()) or goals_known else '<p class="sub" id="butsSurnombreNonCodes">'
                   'Exclusions codées, mais aucun tir codé : les occasions sont comptées, les buts marqués / encaissés en '
                   'surnombre sont non mesurés (« – », pas zéro). Coder les tirs et leur situation pour les obtenir.</p>')  # P1-311
                + ('' if not any(sup_unknown.values()) or not goals_known else '<p class="sub" id="butsSurnombreNonCodes">Exclusions codées, '
                   'mais aucun tir ni possession codé « superiorite » / « inferiorite », alors qu\'au moins un but suit une '
                   f'exclusion adverse de moins de {exclusion_s(S)} s : les occasions sont comptées, les buts marqués / encaissés en '
                   'surnombre sont non mesurés (« – », pas zéro) et ces tirs apparaissent en « jeu placé ». Coder la '
                   'situation des tirs (colonne « situation ») pour les obtenir.</p>')
                + '<div class="tiles">' + ''.join(
                    f'<div class="tile"><div class="k">{E(X["nom"])} — supériorité</div><div class="v">{sup_cell(X.get("sup_buts_inconnus"), X["sup_buts"], X["sup_occasions"], X["sup_pct"], floor=X.get("sup_occasions_plancher"), brutality=X.get("sup_occasions_plancher_brutalite"), sup_team='A' if X is A else 'B')}</div></div>'
                    f'<div class="tile"><div class="k">{E(X["nom"])} — infériorité défendue</div><div class="v">{sup_cell((B if X is A else A).get("sup_buts_inconnus"), X["inf_occasions"] - X["inf_buts_encaisses"], X["inf_occasions"], X["inf_pct_defendu"], "buts encaissés non codés", floor=X.get("inf_occasions_plancher"), brutality=X.get("inf_occasions_plancher_brutalite"))}</div></div>'
                    f'<div class="tile"><div class="k">{E(X["nom"])} — penalties obtenus</div><div class="v">{nc(X["penalties_obtenus"], "penalty_concede")}</div></div>'
                    for X in (A, B)) + '</div>'
                + simultaneous_note(S)
                + ''.join(f'<p class="sub supFinPeriode">{E(X["nom"])} : dont {nb(X["sup_occasions_fin_periode"], "occasion")} de '
                          f'supériorité sur exclusion à moins de {exclusion_s(S)} s de la fin d\'une période sans période suivante codée (surnombre écourté par la fin du '
                          'match, ou poursuivi dans une période non codée ; compté comme occasion selon la convention des feuilles officielles).</p>'
                          for X in (A, B) if X.get('sup_occasions_fin_periode'))
                + ''.join(f'<p class="sub infFinPeriode">{E(X["nom"])} : dont {nb(X["inf_occasions_fin_periode"], "infériorité")} '
                          f'sur exclusion à moins de {exclusion_s(S)} s de la fin d\'une période : sans but encaissé, '
                          + ('elle compte comme défendue' if X["inf_occasions_fin_periode"] < 2 else 'elles comptent comme défendues')
                          + ' alors que le surnombre adverse a été écourté par la fin du match ou s\'est poursuivi dans une période non codée.</p>'
                          for X in (A, B) if X.get('inf_occasions_fin_periode'))
                + '<div class="grid2">'
                + ''.join(f'<div><h3>{E(X["nom"])}</h3>'
                          + (sit_table(T, X) if T not in uncoded and goals_known else
                             '<p class="sub">Aucune action codée (non mesuré).</p>' if T in uncoded else
                             '<p class="sub">Aucun tir codé : buts et tirs par situation non mesurés.</p>')
                          + '</div>' for T, X in (('A', A), ('B', B))) + '</div>'
                + situations_default_note(S, goals_known)
                + after_timeouts_html(S) + after_exclusions_html(S) + '</section>')

    def poss_table(X):
        lab = dict(but='But', tir_rate='Tir sans but', perte='Perte', exclusion_obtenue='Exclusion obtenue',
                   penalty_obtenu='Penalty obtenu', fin_30s='Temps de possession écoulé', fin_periode='Fin de période',
                   **{'': 'Issue non codée'})
        n = X['possessions'] or 1
        return ('<table><thead><tr><th>Issue</th><th>Nb</th><th>%</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{lab.get(k, k)}</td><td>{v}</td><td>{p0(100*v/n)}</td></tr>' for k, v in X['issues_possession'].most_common())
                + '</tbody></table>')
    if S.get('types_codes') is not None and 'possession' not in coded:
        secs.append('<section id="possessions"><h2>Possessions et transitions</h2><p class="sub">Aucune ligne « possession » codée : '
                    'possessions, durées, transitions et contre-attaques sont non mesurées (pas zéro). Coder une ligne '
                    '« possession » par attaque pour les obtenir.</p></section>')
    else:
        secs.append('<section id="possessions"><h2>Possessions et transitions</h2><p class="sub">Une possession = une ligne « possession » codée ; durée = écart avec la possession suivante (écarts de plus de 40 s exclus de la moyenne, sauf si une exclusion adverse a relancé le temps de possession : possession suivante probablement non codée).</p><div class="tiles">'
                + ''.join(f'<div class="tile"><div class="k">{E(X["nom"])} — possessions</div><div class="v">{X["possessions"] if T not in poss_unknown else "– (non codées)"}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — durée moyenne</div><div class="v">{f1(X["duree_possession_moy"]," s")}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — tirs / possession</div><div class="v">{f1(X["tirs_par_possession"],"",2) if goals_known else "– (tirs non codés)"}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — contre-attaques converties</div><div class="v">{cnc(ca_ratio(X))}</div></div>'
                          f'<div class="tile"><div class="k">{E(X["nom"])} — buts encaissés juste après une perte</div><div class="v">{X["transitions"]["buts_encaisses_apres_perte"] if goals_known and other(T) not in uncoded else "–"}/{X["transitions"]["possessions_adverses_apres_perte"]}</div></div>'
                          for T, X in (('A', A), ('B', B))) + '</div><div class="grid2">'
                + ''.join(f'<div><h3>{E(X["nom"])}</h3>'
                          + (poss_table(X) if T not in poss_unknown else
                             '<p class="sub possNonCodees">Aucune possession codée pour cette équipe (non mesuré, pas zéro).</p>')
                          + '</div>' for T, X in (('A', A), ('B', B))) + '</div>'
                + shot_timing_html(S) + '</section>')

    def network_svg(pz, colour, w=300):
        import math
        links = pz['reseau'][:14]
        nodes = sorted({a for a, _ in [l[0] for l in links]} | {b for _, b in [l[0] for l in links]})
        if len(nodes) < 2:
            return ''
        R, c = w / 2 - 28, w / 2
        pos = {n: (c + R * math.cos(2 * math.pi * i / len(nodes) - math.pi / 2), c + R * math.sin(2 * math.pi * i / len(nodes) - math.pi / 2)) for i, n in enumerate(nodes)}
        mx = max(n for _, n in links)
        out = [f'<svg viewBox="0 0 {w} {w}" width="100%" style="max-width:{w}px" role="img" aria-label="Réseau de passes (épaisseur = nombre de passes)">']
        for (a, b), n in links:
            (x1, y1), (x2, y2) = pos[a], pos[b]
            out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{colour}" stroke-width="{1 + 4 * n / mx:.1f}" opacity=".55"><title>{_hash(a)}{E(a)} → {_hash(b)}{E(b)} : {nb(n, 'passe')}</title></line>')
        for n_, (x, y) in pos.items():
            out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="13" fill="var(--surface)" stroke="{colour}" stroke-width="2"/><text x="{x:.0f}" y="{y+4:.0f}" text-anchor="middle" style="fill:var(--text);font-size:11px">{E(n_)}</text>')
        out.append('</svg>')
        return ''.join(out)
    def pass_block(T, X):
        pz = X['passes']
        if not pz['passes']:
            return f'<div><h3>{E(X["nom"])}</h3><p class="sub">Aucune passe codée.</p></div>'
        top = ''.join(f'<tr><td>{_hash(a)}{E(a)}{_pname(S, T, a)} → {_hash(b)}{E(b)}{_pname(S, T, b)}</td><td>{n}</td></tr>'
                      for (a, b), n in pz['reseau'][:8])
        tied = pz.get('plaque_tournante_egalite') or []
        hub = (f'Plaque tournante : {_hash(pz["plaque_tournante"])}{E(pz["plaque_tournante"])}{_pname(S, T, pz["plaque_tournante"])} (passes réussies données + reçues).'
               if pz.get('plaque_tournante') else
               f'Plaque tournante : égalité entre {" et ".join(_hash(k) + E(k) + _pname(S, T, k) for k in tied)} (passes réussies données + reçues).'
               if 2 <= len(tied) <= 3 else
               'Plaque tournante non déterminée (aucune passe réussie attribuée ou égalité entre joueuses).')
        # P2-334 : jusqu'à 8 liaisons listées → en-tête au pluriel dès qu'il y en a plusieurs (avant : toujours singulier).
        n_links = len(pz['reseau'][:8])
        head = 'Liaison la plus utilisée' if n_links == 1 else 'Liaisons les plus utilisées'
        links = (f'<table><thead><tr><th>{head}</th><th>Passes</th></tr></thead><tbody>{top}</tbody></table>'
                 if top else '<p class="sub">Aucune liaison mesurée : il faut une passe réussie codée avec passeuse et receveuse.</p>')
        # P2-1041 : le dessin ne garde que les 14 liaisons les plus utilisées et le tableau les 8 premières ; le dire quand il y en a
        # plus (avant, rien n'indiquait que des liaisons — et parfois des joueuses — manquaient au réseau dessiné).
        n_all = len(pz['reseau'])
        partial = (f'<p class="sub reseauPartiel">Réseau dessiné : les 14 liaisons les plus utilisées sur {n_all} ; tableau : les 8 premières.</p>'
                   if n_all > 14 and network_svg(pz, '') else
                   f'<p class="sub reseauPartiel">Tableau : les 8 liaisons les plus utilisées sur {n_all}.</p>' if n_all > 8 else '')
        return (f'<div><h3><span class="chip" style="background:var(--{T})"></span>{E(X["nom"])} — {pz["reussies"]}/{pz["passes"]} réussies ({p0(pz["pct"])})</h3>'
                f'{network_svg(pz, f"var(--{T})")}<p class="sub">{hub}</p>{links}{partial}</div>')
    secs.append('<section id="passes"><h2>Passes et réseau de jeu</h2><p class="sub">Épaisseur d\'un trait = nombre de passes réussies entre deux joueuses (numéros de bonnet).</p>'
                '<div class="grid2">' + ''.join(pass_block(T, X) for T, X in (('A', A), ('B', B))) + '</div></section>')

    secs.append('<section id="defense"><h2>Défense et gardiennes</h2><table><thead><tr><th>Indicateur</th>'
                f'<th>{E(A["nom"])}</th><th>{E(B["nom"])}</th></tr></thead><tbody>'
                + ''.join(f'<tr><td>{l}</td><td>{"–" if ("A" in uncoded and not fouls_kept("A", l)) or (uncoded and l.startswith(("Arrêts", "% arrêts"))) else a}</td>'
                          f'<td>{"–" if ("B" in uncoded and not fouls_kept("B", l)) or (uncoded and l.startswith(("Arrêts", "% arrêts"))) else b}</td></tr>' for l, a, b in (
                    ('Arrêts (tirs cadrés adverses)', nc(A['arrets'], 'tir') if saves_t['A'] else '–', nc(B['arrets'], 'tir') if saves_t['B'] else '–'),
                    ('% arrêts', p0(A['pct_arrets']) if saves_t['A'] else '–', p0(B['pct_arrets']) if saves_t['B'] else '–'),
                    ('Contres', nc(A['contres'], 'contre'), nc(B['contres'], 'contre')),
                    ('Interceptions', nc(A['interceptions'], 'interception'), nc(B['interceptions'], 'interception')),
                    ('Exclusions commises', *('–' if T in (S.get('exclusions_un_seul_cote') or {}) else nc(X['exclusions_commises'], 'exclusion')
                                              for T, X in (('A', A), ('B', B)))),
                    ('Penalties concédés', nc(A['penalties_concedes'], 'penalty_concede'), nc(B['penalties_concedes'], 'penalty_concede')),
                    # P1-335 : infériorités d'une équipe dont les exclusions ne sont pas codées : inconnues.
                    ('Buts encaissés en infériorité', snc(A['inf_buts_encaisses']) if not B.get('sup_buts_inconnus')
                     and 'A' not in (S.get('exclusions_un_seul_cote') or {}) else '–',
                     snc(B['inf_buts_encaisses']) if not A.get('sup_buts_inconnus')
                     and 'B' not in (S.get('exclusions_un_seul_cote') or {}) else '–'),
                    ('Duels gagnés', side_nc(f"{A['discipline']['duels_gagnes']}/{A['discipline']['duels']} ({p0(A['discipline']['pct_duels'])})", 'A', 'duel'),
                     side_nc(f"{B['discipline']['duels_gagnes']}/{B['discipline']['duels']} ({p0(B['discipline']['pct_duels'])})", 'B', 'duel')),
                    ('Actions défensives (interc. + contres + duels gagnés)', defense_sum(A['discipline']['actions_defensives'], 'A'),
                     defense_sum(B['discipline']['actions_defensives'], 'B')),
                    ('Fautes ordinaires', *(('–' if T in (S.get('fautes_inconnues') or []) else nc(X['discipline']['fautes'], 'faute'))
                                            for T, X in (('A', A), ('B', B)))),
                    ('Relances de la gardienne réussies', side_nc(f"{A['discipline']['relances_reussies']}/{A['discipline']['relances']} ({p0(A['discipline']['pct_relances'])})", 'A', 'relance'),
                     side_nc(f"{B['discipline']['relances_reussies']}/{B['discipline']['relances']} ({p0(B['discipline']['pct_relances'])})", 'B', 'relance')),
                    # P1-346 : possessions ADVERSES sans situation codée (fichier qui n'en code pas) -> minimum.
                    ('Buts encaissés en contre-attaque', *(
                        f"{ca_goals_nc(X['transitions']['buts_encaisses_contre_attaque'])}"
                        + (' (minimum)' if S['equipes'][other(T)].get('contre_attaques_possessions_non_codees')
                           and ca_goals_nc(0) != '–' else '')
                        for T, X in (('A', A), ('B', B))))))
                + '</tbody></table><p class="sub">« – » : type d\'action non codé dans ce match (non mesuré, pas zéro).'
                + ''.join(f' Fautes ordinaires {de(S["noms"][T])} non codées (celles {de(S["noms"][other(T)])} le sont) : '
                          'jamais zéro sur un match, une faute ordinaire étant sifflée sur presque chaque possession.'
                          for T in (S.get('fautes_inconnues') or []) if T not in uncoded)
                + ''.join(f' Exclusions {de(S["noms"][T])} non codées ({E(S["noms"][other(T)])} : {n}, {E(S["noms"][T])} : '
                          'aucune) : une équipe sans aucune exclusion face à une adversaire qui en commet autant est rare — à vérifier.'
                          for T, n in (S.get('exclusions_un_seul_cote') or {}).items() if T not in uncoded)
                + '</p>' + goalkeepers_table(S) + fouls_table(S, (meta or {}).get('video_link'), (meta or {}).get('video_parts'), (meta or {}).get('lectures_tableau')) + player_fouls_table(S) + '</section>')

    pl = sorted(S['joueuses'].items(), key=lambda kv: (kv[0][0], -kv[1].get('buts', 0)))
    def nv(value, *types):
        """None (cellule « – ») quand aucun de ces types n'est codé dans le match : non mesuré, pas zéro."""
        return value if S.get('types_codes') is None or set(types) & coded else None

    def cell(v, fmt=g):
        return f'<td data-v="{-999 if v is None else v}">{"–" if v is None else fmt(v)}</td>'
    from analytics.events import player_stat_measured

    def pv(value, team, *types, provoked=False, received=False):
        """Comme ``nv`` et « – » aussi quand ces actions de l'équipe sont codées sans joueuse (P1-103, P1-104)."""
        return value if nv(value, *types) is not None and player_stat_measured(S, team, types, provoked, received) else None

    def loss_cell(v, n30):
        """P2-677 : pertes de la joueuse, avec la part de dépassements des 30 s quand il y en a (« 2 (30 s : 1) »)."""
        if v is None or not n30:
            return cell(v)
        tip = f'dont {n30} dépassement{"s" if n30 > 1 else ""} des {possession_s(S)} s'
        return f'<td data-v="{v}" title="{tip}">{g(v)} <small>({possession_s(S)} s : {n30})</small></td>'

    def row(t, j, c):
        shots_ok = player_stat_measured(S, t, ('tir',))
        attempts_ok = shots_ok and shots_measured(S, t)  # P1-243, P1-251
        fouls_ok = pv(0, t, 'exclusion', 'penalty_concede') is not None
        return (f'<tr><td><span class="chip" style="background:var(--{t})"></span>{E(S["noms"][t])} {_hash(j)}{E(j)}{_pname(S, t, j)}</td>'
                + cell(c.get('minutes'), dec) + cell(c.get('buts', 0) if shots_ok else None)
                + cell(c.get('tirs', 0) if attempts_ok else None)
                + cell(100 * c['buts'] / c['tirs'] if c.get('tirs') and attempts_ok else None, p0) + cell(c.get('passes_dec', 0) if player_stat_measured(S, t, (), assist=True) else None)
                + cell(pv(c.get('excl_provoquees', 0), t, 'exclusion', provoked=True)) + cell(pv(c.get('exclusion', 0), t, 'exclusion'))
                + (f'<td>{c.get("fautes_perso", 0)}{" ⛔" if c.get("fautes_perso", 0) >= 3 else ""}</td>' if fouls_ok else cell(None))
                + cell(pv(c.get('interception', 0), t, 'interception')) + loss_cell(pv(c.get('perte', 0), t, 'perte'), c.get('pertes_30s', 0))
                + cell(pv(c.get('contre', 0), t, 'contre')) + cell(100 * c['passes_ok'] / c['passes'] if c.get('passes') else None, p0)
                + cell(pv(c.get('passes', 0), t, 'passe')) + cell(pv(c.get('passes_recues', 0), t, 'passe', received=True)) + cell(pv(c.get('duels_gagnes', 0), t, 'duel')) + cell(pv(c.get('faute', 0), t, 'faute'))
                + cell(pv(c.get('penalties_obtenus', 0), t, 'penalty_concede', provoked=True))
                + cell(c.get('plus_moins'), lambda v: f'{v:+d}' if v else '0') + '</tr>')
    body = ''.join(row(t, j, c) for (t, j), c in pl)
    note = '' if S.get('temps_de_jeu_disponible') else '<p class="warn">Temps de jeu et +/- indisponibles : coder les lignes « entree » / « sortie » (titulaires = entree au début de P1).</p>'
    # P2-126 : contres lus sur les tirs adverses (issue « contré ») mais aucune ligne « contre » avec joueuse :
    # la colonne individuelle reste « – » ; on dit pourquoi au lieu d'un « non codé » qui contredit l'équipe.
    blk = [S['noms'][T] for T in 'AB' if (S['equipes'][T].get('contres') or 0) > 0
           and not player_stat_measured(S, T, ('contre',))]
    blk_note = ('<p class="sub" id="contreuseNonCodee">Contres « – » pour ' + ' et '.join(E(n) for n in blk)
                + " : contres comptés pour l'équipe (tirs adverses contrés) mais contreuse non codée.</p>") if blk else ''
    if S.get('temps_de_jeu_lacune'):
        note = ('<p class="warn" id="tempsDeJeuLacune">Temps de jeu et +/- non mesurés : '
                + ', '.join(f'{period_label(p)}' for p in S['temps_de_jeu_lacune'])
                + (' non codée' if len(S['temps_de_jeu_lacune']) < 2 else ' non codées')
                + ' (entrées, sorties et buts inconnus pendant ce temps).</p>')
    if S.get('minutes_duree_contredite'):  # P1-2600 : temps de jeu calculé sur une durée de période contredite
        c = S['minutes_duree_contredite']
        note += (f'<p class="warn" id="minutesDureeContredite">Temps de jeu des joueuses non mesuré (« – ») : le tableau lu '
                 f'par la vidéo affiche {period_label(c["period"])} {_mmss(c["clock"])}, plus que les périodes de '
                 f'{_mmss(c["length"])} réglées — minutes calculées sur une durée sans doute fausse (vérifier la durée '
                 'dans « Coder le match ») ; le +/- (ordre des buts et des entrées / sorties) reste mesuré.</p>')
    if not body:
        # P3-98 : aucune action de joueuse (ex. feuille de totaux seule) : un tableau à 19 colonnes sans aucune ligne et
        # l'alerte « temps de jeu indisponibles » s'affichaient ; une phrase dit maintenant que rien n'est mesuré.
        secs.append('<section id="joueuses"><h2>Statistiques individuelles</h2><p class="sub" id="joueusesNonCodees">'
                    'Aucune action de joueuse codée dans ce match : statistiques individuelles non mesurées (« – », pas '
                    'zéro). Coder le match ou importer le journal des actions pour les obtenir.</p></section>')
    else:
        secs.append('<section id="joueuses"><h2>Statistiques individuelles</h2><p class="sub">Cliquer sur un en-tête pour trier. Le tableau défile horizontalement sur mobile. « – » : action non codée dans ce match (non mesuré, pas zéro).</p>' + note + blk_note
                + rejected_caps_note(S, meta.get('bonnets_tirs_rejetes'))
                + '<div style="overflow-x:auto"><table class="sortable"><thead><tr><th>Joueuse</th><th>Min</th><th>Buts</th><th>Tirs</th><th>%</th><th>Passes déc.</th>'
                  '<th title="Exclusions provoquées (joueuse codée en joueur2 de l’exclusion adverse) ; penalties : colonne « Pen. obt. »">Excl. prov.</th><th>Excl. com.</th><th title="Exclusions + penalties concédés ; 3 = exclue pour le reste du match">F. perso</th><th>Interc.</th><th>Pertes</th><th>Contres</th><th>Passes %</th><th>Passes</th>'
                  '<th>Reçues</th><th>Duels +</th><th>Fautes</th><th title="Penalties obtenus (joueuse codée en joueur2 du penalty concédé par l’adversaire)">Pen. obt.</th><th>+/-</th></tr></thead><tbody>'
                + body + '</tbody></table></div>' + player_situations_table(S) + player_zones_table(S) + '</section>')

    if spatial:
        def sp(T):
            s = spatial.get(T)
            if not s:
                return '<p class="sub">Bloc non mesuré : jamais au moins 3 joueuses de champ suivies sur une même image.</p>'
            return ('<table><tbody>' + ''.join(f'<tr><td>{l}</td><td>{v}</td></tr>' for l, v in (
                ('Largeur du bloc (moy. / p10-p90)', f"{dec(s['largeur']['moy'])} m ({dec(s['largeur']['p10'])}-{dec(s['largeur']['p90'])})"),
                ('Profondeur du bloc', f"{dec(s['profondeur']['moy'])} m ({dec(s['profondeur']['p10'])}-{dec(s['profondeur']['p90'])})"),
                ('Surface couverte', f"{s['surface']['moy']:.0f} m²"), ('Étirement (dist. moy. au centre)', f"{dec(s['etirement']['moy'])} m"),
                ('Joueuses dans les 6 m adverses (moy.)', f1(s['joueuses_6m_att'])),
                ('Surnombre dans les 6 m adverses', p0(100 * s['sup_num_6m']) if s['sup_num_6m'] is not None else '–'),
                ('Distance moy. à l\'adversaire la plus proche', f1(s['distance_adv_moy'], ' m')),
                ('Joueuses libres (> 2 m)', p0(100 * s['libres_2m']) if s['libres_2m'] is not None else '–'),
                ('Images analysées (au moins 3 joueuses de champ suivies)', s['images']))) + '</tbody></table>')
        phys = ''
        if physics:
            for T in 'AB':
                tr_ = [v for v in physics.values() if v['team'] == T and v['duree_s'] >= 10]
                if tr_:
                    dist = sum(v['distance_m'] for v in tr_); dur = sum(v['duree_s'] for v in tr_)
                    phys += (f'<div class="tile"><div class="k">{E(S["noms"][T])} — distance suivie (pistes ≥10 s)</div><div class="v">{dist:.0f} m</div></div>'
                             f'<div class="tile"><div class="k">{E(S["noms"][T])} — vitesse moy. / max (tenue ≥ 1 s)</div><div class="v">{dec(dist/dur, 2)} / {dec(max(v["vitesse_max"] or 0.0 for v in tr_), 2)} m/s</div></div>'
                             f'<div class="tile"><div class="k">{E(S["noms"][T])} — sprints ≥1 s (pistes ≥10 s)</div><div class="v">{sum(v["sprints"] for v in tr_)}</div></div>')
        hm = ''
        if heat:
            hm = '<div class="grid2">' + ''.join(f'<div><h3>Occupation — {E(S["noms"][T])}</h3>{heatmap_svg(heat[T], pool, f"var(--{T})")}</div>' for T in 'AB') + '</div>'
        secs.append('<section id="spatial"><h2>Occupation de l\'espace et activité physique</h2>'
                    '<p class="sub">Issu du suivi vidéo (positions converties en mètres). Pistes anonymes : valeurs d\'équipe, pas individuelles. « Distance suivie » = somme des pistes d\'au moins 10 s : sous-estime la distance réelle quand des joueuses sortent du champ ou sont masquées.</p>'
                    + (f'<div class="tiles">{phys}</div>' if phys else '') + hm
                    + '<div class="grid2">' + ''.join(f'<div><h3>{E(S["noms"][T])}</h3>{sp(T)}</div>' for T in 'AB') + '</div></section>')

    if snaps:
        from analytics.shot_context import iso_svg, summary
        sm = summary(snaps)
        cards = ''
        for sn in snaps:
            e = sn['event']
            if sn.get('espace_tireuse') is None:  # P1-109 : aucune adversaire de champ suivie à cet instant
                opts, free_txt = 'non évaluées (aucune adversaire suivie à cet instant)', 'espace de la tireuse non mesuré'
            else:
                opts = '; '.join(f"partenaire à {dec(o['distance_but'])} m du but, libre de {dec(o['espace'])} m" for o in sn['options']) or 'aucune partenaire plus proche et libre'
                free_txt = f'tireuse libre de {dec(sn["espace_tireuse"])} m'
            lab = dict(but='but', arret='arrêté', hors_cadre='hors cadre', contre='contré', poteau='poteau').get(e['issue'], e['issue'])
            cards += (f'<div><h3>{E(S["noms"][e["equipe"]])} {_hash(e["joueur"] or "?")}{E(e["joueur"] or "?")}{_pname(S, e["equipe"], e["joueur"])} — {E(lab)} · {period_label(e["periode"])} '
                      f'{int(e["chrono"]//60)}:{int(e["chrono"]%60):02d}</h3>{iso_svg(sn, pool)}'
                      f'<p class="sub">Tir à {dec(sn["distance_tir"])} m, {free_txt}. Options : {E(opts)}.</p></div>')
        secs.append('<section id="tir3d"><h2>Moment du tir en 3D et alternatives</h2>'
                    f'<p class="sub">{sm["tirs_contextualises"]} tirs replacés dans le suivi vidéo (seuls les tirs codés avec instant vidéo ET position le sont : la tireuse est la piste la plus proche de la position codée) ; {sm["tirs_avec_option"]} avec au moins une partenaire plus proche du but et libre (> 2 m), '
                    f'dont {sm["tirs_rates_avec_option"]} tirs non marqués'
                    + (f' ; {nb(sm["tirs_sans_adversaire"], "tir")} sans adversaire suivie : espace et options non évalués'
                       if sm.get("tirs_sans_adversaire") else '') +
                    f'. Trait plein : tir ; pointillés : passes possibles. Pistes de relecture, pas un jugement automatique.</p>'
                    f'<div class="grid2">{cards}</div></section>')

    if annotated:
        secs.append(annotated)
    q = S['qualite']
    coh_items = S.get('coherence') or []
    coh = ('<h3 id="coherence">Contrôles de cohérence</h3>' + (
        '<ul class="warn">' + ''.join(f'<li>{E(m)}</li>' for m in coh_items) + '</ul>' if coh_items
        else '<p class="sub">Aucune incohérence détectée (3e faute personnelle, bonnets 1–14, buts doublés, possessions/tirs, tirs hors bassin).</p>'))
    tq = ''
    if tracking_quality:
        tq = ('<h3>Suivi vidéo</h3><table class="kv"><tbody>' + ''.join(f'<tr><td>{E(_tq_label(k))}</td><td>{E(_tq_value(k, v))}</td></tr>' for k, v in tracking_quality.items()) + '</tbody></table>')
    secs.append('<section id="qualite"><h2>Qualité des données et méthode</h2><table class="kv"><tbody>'
                f'<tr><td>Événements codés</td><td>{q["evenements"]}{" (hors séance de tirs au but)" if S.get("tirs_au_but") else ""}</td></tr><tr><td>Tirs localisés</td><td>{ratio_or_none(q["tirs_localises"], q["tirs"])}</td></tr>'
                f'<tr><td>Tirs avec tireuse identifiée</td><td>{ratio_or_none(q["tirs_avec_tireuse"], q["tirs"])}</td></tr><tr><td>Possessions codées</td><td>{q["possessions_codees"]}</td></tr>'
                + (f'<tr id="situationHeritee"><td>Tirs sans situation saisie, rattachés à la situation de leur possession '
                   f'(supériorité, infériorité, contre-attaque)</td><td>{q["tirs_situation_heritee"]}/{q["tirs"]}</td></tr>'
                   if q.get('tirs_situation_heritee') else '')
                + (f'<tr id="periodesNonCodees" class="warn"><td>Périodes réglementaires sans événement codé</td><td>{", ".join(f"P{p}" for p in q["periodes_non_codees"])} — score et statistiques partiels</td></tr>'
                   if q.get('periodes_non_codees') else '') +
                '</tbody></table>' + tq + coh +
                '<h3>Définitions</h3><ul class="sub"><li>Réussite au tir = buts / tirs (penalties inclus).</li>'
                '<li>Supériorité % = buts marqués en 6c5 / occasions de supériorité (possessions codées en supériorité — valeur « superiorite » du fichier —, sinon exclusions adverses).</li>'
                + (f'<li id="reglesMatch">{E(meta["regles_note"])}</li>' if meta.get('regles_note') else '') +
                '<li>% arrêts = arrêts / (arrêts + buts encaissés), tirs hors cadre et contrés exclus.</li>'
                '<li>Zones de tir mesurées depuis la ligne de but attaquée ; axe = ±3 m (0-5 m) ou ±4 m (5-8 m) autour du centre du but.</li>'
                '<li>Lignes : 2 m rouge, 5 m jaune, 6 m vert (règles World Aquatics). '
                + periods_note(events, period_s, overtime_s, assumed=(meta.get('duree_periode_reglee') is False))
                + '</li></ul></section>')

    def _shootout_detail(so, noms):
        # P2-57 : tir par tir, par équipe, dans l'ordre codé (✓ but, ✗ manqué) ; tireuse non codée = « ? ».
        rows = []
        for T in ('A', 'B'):
            shots = [d for d in so.get('detail') or [] if d['equipe'] == T]
            if shots:
                cells = ' '.join(f"{'✓' if d['issue'] == 'but' else '✗'}{_hash(d['joueur']) + E(d['joueur']) + _pname(S, T, d['joueur']) if d['joueur'] else '?'}"
                                 for d in shots)
                rows.append(f'<li>{E(noms[T])} : {cells}</li>')
        if not rows:
            return ''
        # P2-195 : arrêts des gardiennes pendant la séance (un tir manqué n'est pas forcément un arrêt : hors cadre,
        # poteau, contré) ; détail par gardienne quand la colonne « gardienne » est codée sur les tirs.
        gk = []
        for T in ('A', 'B'):
            X = (so.get('gardiennes') or {}).get(T) or {}
            if not X.get('cadres_subis'):
                continue
            per = ', '.join(f"{_hash(g)}{E(g)} {v['arrets']}/{v['cadres']}" for g, v in sorted(
                (X.get('par_gardienne') or {}).items(), key=lambda kv: (len(kv[0]), kv[0])))
            gk.append(f"{E(noms[T])} {X.get('arrets', 0)} arrêt{'s' if X.get('arrets', 0) > 1 else ''} sur "
                      f"{X.get('cadres_subis', 0)} tir{'s' if X.get('cadres_subis', 0) > 1 else ''} cadré"
                      f"{'s' if X.get('cadres_subis', 0) > 1 else ''}" + (f' ({per})' if per else ''))
        gk_html = (f'<p id="tirsAuButGardiennes">Gardiennes pendant la séance : {" · ".join(gk)}.</p>') if gk else ''
        return (f'<details class="sub" id="tirsAuButDetail"><summary>Détail des tirs au but</summary><ul>{"".join(rows)}</ul>'
                f'{gk_html}</details>')

    banner_html = f'<p class="warn" style="margin:12px 0 0">{E(banner)}</p>' if banner else ''
    so = S.get('tirs_au_but')
    if so:
        win = so['vainqueur']
        verdict = f" — vainqueur : {E(S['noms'][win])}" if win else ' — séance non conclue dans le codage'
        if win and not shootout_winner_acquired(so.get('detail') or []):
            # P1-1176 : « vainqueur : Lyon » à 3–2 après 4 tirs chacune alors que la cohérence dit « résultat pas encore
            # acquis » (Nice pouvait encore égaliser) : le vainqueur n'est plus affirmé, seule l'équipe en tête.
            verdict = (f" — {E(S['noms'][win])} en tête, vainqueur non acquis d'après les tirs codés (tir manquant ou "
                       f"issue à vérifier, voir Qualité des données)")
        if win and A['buts'] != B['buts']:
            # P1-1405 : une séance ne se joue qu'à égalité à la fin du temps de jeu ; score codé du match non nul -> la
            # séance contredit le score (but manquant / en trop, ou tirs mal étiquetés) : vainqueur non affirmé.
            verdict = (f" — {E(S['noms'][win])} devant, vainqueur non affirmé : le score codé du match est "
                       f"{A['buts']}–{B['buts']} (pas d'égalité, une séance ne se joue qu'à égalité ; voir Qualité des données)")
        # P1-258 : tirs tentés inconnus (séance codée avec ses seuls buts) -> « 3/– », jamais « 3/3 ».
        def _so(T):
            return f'{so[T]["buts"]}/{so[T]["tirs"] if (so.get("tirs_mesures") or {}).get(T, True) else "–"}'
        unmeasured = [S['noms'][T] for T in ('A', 'B')
                      if so[T]['tirs'] and not (so.get('tirs_mesures') or {}).get(T, True)]
        so_note = (f' Tirs manqués non codés pour {E(" et ".join(unmeasured))} (seuls les buts) : tirs tentés et arrêts '
                   f'non mesurés.') if unmeasured else ''
        # P1-1405 : équipe sans aucun tir codé dans la séance (« 0/– », jamais « 0/0 »).
        none_coded = [S['noms'][T] for T in ('A', 'B') if not so[T]['tirs']]
        if none_coded:
            so_note += (f' Aucun tir de la séance codé pour {E(" et ".join(none_coded))} : ses tirs tentés ne sont pas '
                        f'connus (les deux équipes tirent en alternance).')
        banner_html = (f'<p class="sub" id="tirsAuBut" style="margin:8px 0 0">Tirs au but : {_so("A")} – '
                       f'{_so("B")}{verdict}. Non comptés dans le score ni dans les statistiques du match.{so_note}</p>'
                       + _shootout_detail(so, S['noms'])) + banner_html
    # P1-180 : possessions « but » sans tir « but » correspondant (codage des seules possessions, ou tir oublié) : le
    # score affiché (tirs « but ») les ignore -> écart annoncé sous le score, jamais ajouté en silence (buteuse inconnue).
    extra = {T: X.get('buts_possessions_sans_tir') or 0 for T, X in (('A', A), ('B', B))}
    if any(extra.values()):
        banner_html = (f'<p class="sub warn" id="butsPossessions" style="margin:8px 0 0">Score d\'après les tirs « but » codés. '
                       f'Les possessions codées terminées par un but en comptent davantage : '
                       f'{A["buts"] + extra["A"]} – {B["buts"] + extra["B"]} ({extra["A"]} et {nb(extra["B"], "but")} sans '
                       f'tir « but » codé : buteuse, instant et zone inconnus ; coder les tirs pour les compter).'
                       f'{_capped_situation_goals_note(A, B)}</p>') + banner_html
    missing = (S.get('qualite') or {}).get('periodes_non_codees')
    if missing:
        banner_html = (f'<p class="sub warn" id="scorePartiel" style="margin:8px 0 0">Score partiel : {"période" if len(missing) < 2 else "périodes"} '
                       f'{", ".join(map(str, missing))} sans aucun événement codé.'
                       # P2-1217 : score final des fichiers de totaux importés, jusque-là seulement en fin de rapport
                       + ((f' Score final {E(meta["score_final_importe"])}, sans chronologie ; '
                           f'{E(meta["score_final_importe_detail"])}.' if meta.get('score_final_importe_detail') else  # P2-2710
                           f' Score final {E(meta["score_final_importe"])}, sans chronologie.'
                           # P2-2710 : la réserve cite déjà les buts du fichier dans les périodes non codées
                           if 'par les périodes non codées (' in str(meta['score_final_importe']) else
                           f' Score final {E(meta["score_final_importe"])}, sans chronologie : les périodes non codées n\'y sont pas '
                           'détaillées.') if meta.get('score_final_importe') else '') + '</p>') + banner_html
    silent = S.get('equipes_sans_action') or []
    if silent:  # P2-2444
        who = ' et '.join(E(S['noms'][T]) for T in silent)
        rej = S.get('buts_rejetes') or {}
        # P2-2591 (sonde 699) : équipe dont la seule action (un but) a été rejetée à l'import : pas un « extrait d'une seule
        # équipe ? » — la raison sûre est dite.
        why = ('rejet' if all(int(rej.get(T) or 0) > 0 for T in silent) else '')
        if why:
            lost = ', '.join(f"{nb(int(rej[T]), 'but rejeté', 'buts rejetés')} de {E(S['noms'][T])}" for T in silent)
            banner_html += (f'<p class="sub warn" id="equipeSansAction" style="margin:8px 0 0">{who} : aucune action comptée '
                            f'dans ce codage ({lost} à l\'import, non compté{"s" if sum(int(rej[T]) for T in silent) > 1 else ""}'
                            f' — à recoder) — {"son" if len(silent) < 2 else "leur"} 0 n\'est pas un score mesuré ; le score '
                            f'ne vaut que pour les actions comptées.</p>')
        else:
            banner_html += (f'<p class="sub warn" id="equipeSansAction" style="margin:8px 0 0">{who} : aucune action codée dans ce '
                            f'codage (extrait d\'une seule équipe ?) — {"son" if len(silent) < 2 else "leur"} 0 n\'est pas un score mesuré ; '
                            f'le score ne vaut que pour les actions saisies.</p>')
    dv = S.get('debut_video')
    no_time = bool((S.get('deroule_score') or {}).get('duree_contredite'))  # P1-2590 : temps en tête non mesuré
    if dv and dv.get('hors_lien'):  # lacune 650 (2) : capture depuis un curseur court, début sûrement hors du lien
        banner_html += (f'<p class="sub warn" id="debutVideo" style="margin:8px 0 0">Capture commencée au curseur '
                        f'{_link_where(dv)} ({_mmss(dv["origin"])}) : {_link_start_txt(dv)} ; aucune action de ces moments '
                        f'n\'est codée, temps en tête et périodes sans marquer mesurés à partir de {period_label(dv["period"])} '
                        f'{_mmss(dv["clock"])} (les {_mmss(dv["origin"])} du lien avant le curseur restent codables sur son '
                        f'lecteur).</p>')
    elif dv:  # P2-1469 : codage d'une vidéo commencée en cours de période
        # P3-2601 (lacune 698) : match YouTube en plusieurs liens : c'est la vidéo du 1er lien qui commence en cours de période
        first = ' 1 (premier lien du match)' if S.get('chronologie_liens') else ''
        banner_html += (f'<p class="sub warn" id="debutVideo" style="margin:8px 0 0">Vidéo{first} commencée à '
                        f'{period_label(dv["period"])} {_mmss(dv["clock"])} (première lecture du tableau) : début de '
                        f'{period_label(dv["period"])} non filmé{_start_missing_txt(dv)} ; aucune action de ces moments n\'est codée'
                        + ('' if no_time else ', temps en tête et périodes sans marquer mesurés à partir du début de la vidéo'
                           + (' 1' if first else ''))
                        + '.</p>')
    sv = None if dv else S.get('debut_video_suppose')
    if sv and sv.get('hors_lien'):
        set_hint = ('' if sv.get('defaut_non_confirme') else  # P2-2180 : 8:00 déjà réglé, rien à régler
                    'régler la durée de période dans « Coder le match » pour les borner ; ')
        # P3-2161 (lacune 654) : lien YouTube capturé depuis un curseur court, durée de période non réglée : seul le déroulé
        # disait le début de période (peut-être) hors du lien ; l'en-tête le dit aussi. Rien n'est borné (comme P2-1880).
        try:
            banner_html += (f'<p class="sub warn" id="debutVideoSuppose" style="margin:8px 0 0">Capture commencée au curseur '
                            f'{_link_where(sv)} ({_mmss(sv["origin"])}) : {_link_start_assumed_txt(sv)} ; aucune action de ces '
                            f'moments n\'est codée, mais le temps en tête et les périodes sans marquer les comptent depuis le '
                            f'début de {period_label(sv["period"])} ({set_hint}les {_mmss(sv["origin"])} du lien avant le curseur restent codables sur son '
                            f'lecteur).</p>')
        except (TypeError, ValueError, KeyError):
            pass
    elif sv:
        # P2-2143 (sonde 654, `sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur`) : durée de période non réglée,
        # vidéo commencée à P1 3:00 : seul le déroulé disait « début de P1 peut-être non filmé » ; l'en-tête, qui dit déjà
        # « Vidéo arrêtée à P1 0:20 », taisait le début. Rien n'est affirmé ni borné (P2-1880) : le temps en tête compte ce début.
        try:
            p_lab = period_label(sv['period'])
            amount = ''
            if sv.get('missing_play_s') and sv.get('period_length_s'):
                amount = (f" (au moins {_mmss(sv['sure_missing_s'])} de jeu, {_mmss(sv['missing_play_s'])} si les périodes durent "
                          f"{_mmss(sv['period_length_s'])})" if sv.get('sure') and sv.get('sure_missing_s') else
                          f" ({_mmss(sv['missing_play_s'])} de jeu si les périodes durent {_mmss(sv['period_length_s'])})")
            why = ("durée de période de 8:00 non confirmée (réglage par défaut de « Coder le match », aucun chrono lu "
                   "au tableau au-delà de 7:00)" if sv.get('defaut_non_confirme') else
                   "durée de période non réglée (la régler dans « Coder le match » pour le mesurer)")  # P2-2180
            uf = sv.get('unread_files') or {}
            if uf.get('files') and uf.get('missing_if_earlier_s') and not sv.get('sure') and amount:
                # P1-2312 : premiers fichiers importés sans aucune lecture du tableau (P1-2310) : la vidéo ne commence pas
                # « à P2 5:47 » ; elle peut montrer une période d'avant, le début de P2 manquant est alors plus long.
                files_txt = ', '.join(str(i) for i in uf['files'])
                many = len(uf['files']) > 1
                has_none = "n'ont" if many else "n'a"
                q1 = bool(uf.get('q1'))
                maybe = ("peuvent ne pas montrer de jeu de " + p_lab if many else "peut ne pas montrer de jeu de " + p_lab) if q1 \
                    else ("peuvent montrer une période d'avant" if many else "peut montrer une période d'avant")
                if_txt = ((f"{'ces fichiers ne montrent' if many else 'ce fichier ne montre'} pas de jeu de {p_lab}") if q1
                          else (f"{'ces fichiers montrent' if many else 'ce fichier montre'} une période d'avant"))
                banner_html += (f'<p class="sub warn" id="debutVideoSuppose" style="margin:8px 0 0">Tableau lu à partir de '
                                f'{p_lab} {_mmss(sv["clock"])} (première lecture ; {"les fichiers" if many else "le fichier"} '
                                f'{files_txt} de la vidéo, avant, {has_none} aucune lecture du tableau et {maybe}) : début de {p_lab} peut-être non '
                                f'filmé (au moins {_mmss(sv["missing_play_s"])} de jeu si les périodes durent '
                                f'{_mmss(sv["period_length_s"])}, {_mmss(uf["missing_if_earlier_s"])} si {if_txt}), {why} ; les actions codées dans {"ces fichiers" if many else "ce fichier"} ne '
                                f'sont pas contrôlées par le tableau, le temps en tête et les périodes sans marquer comptent ce début depuis '
                                f'le début de {p_lab}.</p>')
            else:
                banner_html += (f'<p class="sub warn" id="debutVideoSuppose" style="margin:8px 0 0">Vidéo commencée à {p_lab} '
                                f'{_mmss(sv["clock"])} (première lecture du tableau) : début de {p_lab} '
                                f'{"" if sv.get("sure") else "peut-être "}non filmé{amount}, {why} ; aucune action de ces moments n\'est codée, mais le temps en '
                                f'tête et les périodes sans marquer les comptent depuis le début de {p_lab}.</p>')
        except (TypeError, ValueError, KeyError):
            pass
    fv = S.get('fin_video')
    if fv:  # P2-1468 : codage d'une vidéo arrêtée en cours de période : la suite du match n'est pas filmée
        later = [period_label(q) for q in fv.get('later_periods') or []]
        last = ' du dernier lien du match' if S.get('chronologie_liens') else ''  # P3-2601
        banner_html += (f'<p class="sub warn" id="finVideo" style="margin:8px 0 0">Vidéo{last} arrêtée à '
                        f'{period_label(fv["period"])} {_mmss(fv["clock"])} (dernière lecture du tableau) : fin de '
                        f'{period_label(fv["period"])}{" et " + ", ".join(later) if later else ""} non '
                        f'{"filmées" if later else "filmée"} ; score et statistiques des seuls moments filmés'
                        + ('' if no_time else ', temps en tête et périodes sans marquer mesurés jusqu\'à la fin de la vidéo'
                           + (' du dernier lien' if last else ''))
                        + '.</p>')
    fp = S.get('fin_video_fin_periode')
    if fp:  # P2-2671 : vidéo arrêtée à la fin de la dernière période codée : les périodes suivantes ne sont pas filmées
        later = [period_label(q) for q in fp.get('later_periods') or []]
        last = ' du dernier lien du match' if S.get('chronologie_liens') else ''
        many = len(later) > 1
        if fp.get('waiting'):
            banner_html += (f'<p class="sub warn" id="finVideoFinPeriode" style="margin:8px 0 0">Captures arrêtées à la fin de '
                            f'{period_label(fp["period"])} (dernière lecture du tableau : {period_label(fp["period"])} 0:00) : '
                            f'{", ".join(later)} pas encore {"mesurées" if many else "mesurée"} ({E(fp["waiting"])}) ; '
                            'score et statistiques des seuls moments capturés.</p>')
        else:
            banner_html += (f'<p class="sub warn" id="finVideoFinPeriode" style="margin:8px 0 0">Vidéo{last} arrêtée à la fin de '
                            f'{period_label(fp["period"])} (dernière lecture du tableau : {period_label(fp["period"])} 0:00) : '
                            f'{", ".join(later)} non {"filmées" if many else "filmée"} ; score et statistiques des '
                            f'seuls moments filmés (les actions de {"ces périodes" if many else "cette période"} ne '
                            'peuvent pas être codées depuis la vidéo).</p>')
    fu = S.get('fin_video_non_codee')
    if fu:  # P2-1535 : vidéo arrêtée dans une période filmée après la dernière période codée (partie ajoutée non codée)
        p_lab = period_label(fu['period'])
        filmed = ', '.join(period_label(q) for q in fu.get('filmed_uncoded') or [])
        later = [period_label(q) for q in fu.get('later_periods') or []]
        banner_html += (f'<p class="sub warn" id="finVideoNonCodee" style="margin:8px 0 0">Vidéo arrêtée à {p_lab} '
                        f'{_mmss(fu["clock"])} (dernière lecture du tableau), après la dernière période codée '
                        f'({period_label(fu["last_coded"])}) : '
                        + (f'{filmed} et début de {p_lab} filmés mais non codés ' if filmed else
                           f'début de {p_lab} filmé mais non codé ')
                        + f'(score et actions de ces moments absents des statistiques) ; fin de {p_lab}'
                        f'{" et " + ", ".join(later) if later else ""} non {"filmées" if later else "filmée"}.</p>')
    ov = S.get('codage_apres_video')
    if ov:  # P2-1536 : vidéo arrêtée pendant le temps codé, codage poursuivi au-delà
        goals_txt = f" (dont {nb(ov['buts'], 'but')})" if ov.get('buts') else ''
        banner_html += (f'<p class="sub warn" id="codageApresVideo" style="margin:8px 0 0">Vidéo arrêtée à '
                        f'{period_label(ov["period"])} {_mmss(ov["clock"])} (dernière lecture du tableau), mais le codage '
                        f'continue après : {nb(ov["actions"], "action codée", "actions codées")} plus tard{goals_txt}, '
                        f'pendant des moments non filmés ({_mmss(ov.get("non_filme") or 0)} de jeu non filmé de l\'arrêt de la '
                        f'vidéo à la fin de {period_label(ov.get("last_period") or ov["period"])}, dernière période codée) : ces actions sont comptées mais ne peuvent pas être vérifiées par la vidéo ni par le tableau '
                        f'de score.</p>')
    laps = S.get('fichiers_recouvrement')
    if laps:  # P1-1534 : même passage filmé deux fois (ex. la même partie importée deux fois), dit aussi ici
        def _lap(o):
            try:
                a, b = o['parts'][:2]
                na, nb = (list(o.get('names') or []) + ['', ''])[:2]
                if o.get('method') == 'earlier':  # P1-2201 : passage d'un fichier plus ancien que le précédent
                    return (f'le fichier {int(b)}{f" ({E(nb)})" if nb else ""} remontre un passage déjà filmé dans le '
                            f'fichier {int(a)}{f" ({E(na)})" if na else ""} (environ {_mmss(float(o["seconds"]))} de ce '
                            f'fichier ; même partie importée deux fois ?)')
                if o.get('kind') == 'youtube':  # P1-1544 : liens YouTube d'un même match qui se recouvrent
                    return (f'la vidéo {int(b)} reprend environ {_mmss(float(o["seconds"]))} avant la fin de la vidéo '
                            f'{int(a)}' + (f' (elle reprend dès le début de la vidéo {int(a)} : même vidéo capturée deux '
                                           f'fois ?)' if o.get('from_start') else ''))  # P3-2220
                return (f'le fichier {int(b)}{f" ({E(nb)})" if nb else ""} reprend environ {_mmss(float(o["seconds"]))} '
                        f'avant la fin du fichier {int(a)}{f" ({E(na)})" if na else ""}'
                        + (f' (il reprend dès le début du fichier {int(a)} : même partie importée deux fois ?)'
                           if o.get('from_start') else ''))  # P3-2212
            except (KeyError, TypeError, ValueError, IndexError):
                return ''
        laps_txt = ' ; '.join(t for t in map(_lap, laps) if t)
        methods = {o.get('method') == 'reversal' for o in laps if o.get('method') != 'earlier'}
        how = ('chrono du tableau qui recule à la jonction' if methods == {True}
               else 'même chrono du tableau lu dans les deux' if methods in ({False}, set())  # P2-1542, P1-2201
               else 'même chrono du tableau lu dans les deux, ou chrono qui recule à la jonction')  # P3-1548
        if laps_txt:
            yt = all(o.get('kind') == 'youtube' for o in laps)
            coded_any = bool(events) or bool((S.get('qualite') or {}).get('evenements'))
            banner_html += (f'<p class="sub warn" id="fichiersRecouvrement" style="margin:8px 0 0">'
                            f'{"Vidéos YouTube" if yt else "Fichiers vidéo"} qui se '
                            f'recouvrent ({how}) : {laps_txt}. Ce passage est filmé deux '
                            + ('fois (la vidéo suivante reprend avant la fin de la précédente) : ' if yt else
                               'fois (enregistrements qui se chevauchent, ou même partie importée deux fois) : ')
                            + (f'ses lectures du tableau ne servent pas aux contrôles '
                               f'du codage ; une action codée dans les deux {"vidéos" if yt else "fichiers"} avec les mêmes valeurs '
                               f'n’est comptée qu’une fois '
                               f'(dit à l’import), comme un but, une exclusion, un penalty ou un temps mort codé avec un chrono '
                               f'décalé d’1 ou 2 s ; mais une autre action codée avec un chrono différent, ou toute action codée '
                               f'avec une joueuse différente, serait comptée deux fois — '
                               f'à vérifier.</p>' if coded_any else
                               # P3-2090 (sonde 649) : aucun codage (feuille / tableau d'équipes seuls) : le doublon d'actions
                               # codées ne concerne rien ; seules les lectures du passage revu sont écartées.
                               'ses lectures du tableau ne servent pas aux contrôles (aucune action codée pour ce match : '
                               'rien n’y est compté deux fois).</p>'))
    cap = S.get('captures_youtube_hors_fichier')
    if cap:  # P2-1547 : périodes lues sur la capture du lien YouTube, absentes du fichier vidéo importé qui le remplace
        def _q(qs):
            return ', '.join(period_label(int(q)) for q in qs)
        pieces = []
        for p in cap.get('parts') or []:
            try:
                a, b = p['last_score']
                pieces.append(f'partie {int(p["part"])} du lien : {_q(p["periods"])} lue{"s" if len(p["periods"]) > 1 else ""} '
                              f'au tableau, dernier score lu {int(a)}–{int(b)} en {period_label(int(p["last_period"]))}')
            except (KeyError, TypeError, ValueError):
                continue
        many = len(cap['periods']) > 1
        ces = 'ces périodes' if many else 'cette période'
        coded = cap.get('periodes_codees') or []
        tail = (f' Les actions codées en {_q(coded)} sont comptées ici, mais ne peuvent être vérifiées ni par la vidéo ni '
                'par le tableau de score (la capture du lien n’est pas reprise : chronologies différentes, jamais '
                'fusionnées).' if coded else
                f' Aucune action de {ces} n’est codée : elles manquent aux statistiques (les coder dans « Coder le match », '
                'ou ajouter leur vidéo au fichier).')
        banner_html += (f'<p class="sub warn" id="capturesYoutubeHorsFichier" style="margin:8px 0 0">'
                        f'Capture{"s" if len(pieces) > 1 else ""} du lien YouTube non reprise{"s" if len(pieces) > 1 else ""} '
                        f'({E(" ; ".join(pieces))}) : le fichier vidéo importé remplace le lien et ne filme pas {ces} '
                        f'({_q(cap["periods"])}).{tail}</p>')
    holes = S.get('trous_video_sans_but')
    if holes:  # P2-1501 : morceau du match absent de la vidéo (score inchangé au tableau), aucune action codée dedans
        many = len(holes) > 1
        banner_html += (f'<p class="sub warn" id="morceauxNonFilmes" style="margin:8px 0 0">'
                        f'{"Morceaux" if many else "Morceau"} du match absent{"s" if many else ""} de la vidéo : '
                        + ', '.join(f'{_gap_span(g)} ({_gap_len(g)})' for g in holes)
                        + f' ; score inchangé au tableau avant et après, mais aucune action de ces moments n\'est codée '
                        '(tirs, fautes, exclusions non mesurés pendant ce temps).</p>')
    score_txt = (f"{'?' if 'A' in uncoded else A['buts']} – {'?' if 'B' in uncoded else B['buts']}" if goals_known
                 else '– – –')  # P1-244, P1-245
    if not goals_known and not events and meta.get('score_feuille'):
        # P2-275 : aucune action codée, feuille de totaux importée : buts = somme des lignes de joueuses de la feuille
        score_txt = (f'{E(meta["score_feuille"])} <span class="sub" id="scoreFeuille" style="font-size:13px;'
                     f'font-weight:400">{E(meta.get("score_feuille_source") or "feuille de totaux")}'
                     f'{" · à vérifier" if meta.get("score_feuille_doute") else ""}</span>')  # P1-2421
    if uncoded:
        banner_html = (f'<p class="sub warn" id="equipeNonCodee" style="margin:8px 0 0">'
                       + E(' et '.join(S['noms'][T] for T in uncoded)) + ' : aucune action codée (codage d\'une seule équipe) '
                       + ''.join(f'— seules les fautes / temps morts {de(S["noms"][T])} le sont (aucun tir ni aucune possession) '
                                 for T in (S.get('equipes_non_codees_fautes') or []))
                       + '— score, buts encaissés, supériorités / infériorités et arrêts de la gardienne adverse non mesurés.</p>'
                       ) + banner_html
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><style>{CSS}</style></head><body>
<header><div class="sub">{E(meta.get('competition', ''))} {E(_date_fr(meta.get('date', '')))} {E(meta.get('lieu', ''))}</div>
<div class="score"><span class="team"><span class="chip" style="background:var(--A)"></span>{E(A['nom'])}</span><span class="num">{score_txt}</span>
<span class="team"><span class="chip" style="background:var(--B)"></span>{E(B['nom'])}</span></div>{banner_html}</header>
<nav>{''.join(f'<a href="#{i}">{l}</a>' for i, l in nav)}</nav><main>{''.join(secs)}</main>
<footer>AquaMetric · rapport généré le {date.today():%d/%m/%Y}</footer><script>{SORT_JS}</script></body></html>"""
