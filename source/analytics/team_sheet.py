"""P2-506 : tableau de totaux PAR ÉQUIPE importé seul (récapitulatif officiel « Statistique | Granville | Lille »,
export « Tableur équipes » de l'appli, feuille « Équipe | Buts | Tirs | Exclusions | Q1… »).

Avant : refusé seul (« ce n'est pas un fichier action par action »), lu seulement pour contrôler le score d'un codage.
Lecture PURE (aucune base) : le score (et le score par période) vient de ``app_bridge.team_goal_sheet`` — exactement
la même lecture que le contrôle du score ; les autres indicateurs reconnus (mêmes noms de colonnes que la feuille de
totaux par joueuse : tirs, tirs cadrés, exclusions commises / provoquées, penalties, arrêts…) sont lus tels quels.

Règles de justesse : jamais converti en actions (aucune chronologie, aucun tireur, aucune position) ; case vide, « - »
ou illisible = indicateur NON LU pour cette équipe (jamais 0) ; incohérence (buts > tirs, cadrés > tirs, somme des
périodes ≠ score) dite « à vérifier », rien n'est corrigé ; « Passes » seul, « Total » ambigu : non lus.
"""
from __future__ import annotations

import csv
import json
import re

from analytics import box_score
from analytics.app_bridge import (_TEAM_SHEET_TEAM, _TOTAL_ROW, TEAM_TOTALS_FIRST_HEADERS, _canon_header, _decode,
                                  _norm_name, short_team_name, team_acronym, team_goal_sheet)

# Indicateurs d'équipe lus (hors buts, lus par ``team_goal_sheet``). Temps de jeu, +/-, passes reçues : propres à
# une joueuse, jamais lus pour une équipe.
TEAM_STATS = [s for s in box_score.STATS if s not in ('buts', 'minutes', 'passes_recues')]
_CELL = re.compile(r'^\d{1,3}$')


def _rows(text):
    lines = [l for l in str(text or '').lstrip('﻿').splitlines() if l.strip()]
    if not lines:
        return []
    try:
        delim = csv.Sniffer().sniff(lines[0], delimiters=',;\t').delimiter
    except csv.Error:
        delim = ','
    return list(csv.reader(lines, delimiter=delim))


def _side(team, aliases):
    team = (team or '').strip()
    if team.upper() in ('A', 'B'):
        return team.upper()
    return ((aliases or {}).get(_norm_name(team)) or short_team_name(team, aliases or {})
            or team_acronym(team, aliases or {}, prefix=True))  # P2-1311 ; P1-1342


def _value(cell, stat, side, out, unread):
    cell = (cell or '').strip()
    if box_score._empty_cell(cell):
        return
    if not _CELL.match(cell):
        unread.append(f"{box_score.LABELS.get(stat, stat)} ({side}) : « {cell[:20]} » illisible, non lu")
        return
    out.setdefault(side, {})[stat] = int(cell)


_GOAL_ROWS = {'buts', 'but', 'goals', 'goal', 'score', 'total', 'totaux', 'resultat', 'result', 'final', 'score_final'}


def _unknown_row(row, stat, shown):
    """Ligne chiffrée d'un tableau « Statistique | A | B » qui n'est ni un indicateur connu, ni le score, ni une période."""
    from analytics.app_bridge import period_from_name
    label = (row[0] if row else '').strip()
    if not label or stat in _GOAL_ROWS or period_from_name(label):
        return False
    return any(re.fullmatch(r'\d{1,3}', c) for c in shown)


def read_team_sheet(text, aliases=None):
    """Texte d'un tableau de totaux par équipe -> {'A': {stat: n}, 'B': {...}, 'periodes': {p: {'A', 'B'}},
    'non_lus': [...], 'verifier': [...]}, ou None si ce n'est pas un tel tableau (score illisible, équipes non
    reconnues, colonnes d'actions…). ``buts`` est toujours présent pour les deux équipes."""
    from analytics import team_layout, team_periods
    by_period = team_periods.read(text, aliases)
    if by_period:
        return by_period
    text = team_layout.normalize(text, aliases)
    goals = team_goal_sheet(text, aliases)
    if goals is None:
        return None
    table = _rows(text)
    out = {'A': {'buts': goals['A']}, 'B': {'buts': goals['B']}}
    unread = []
    halves = {}
    head = table[0] if table else []
    if head and _canon_header(head[0]) in TEAM_TOTALS_FIRST_HEADERS and len(head) == 3:
        sides = [_side(t, aliases) for t in head[1:]]
        seen = set()
        for row in table[1:]:
            stat = box_score._column(row[0] if row else '')
            if stat not in TEAM_STATS:
                shown = [c.strip() for c in row[1:3]]
                half = team_periods._HALF.fullmatch((row[0] or '').strip()) if len(shown) == 2 else None
                if half and all(re.fullmatch(r'\d{1,2}', c) for c in shown) and set(sides) == {'A', 'B'}:
                    # P2-1206 : « 1re mi-temps ; 5 ; 4 » (et le tableur de l'appli, réimporté) — avant : « indicateur non reconnu ».
                    p = 1 if half.group(1) or half.group(2) else 2
                    if p in halves:
                        halves[p] = None
                    else:
                        halves[p] = {T: int(c) for T, c in zip(sides, shown)}
                    continue
                if any(team_layout._FRACTION.fullmatch(c) for c in shown):  # P1-917 : avant, « Zone + ; 4/8 » disparaissait sans un mot
                    unread.append(f"« {(row[0] or '').strip()[:30]} » ({' / '.join(shown)}) non lu : écrire « Buts en supériorité » et « Tirs en "
                                  "supériorité » (ou la situation voulue) sur deux lignes")
                elif _unknown_row(row, stat, shown):
                    # P2-1198 : avant, « Supériorités ; 7 ; 5 », « Possessions »… disparaissaient sans un mot (le rapport
                    # disait ensuite « indicateur absent du tableau »).
                    label = (row[0] or '').strip()
                    if '%' in label:  # P2-1212 : taux (ex. « Réussite au tir % » des tableurs de l'appli) : recalculé, pas « non reconnu »
                        unread.append(f"« {label[:30]} » ({' / '.join(shown)}) : pourcentage non importé (taux recalculé à partir "
                                      "des totaux du tableau)")
                    else:
                        unread.append(f"« {label[:30]} » ({' / '.join(shown)}) : indicateur non reconnu, ignoré")
                continue
            if stat in seen:  # deux lignes pour le même indicateur : aucune retenue (jamais choisi)
                for T in ('A', 'B'):
                    out[T].pop(stat, None)
                unread.append(f"{box_score.LABELS.get(stat, stat)} : deux lignes, non lu")
                continue
            seen.add(stat)
            for i, T in enumerate(sides, start=1):
                _value(row[i] if i < len(row) else '', stat, T, out, unread)
    else:
        keys = [_canon_header(h) for h in head]
        t_col = next((i for i, k in enumerate(keys) if k in _TEAM_SHEET_TEAM), None)
        cols = {}
        for i, h in enumerate(head):
            stat = box_score._column(h)
            if i != t_col and stat in TEAM_STATS:
                if stat in cols.values():
                    cols = {j: s for j, s in cols.items() if s != stat}
                    unread.append(f"{box_score.LABELS.get(stat, stat)} : deux colonnes, non lu")
                    continue
                cols[i] = stat
        if t_col is not None:
            from analytics.app_bridge import period_from_name
            for i, h in enumerate(head):  # P2-1198 : colonne chiffrée non reconnue dite, jamais ignorée en silence
                if (i == t_col or i in cols or not (h or '').strip() or box_score._column(h) in TEAM_STATS
                        or box_score._column(h) in _GOAL_ROWS or period_from_name(h)):
                    continue
                if any(re.fullmatch(r'\d{1,3}', (row[i] if i < len(row) else '').strip()) for row in table[1:]):
                    unread.append(f"colonne « {h.strip()[:30]} » : indicateur non reconnu, ignoré")
            sides = [_side(row[t_col] if t_col < len(row) else '', aliases) for row in table[1:]]
            if cols and max(sides.count('A'), sides.count('B')) > 1:  # P0-922 : avant, la DERNIÈRE ligne (dernier quart) = le match
                unread.append("plusieurs lignes par équipe (une par quart ?) sans les quatre quarts : seuls les buts sont lus")
                cols = {}
            for row in table[1:]:
                team = row[t_col] if t_col < len(row) else ''
                if not any(c.strip() for c in row) or _TOTAL_ROW.match(team.strip()):
                    continue
                T = _side(team, aliases)
                if T not in ('A', 'B'):
                    continue
                for i, stat in cols.items():
                    _value(row[i] if i < len(row) else '', stat, T, out, unread)
    if goals.get('periodes'):
        out['periodes'] = {int(p): {'A': v['A'], 'B': v['B']} for p, v in goals['periodes'].items()}
    if halves:
        names = {1: '1re mi-temps', 2: '2e mi-temps'}
        if None in halves.values() or set(halves) != {1, 2}:
            unread.append('score par mi-temps non lu : ' + ('une mi-temps écrite deux fois' if None in halves.values()
                                                            else f"{names[3 - next(iter(halves))]} absente"))
        elif out.get('periodes'):
            unread.append('score par mi-temps non lu : le score par période est déjà donné')
        elif any(halves[1][T] + halves[2][T] != out[T]['buts'] for T in 'AB'):
            unread.append(f"score par mi-temps non lu : {halves[1]['A']} + {halves[2]['A']} – {halves[1]['B']} + {halves[2]['B']} "
                          f"≠ score {out['A']['buts']} – {out['B']['buts']}")
        else:
            out['mi_temps'] = halves
    out['non_lus'] = unread
    out['verifier'] = checks(out)
    return out


def checks(sheet):
    """Incohérences internes du tableau, dites « à vérifier » (rien n'est corrigé)."""
    out = []
    for T in ('A', 'B'):
        s = sheet.get(T) or {}
        if 'tirs' in s and s['buts'] > s['tirs']:
            out.append(f"équipe {T} : {s['buts']} buts pour {s['tirs']} tirs (buts > tirs)")
        if 'tirs' in s and 'tirs_cadres' in s and s['tirs_cadres'] > s['tirs']:
            out.append(f"équipe {T} : {s['tirs_cadres']} tirs cadrés pour {s['tirs']} tirs")
        if 'tirs_cadres' in s and s['buts'] > s['tirs_cadres']:
            out.append(f"équipe {T} : {s['buts']} buts pour {s['tirs_cadres']} tirs cadrés")
        for made, tried in (('buts_sup', 'tirs_sup'), ('buts_pen', 'tirs_pen'), ('buts_ca', 'tirs_ca'),
                            ('duels_gagnes', 'duels'), ('passes_reussies', 'passes_tot'),
                            ('relances_reussies', 'relances')):
            if made in s and tried in s and s[made] > s[tried]:
                out.append(f"équipe {T} : {box_score.LABELS[made]} {s[made]} > {box_score.LABELS[tried]} {s[tried]}")
        # P2-1421 : buts (tirs) en supériorité + penalty + contre-attaque > buts (tirs) de l'équipe : une seule situation par but
        for kind in ('buts', 'tirs'):
            parts = [s[f'{kind}_{k}'] for k in ('sup', 'pen', 'ca') if isinstance(s.get(f'{kind}_{k}'), int)]
            if parts and isinstance(s.get(kind), int) and sum(parts) > s[kind]:
                out.append(f"équipe {T} : {kind} en supériorité / sur penalty / en contre-attaque = {sum(parts)}, plus que les "
                           f"{s[kind]} {kind} de l'équipe (une seule situation par {kind[:-1]})")
    # P1-1419 : contrôles croisés entre les deux équipes (comme la feuille par joueuse, P1-1414 / P1-1418) ; avant, acceptés
    # sans un mot. Arrêts + buts adverses > tirs adverses (chaque arrêt et chaque but est un tir) ; passes décisives > buts ;
    # exclusions provoquées > exclusions commises adverses ; penalties obtenus > concédés adverses ; sprints > 4.
    for T, O in (('A', 'B'), ('B', 'A')):
        s, o = sheet.get(T) or {}, sheet.get(O) or {}
        if 'arrets' in s and 'tirs' in o and isinstance(o.get('buts'), int) and s['arrets'] + o['buts'] > o['tirs']:
            out.append(f"équipe {T} : {s['arrets']} arrêts + {o['buts']} buts adverses = {s['arrets'] + o['buts']} tirs subis, "
                       f"plus que les {o['tirs']} tirs de l'équipe {O} (chaque arrêt et chaque but est un tir) ; % d'arrêts non fiable")
        if 'passes_dec' in s and isinstance(s.get('buts'), int) and s['passes_dec'] > s['buts']:
            out.append(f"équipe {T} : {s['passes_dec']} passes décisives pour {s['buts']} buts (chaque passe décisive mène à un but)")
        for left, right in (('excl_provoquees', 'exclusions'), ('penalties_obtenus', 'penalties_concedes')):
            if left in s and right in o and s[left] > o[right]:
                out.append(f"équipe {T} : {box_score.FULL_LABELS[left]} {s[left]} > {box_score.FULL_LABELS[right]} "
                           f"de l'équipe {O} {o[right]}")
        # P1-1420 : penalties tirés (ou marqués) > penalties concédés adverses ; buts en supériorité > exclusions commises adverses
        pen = 'tirs_pen' if 'tirs_pen' in s else ('buts_pen' if 'buts_pen' in s else None)
        if pen and 'penalties_concedes' in o and s[pen] > o['penalties_concedes']:
            out.append(f"équipe {T} : {box_score.FULL_LABELS[pen]} {s[pen]} > {box_score.FULL_LABELS['penalties_concedes']} "
                       f"de l'équipe {O} {o['penalties_concedes']} (séance de tirs au but comptée ?)")
        if 'buts_sup' in s and 'exclusions' in o and s['buts_sup'] > o['exclusions']:
            out.append(f"équipe {T} : {box_score.FULL_LABELS['buts_sup']} {s['buts_sup']} > {box_score.FULL_LABELS['exclusions']} "
                       f"de l'équipe {O} {o['exclusions']} (un but met fin à l'exclusion, sauf brutalité)")
    sprints = [(sheet.get(T) or {}).get('sprints') for T in ('A', 'B')]
    if any(v is not None for v in sprints) and sum(v or 0 for v in sprints) > 4:
        out.append(f"{sum(v or 0 for v in sprints)} sprints gagnés au total, plus que les 4 périodes (un sprint par période ; "
                   f"prolongations : un par période de prolongation)")
    per = sheet.get('periodes') or {}
    if per and all(p in per for p in (1, 2, 3, 4)):
        for T in ('A', 'B'):
            total = sum(v[T] for v in per.values())
            if total != sheet[T]['buts']:
                out.append(f"équipe {T} : somme des buts par période {total} ≠ score {sheet[T]['buts']}")
    return out


def is_team_sheet(raw, aliases=None):
    """Vrai si le fichier (octets ou texte) est un tableau de totaux par équipe lisible."""
    try:
        return read_team_sheet(_decode(raw), aliases) is not None
    except Exception:
        return False


def to_json(sheet):
    halves = {'mi_temps': {str(p): v for p, v in sheet['mi_temps'].items()}} if sheet.get('mi_temps') else {}
    return json.dumps({'A': sheet['A'], 'B': sheet['B'], **halves, 'periodes': {str(p): v for p, v in
                                                                       (sheet.get('periodes') or {}).items()},
                       'non_lus': sheet.get('non_lus') or [], 'verifier': sheet.get('verifier') or []},
                      ensure_ascii=False)


def from_json(text):
    try:
        data = json.loads(text or '')
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or 'A' not in data or 'B' not in data:
        return None
    data['periodes'] = {int(p): v for p, v in (data.get('periodes') or {}).items()}
    if data.get('mi_temps'):
        data['mi_temps'] = {int(p): v for p, v in data['mi_temps'].items()}
    return data


def score(sheet):
    return f"{sheet['A']['buts']} – {sheet['B']['buts']}" if sheet else ''


def comparison_html(sheet, names):
    """Comparatif d'équipes d'après le tableau importé : une ligne par indicateur fourni ; « – » = non fourni pour
    cette équipe (jamais 0). Réussite au tir = buts / tirs seulement si l'équipe donne ses tirs (> 0)."""
    if not sheet:
        return ''
    from analytics.report import cmp_row
    from analytics.rounding import half_up
    stats = ['buts'] + [s for s in TEAM_STATS if s in sheet['A'] or s in sheet['B']]
    rows = [cmp_row(box_score.FULL_LABELS.get(s, box_score.LABELS[s]), sheet['A'].get(s), sheet['B'].get(s))
            for s in stats]

    def rate(T):
        s = sheet[T]
        return half_up(100 * s['buts'] / s['tirs']) if s.get('tirs') else None
    ra, rb = rate('A'), rate('B')
    if ra is not None or rb is not None:
        rows.insert(stats.index('tirs') + 1 if 'tirs' in stats else len(rows),
                    cmp_row('Réussite au tir %', ra, rb, lambda v: f'{v:g} %'.replace('.', ',')))

    def save_rate(T):  # P2-1211 : même calcul que les points clés (P2-1199) : arrêts / (arrêts + buts adverses)
        O = 'B' if T == 'A' else 'A'
        if 'arrets' not in sheet[T]:
            return None
        faced = sheet[T]['arrets'] + sheet[O]['buts']
        return half_up(100 * sheet[T]['arrets'] / faced) if faced else None
    sa, sb = save_rate('A'), save_rate('B')
    if sa is not None or sb is not None:
        rows.insert(stats.index('arrets') + 1 + (1 if ra is not None or rb is not None else 0),
                    cmp_row("Arrêts % (arrêts / (arrêts + buts de l'adversaire))", sa, sb, lambda v: f'{v:g} %'.replace('.', ',')))
    return ('<div id="cmpTableauEquipes"><p class="sub">D\'après le tableau de totaux par équipe importé (tel qu\'importé, '
            'sans chronologie ni joueuses) — « – » : indicateur absent du tableau pour cette équipe, jamais remplacé '
            'par zéro.</p>' + ''.join(rows) + '</div>')


def key_points(sheet, names):
    """P2-1199 : « Points clés » d'un rapport dont la seule donnée est un tableau d'équipes (avant : « Pas assez de
    données codées » au-dessus d'un comparatif rempli). Seulement ce que le tableau établit : réussite au tir
    (buts / tirs, tirs donnés et ≥ buts) et % d'arrêts (arrêts / (arrêts + buts adverses), arrêts donnés). Rien de daté."""
    from html import escape as E
    from analytics.rounding import half_up
    if not sheet:
        return []
    out, rates, saves = [], [], []
    for T, O in (('A', 'B'), ('B', 'A')):
        s = sheet[T]
        if s.get('tirs') and s['buts'] <= s['tirs']:
            rates.append(f"{E(names[T])} {half_up(100 * s['buts'] / s['tirs'])} % ({s['buts']}/{s['tirs']})")
        if 'arrets' in s and s['arrets'] + sheet[O]['buts'] > 0:
            faced = s['arrets'] + sheet[O]['buts']
            saves.append(f"{E(names[T])} {half_up(100 * s['arrets'] / faced)} % ({s['arrets']}/{faced})")
    if rates:
        out.append('Réussite au tir : ' + ', '.join(rates) + '.')
    if saves:
        out.append('Arrêts % (arrêts / (arrêts + buts encaissés)) : ' + ', '.join(saves) + '.')
    if out:
        out[-1] += " (Tableau d'équipes importé, sans chronologie.)"
    return out


def complete_goals(goals, sheet):
    """P0-926 : buts par équipe de la feuille par joueuse ({'A', 'B'}), complétés par le tableau d'équipes du même import quand il en compte
    DAVANTAGE (buts codés sans joueuse) ; avant, le score perdait ces buts. Tableau plus petit : la feuille est gardée."""
    if not sheet:
        return goals
    return {T: sheet[T]['buts'] if goals.get(T) is None or sheet[T]['buts'] > goals[T] else goals[T] for T in ('A', 'B')}


def box_gaps(sheet, rows, names=None, more_goals=False, coded=None):
    """P1-1214 : écarts entre le tableau d'équipes et la feuille par joueuse importés pour le même match (somme des lignes de
    joueuses), dits « à vérifier » — rien n'est corrigé. Avant : la réussite au tir des points clés (feuille, 6/13) et
    celle du tableau (6/15) se contredisaient sans un mot, et « Aucune incohérence détectée ». Un indicateur n'est comparé
    que si TOUTES les lignes de l'équipe le donnent (colonne partielle : somme incomplète, pas un écart). Buts : seul un
    tableau qui en compte MOINS que la feuille est signalé (davantage = buts sans joueuse, déjà dit, P2-1210).

    P3-1691 : ``more_goals`` (section « Tableau de totaux par équipe importé » de la page Statistiques, où P2-1210 n'est
    pas affiché quand le match est codé) : un tableau qui compte PLUS de buts que la feuille le dit aussi (« 1 but de cette
    équipe sans joueuse sur la feuille »).

    P3-2730 : ``coded`` (buts codés par équipe, {'A', 'B'}) : quand le codage compte exactement comme la feuille, ces buts « sans
    joueuse » ne sont pas codés non plus — le dire (« mais le codage en compte aussi 2, comme la feuille : but absent du codage
    aussi, ou tableau à vérifier ») au lieu de laisser croire le tableau sûr."""
    if not sheet or not rows:
        return []
    names = names or {'A': 'A', 'B': 'B'}
    out = []
    for stat in ['buts'] + TEAM_STATS:
        gaps = []
        for T in ('A', 'B'):
            mine = [r for r in rows if r.get('equipe') == T]
            if stat not in sheet[T] or not mine or not all(stat in r for r in mine):
                continue
            total = sum(r[stat] for r in mine)
            if total == sheet[T][stat]:
                continue
            if stat == 'buts' and sheet[T][stat] > total:
                if more_goals:
                    n = sheet[T][stat] - total
                    like = (isinstance(coded, dict) and isinstance(coded.get(T), (int, float))
                            and not isinstance(coded.get(T), bool) and int(coded[T]) == total)
                    gaps.append(f"{names[T]} {sheet[T][stat]} dans le tableau, {total} sur la feuille par joueuse "
                                f"({n} but{'s' if n > 1 else ''} de cette équipe sans joueuse sur la feuille)"
                                + (f" — mais le codage en compte aussi {total}, comme la feuille : "
                                   f"but{'s' if n > 1 else ''} absent{'s' if n > 1 else ''} du codage aussi, ou tableau à vérifier"
                                   if like else ""))
                continue
            gaps.append(f"{names[T]} {sheet[T][stat]} dans le tableau, {total} sur la feuille par joueuse")
        if gaps:
            out.append(f"{box_score.FULL_LABELS.get(stat, box_score.LABELS.get(stat, stat))} : " + " ; ".join(gaps))
    return out


_TEAM_LETTER = re.compile(r"(?:\bl'|\b)équipe ([AB])\b")


def named_notes(notes, names):
    """P3-1561 : contrôles « équipe A : … de l'équipe B 1 » écrits avec le code interne de l'équipe ; le rapport montre
    son nom (« Granville : … de Lille 1 »), comme partout ailleurs. ``names`` : {'A': nom, 'B': nom}."""
    if not names:
        return list(notes or [])
    return [_TEAM_LETTER.sub(lambda m: str(names.get(m.group(1)) or m.group(0)), str(n)) for n in notes or []]


def periods_text(sheet, names):
    per = sheet.get('periodes') or {}
    if not per and sheet.get('mi_temps'):  # P2-1203 : tableau par mi-temps (score par quart inconnu)
        return (f"Score par mi-temps ({names['A']} – {names['B']}) : "
                + ' · '.join(f"{'1re' if p == 1 else '2e'} mi-temps {v['A']} – {v['B']}" for p, v in sorted(sheet['mi_temps'].items())))
    if not per:
        return ''
    parts = [f"{'P' + str(p) if p <= 4 else 'Prol. ' + str(p - 4)} {v['A']} – {v['B']}" for p, v in sorted(per.items())]
    return f"Score par période ({names['A']} – {names['B']}) : " + ' · '.join(parts)


def _label(stat):
    """Libellé lisible ET relu à l'identique au réimport (sinon la clé de l'appli, ex. « buts_sup »)."""
    for label in (box_score.FULL_LABELS.get(stat), box_score.LABELS.get(stat), stat):
        if label and box_score._column(label) == stat:
            return label
    return stat


def teams_csv(sheet, names):
    """P2-509 : tableau d'équipes importé -> tableur « indicateur | A | B » (relu à l'identique par ``read_team_sheet``) ;
    cellule vide = indicateur absent du tableau pour cette équipe, jamais 0."""
    from analytics.stats_export import _csv
    out = [['indicateur', names['A'], names['B']], ['Buts', str(sheet['A']['buts']), str(sheet['B']['buts'])]]
    for s in TEAM_STATS:
        if s in sheet['A'] or s in sheet['B']:
            out.append([_label(s)] + [str(sheet[T][s]) if s in sheet[T] else '' for T in ('A', 'B')])
    for p, v in sorted((sheet.get('periodes') or {}).items()):
        out.append([f'P{p}' if p <= 4 else f'Prolongation {p - 4}', str(v['A']), str(v['B'])])
    if not sheet.get('periodes'):  # P2-1206 : score par mi-temps, relu au réimport
        for p, v in sorted((sheet.get('mi_temps') or {}).items()):
            out.append(['1re mi-temps' if p == 1 else '2e mi-temps', str(v['A']), str(v['B'])])
    return _csv(out)


def merge(named_sheets):
    """P2-511 : plusieurs tableaux de totaux par équipe d'un MÊME match (récapitulatif officiel + tableur de l'appli,
    tableau des tirs + tableau des exclusions…) -> (tableau réuni, None), ou (None, raison) si les scores diffèrent
    (tableaux par période ou d'un autre match : jamais additionnés ni choisis).

    Un indicateur donné par plusieurs tableaux avec la même valeur est gardé ; avec des valeurs différentes, il n'est
    PAS lu (dit « non lu », jamais choisi) ; score par période : même règle, période par période."""
    named_sheets = [(str(n), s) for n, s in named_sheets if s]
    if not named_sheets:
        return None, 'aucun tableau'
    scores = {(s['A']['buts'], s['B']['buts']) for _, s in named_sheets}
    if len(scores) > 1:
        detail = ', '.join(f"{n} {score(s)}" for n, s in named_sheets)
        return None, (f"scores différents entre les tableaux d'équipes ({detail}) : tableaux de périodes ou d'un "
                      "autre match ? Rien n'est additionné ni choisi : pour des tableaux par période, déclarer la période de "
                      "chaque fichier ; sinon importer un seul tableau du match complet.")
    out = {'A': {}, 'B': {}}
    unread = []
    for T in ('A', 'B'):
        stats = []
        for _, s in named_sheets:
            stats += [k for k in s[T] if k not in stats]
        for stat in stats:
            vals = [(n, s[T][stat]) for n, s in named_sheets if stat in s[T]]
            if len({v for _, v in vals}) == 1:
                out[T][stat] = vals[0][1]
            else:
                unread.append(f"{box_score.LABELS.get(stat, stat)} ({T}) : "
                              + ', '.join(f"{v} dans {n}" for n, v in vals) + ', non lu')
    periods = {}
    for p in sorted({p for _, s in named_sheets for p in (s.get('periodes') or {})}):
        vals = [(n, (s['periodes'][p]['A'], s['periodes'][p]['B'])) for n, s in named_sheets
                if p in (s.get('periodes') or {})]
        if len({v for _, v in vals}) == 1:
            periods[p] = {'A': vals[0][1][0], 'B': vals[0][1][1]}
        else:
            unread.append(f"score de la période {p} : " + ', '.join(f"{a} – {b} dans {n}" for n, (a, b) in vals)
                          + ', non lu')
    if periods:
        out['periodes'] = periods
    for n, s in named_sheets:
        unread += [f"{n} : {u}" for u in s.get('non_lus') or []]
    out['non_lus'] = unread
    out['verifier'] = checks(out)
    return out, None


PERIOD_LABELS = {1: 'P1', 2: 'P2', 3: 'P3', 4: 'P4', 5: 'Prolongation 1', 6: 'Prolongation 2'}


def parse_declared_periods(values):
    """P2-513 : déclarations « nom_du_fichier=période » (une par fichier, envoyées par le formulaire) -> {nom: période}.
    Vide = match complet (non déclaré). Période hors 1–6, fichier déclaré deux fois avec deux périodes : ValueError."""
    out = {}
    for item in values or []:
        item = str(item or '').strip()
        if not item or '=' not in item:
            continue
        name, _, p = item.rpartition('=')
        name, p = name.strip(), p.strip()
        if not name or not p:
            continue
        if not p.isdecimal() or int(p) not in PERIOD_LABELS:
            raise ValueError(f"période déclarée « {p[:10]} » pour {name[:80]} : P1 à P4 ou prolongation 1 / 2 attendues.")
        if name in out and out[name] != int(p):
            raise ValueError(f"{name[:80]} : deux périodes déclarées pour le même fichier.")
        out[name] = int(p)
    return out


def sum_periods(declared):
    """P2-513 : tableaux d'équipes PAR PÉRIODE déclarée (un fichier par période, scores partiels) -> (tableau du match,
    None), ou (None, raison).

    Rien n'est additionné sans période déclarée : ``declared`` = [(nom, période, tableau lu)]. Plusieurs fichiers pour
    une même période sont d'abord réunis (``merge`` : même score exigé). Les 4 périodes doivent être présentes (les
    prolongations sont facultatives, une prolongation 2 sans prolongation 1 est refusée) : une période manquante n'est
    jamais remplacée par zéro. Buts : somme des périodes (score par période = score de chaque tableau). Autre
    indicateur : additionné seulement s'il est donné pour TOUTES les périodes (sinon non lu, dit). Un tableau de période
    qui détaille lui-même d'autres périodes est refusé (période déclarée contredite)."""
    by_period = {}
    for name, p, sheet in declared:
        if not sheet:
            continue
        other = [q for q in (sheet.get('periodes') or {}) if q != p]
        if other:
            return None, (f"{name} : déclaré {PERIOD_LABELS[p]} mais il détaille aussi "
                          + ', '.join(PERIOD_LABELS.get(q, str(q)) for q in sorted(other))
                          + " — est-ce un tableau du match complet ? Rien n'est additionné.")
        by_period.setdefault(p, []).append((name, sheet))
    if not by_period:
        return None, 'aucun tableau de période'
    missing = [PERIOD_LABELS[p] for p in (1, 2, 3, 4) if p not in by_period]
    if 6 in by_period and 5 not in by_period:
        missing.append(PERIOD_LABELS[5])
    if missing:
        return None, ("tableaux d'équipes par période : " + ', '.join(missing) + " manquante(s). Rien n'est "
                      "additionné (une période absente n'est jamais comptée zéro) : importer un tableau pour chaque "
                      "période, ou un seul tableau du match complet.")
    sheets = {}
    unread = []
    for p, items in sorted(by_period.items()):
        if len(items) == 1:
            sheets[p] = items[0][1]
        else:
            merged, why = merge(items)
            if merged is None:
                return None, f"{PERIOD_LABELS[p]} : {why}"
            sheets[p] = merged
        unread += [f"{PERIOD_LABELS[p]} — {u}" for u in sheets[p].get('non_lus') or []]
    out = {'A': {}, 'B': {}}
    for T in ('A', 'B'):
        out[T]['buts'] = sum(s[T]['buts'] for s in sheets.values())
        stats = []
        for s in sheets.values():
            stats += [k for k in s[T] if k != 'buts' and k not in stats]
        for stat in stats:
            absent = [PERIOD_LABELS[p] for p, s in sorted(sheets.items()) if stat not in s[T]]
            if absent:
                unread.append(f"{box_score.LABELS.get(stat, stat)} ({T}) : absent de " + ', '.join(absent)
                              + ', non additionné')
            else:
                out[T][stat] = sum(s[T][stat] for s in sheets.values())
    out['periodes'] = {p: {'A': s['A']['buts'], 'B': s['B']['buts']} for p, s in sorted(sheets.items())}
    out['non_lus'] = unread
    out['verifier'] = checks(out) + [f"{PERIOD_LABELS[p]} — {c}" for p, s in sorted(sheets.items())
                                     for c in s.get('verifier') or []]
    return out, None


# P2-795 : indicateurs du tableau d'équipes comparés au codage (équipe T) : (libellé, test sur une action, équipe dont
# l'action compte : 'T' = l'équipe elle-même, 'O' = l'adversaire, ex. exclusions provoquées = exclusions adverses).
_CODED = {
    'tirs': ('tir', lambda e: True, 'T'),
    'tirs_cadres': ('tir', lambda e: e.get('issue') in ('but', 'arret'), 'T'),
    'exclusions': ('exclusion', lambda e: True, 'T'),
    'excl_provoquees': ('exclusion', lambda e: True, 'O'),
    'penalties_concedes': ('penalty_concede', lambda e: True, 'T'),
    'penalties_obtenus': ('penalty_concede', lambda e: True, 'O'),
    'arrets': ('tir', lambda e: e.get('issue') == 'arret', 'O'),
    'interceptions': ('interception', lambda e: True, 'T'),
    'pertes': ('perte', lambda e: True, 'T'),
}


_REFILMED_WHAT = {'tir': ('tir', 'tirs'), 'exclusion': ('exclusion', 'exclusions'),
                  'penalty_concede': ('penalty concédé', 'penalties concédés'),
                  'interception': ('interception', 'interceptions'), 'perte': ('perte de balle', 'pertes de balle')}


def _refilmed_note(etype, n):
    """P3-1631 : renvoi à la fusion à l'import d'actions du passage filmé deux fois (parties vidéo qui se recouvrent)."""
    one, many = _REFILMED_WHAT.get(etype, (etype, etype))
    return (f" ({n} {one if n == 1 else many} de cette équipe {'codée' if n == 1 else 'codées'} dans deux parties vidéo qui "
            f"se recouvrent {'a été comptée' if n == 1 else 'ont été comptées'} une seule fois à l'import, comme le "
            f"même passage filmé deux fois : si c'étaient deux actions distinctes, l'écart peut venir de là)")


def coding_gaps(sheet, events, names=None, refilmed=None):
    """P2-795 : écarts entre les indicateurs du tableau de totaux par équipe et les actions codées (hors tirs au but),
    dits « à vérifier » — rien n'est corrigé, ni le tableau ni le codage. Un indicateur n'est comparé que si le codage
    contient ce type d'action et que l'équipe dont les actions comptent a au moins une action codée (codage d'une seule
    équipe : l'autre n'est pas déclarée « 0 »). Buts : contrôlés à part (score).
    ``refilmed`` : {(type, équipe): n} actions fusionnées au dernier import (même action codée dans deux parties vidéo qui
    se recouvrent, P1-1541) : renvoi dit à côté d'un écart où le tableau compte plus que le codage (P3-1631)."""
    if not sheet or not events:
        return []
    names = names or {'A': 'A', 'B': 'B'}
    other = {'A': 'B', 'B': 'A'}
    types = {e.get('type') for e in events}
    active = {e.get('equipe') for e in events}
    # P2-1216 : équipe dont seuls les buts sont codés (tirs manqués non codés, ou rejetés à l'import) : le rapport dit ses tirs
    # « non mesurés », l'écart « 13 dans le tableau, 2 codés » le précise maintenant (avant : comme un vrai décompte).
    from analytics.events import _goals_only_team
    shots = [e for e in events if e.get('type') == 'tir']
    misses_known = any(e.get('issue') != 'but' for e in shots)
    goals_only = {T: any(e.get('equipe') == T for e in shots) and (not misses_known or _goals_only_team(shots, T))
                  for T in ('A', 'B')}
    out = []
    for stat, (etype, test, whose) in _CODED.items():
        if etype not in types or not any(stat in sheet[T] for T in ('A', 'B')):
            continue
        gaps = []
        for T in ('A', 'B'):
            src = T if whose == 'T' else other[T]
            if stat not in sheet[T] or src not in active:
                continue
            coded = sum(1 for e in events if e.get('type') == etype and e.get('equipe') == src and test(e))
            if coded != sheet[T][stat]:
                merged = int((refilmed or {}).get((etype, src)) or 0)  # P3-1631
                gaps.append(f"{names[T]} {sheet[T][stat]} dans le tableau, {coded} codé{'s' if coded > 1 else ''}"
                            + ((" (seuls les buts de " + names[src] + " sont codés : tirs manqués non codés)")
                               if etype == 'tir' and goals_only[src] else "")
                            + (_refilmed_note(etype, merged) if merged and coded < sheet[T][stat] else ""))
        if gaps:
            label = box_score.FULL_LABELS.get(stat, box_score.LABELS[stat])
            out.append(f"{label} : " + " ; ".join(gaps))
    return out
