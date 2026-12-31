"""P2-270 : cumul des statistiques codées / importées d'une équipe sur ses matchs (fiche équipe ``/teams/{id}``).

Chaque match codé (actions codées ou journal importé depuis des fichiers de stats) est lu avec les mêmes règles que le
tableur « équipes » du rapport statistique (``analytics.stats_export.teams_csv``) : cellule vide = non mesuré dans ce
match, jamais 0. Un total ne somme que les matchs où l'indicateur est mesuré (« k / n matchs ») ; la moyenne par match
divise par ces k matchs. Les pourcentages sont recalculés sur les sommes (buts / tirs des mêmes matchs…), jamais en
moyennant des pourcentages. Une valeur plancher (« ≥ ») n'est pas sommée (non mesurée). Un codage arrêté avant la fin
(période réglementaire manquante) est mis à part : ses comptes seraient sous-estimés.
"""
import csv
import io

from sqlalchemy import select

from analytics.rounding import half_up

MAX_MATCHES = 30


def _half_up_dec(v, decimals):
    """P2-459 : arrondi décimal moitié vers le haut (5 / 4 = 1,25 -> 1,3 ; round() donnait 1,2)."""
    f = 10 ** decimals
    return half_up(v * f) / f
# indicateur -> (numérateur, dénominateur, facteur) ; dénominateur ("adv", clé) = colonne de l'adversaire
RATIOS = {
    "pct_tir": ("buts", "tirs", 100),
    "pct_arrets": ("arrets", ("adv", "cadres"), 100),
    "sup_pct": ("sup_buts", "sup_occasions", 100),
    "buts_par_possession": ("buts", "possessions", 1),
    "duree_possession_moy": None,  # moyenne pondérée par les possessions (calcul à part)
}


def _num(text):
    text = (text or "").strip()
    if not text or text.startswith("≥"):
        return None
    try:
        v = float(text.replace(",", "."))
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def _rows(S):
    from analytics.stats_export import TEAM_ROWS, teams_csv
    lines = list(csv.reader(io.StringIO(teams_csv(S))))[1:]
    keys = [key for _, key, _ in TEAM_ROWS]
    return {k: (_num(r[1]), _num(r[2])) for k, r in zip(keys, lines) if len(r) >= 3}


# P2-273 : colonnes d'une feuille de totaux par joueuse (analytics.box_score) -> indicateurs d'équipe. Une colonne ne
# compte pour un match que si TOUTES les lignes de l'équipe la donnent (sinon total partiel = non mesuré).
BOX_TO_TEAM = {"buts": "buts", "tirs": "tirs", "tirs_cadres": "cadres", "arrets": "arrets", "pertes": "pertes", "interceptions": "interceptions",
               "contres": "contres", "excl_provoquees": "exclusions_obtenues", "exclusions": "exclusions_commises",
               "penalties_obtenus": "penalties_obtenus", "penalties_concedes": "penalties_concedes",
               "buts_sup": "sup_buts", "buts_ca": "contre_attaques_buts", "sprints": "sprints",
               "passes_dec": "passes_decisives"}


def _box_values(rows, side):
    """{clé d'équipe: (valeur, None)} d'après la feuille de totaux, côté ``side`` ; {} si l'équipe n'y figure pas."""
    mine = [r for r in rows if r.get("equipe") == side]
    if not mine:
        return {}
    out = {}
    for src, key in BOX_TO_TEAM.items():
        if all(src in r for r in mine):
            out[key] = (sum(r[src] for r in mine), None)
    b, t = out.get("buts", (None,))[0], out.get("tirs", (None,))[0]
    if b is not None and t:
        out["pct_tir"] = (half_up(100 * b / t), None)
    return out


def _box_only_matches(db, team, owner_id, exclude_ids, limit, unidentified=None, partial_out=None, doubt_out=None):
    from models import Match
    from match_stats_models import MatchBoxScore, MatchStatCoding
    from analytics import box_score
    from services.player_coded_stats import _side

    if limit <= 0:
        return []
    q = (select(Match).join(MatchBoxScore, MatchBoxScore.match_id == Match.id)
         .where(Match.owner_id == owner_id, Match.team_id == team.id, MatchBoxScore.player_count > 0))
    if exclude_ids:
        q = q.where(Match.id.notin_(list(exclude_ids)))
    out = []
    for m in db.scalars(q.order_by(Match.id.desc()).limit(limit)).all():
        box = db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == m.id))
        try:
            rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
        except Exception:
            continue
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        side = _side(m, coding, team.name)
        if side is None:  # P1-461 : équipe non reconnue (jamais « A » supposé)
            if unidentified is not None:
                unidentified.append(m.id)
            continue
        from services.player_coded_stats import _partial_sheet
        if _partial_sheet(db, m):  # P1-2392 : feuille d'une partie du match seulement (totaux de « Q1.csv ») : hors cumul, dit
            if partial_out is not None:
                partial_out.append(m.id)
            continue
        vals = _box_values(rows, side)
        sheet = _sheet_with_more_goals(db, m, rows, side)
        if vals and sheet:  # P0-926 : buts sans joueuse comptés par le tableau d'équipes du même import
            for key in ("tirs", "cadres", "pct_tir"):
                vals.pop(key, None)
            vals.update(sheet)
        if vals:
            dropped = _box_doubtful_keys(db, m, coding, rows, side)
            if dropped:  # P2-2430 : feuille incohérente (gardiennes, arrêts) : ses valeurs douteuses hors cumul, dit
                for key in dropped:
                    vals.pop(key, None)
                if doubt_out is not None:
                    doubt_out.append(m.id)
            if vals:
                out.append(vals)
    return out


# P2-2430 (lacune 682) : un match à feuille par joueuse incohérente était cumulé sans réserve (score 2 – 1 « à vérifier » partout
# ailleurs depuis P1-2421, arrêts « non fiables » depuis P1-2411). Ses buts (le score n'est pas sûr : les gardiennes adverses
# encaissent plus de buts que l'équipe n'en marque, ou l'inverse) et / ou ses arrêts (contrôle des gardiennes de l'équipe) ne sont
# plus sommés ; ses autres colonnes restent comptées. Rien n'est corrigé.
_GOAL_KEYS = ("buts", "pct_tir")
_SAVE_KEYS = ("arrets", "pct_arrets")


def _box_doubtful_keys(db, match, coding, rows, side):
    from analytics import box_score
    from match_stats_routes import _box_score_conceded_doubt, _names
    names = _names(match, coding)
    keys = []
    try:
        if _box_score_conceded_doubt(db, match, names):
            keys += _GOAL_KEYS
        label = dict(zip("AB", names))
        if any(n.startswith(f"{label[side]} :") for n in box_score.conceded_checks(rows, label)):
            keys += _SAVE_KEYS
    except Exception:
        return []
    return keys


def _sheet_with_more_goals(db, match, rows, side):
    from match_stats_models import MatchTeamSheet
    from analytics import team_sheet as team_sheet_mod
    row = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
    sheet = team_sheet_mod.from_json(row.sheet_json) if row else None
    named = sum(r.get("buts", 0) for r in rows if r.get("equipe") == side)
    return _sheet_values(sheet, side) if sheet and sheet[side]["buts"] > named else None


# P2-510 : indicateurs d'un tableau de totaux PAR ÉQUIPE importé seul (analytics.team_sheet) -> indicateurs d'équipe.
SHEET_TO_TEAM = {"buts": "buts", **BOX_TO_TEAM}


def _sheet_values(sheet, side):
    """{clé d'équipe: (valeur de l'équipe, valeur adverse)} d'après le tableau d'équipes, tel qu'importé ; un
    indicateur absent pour l'équipe = non mesuré (jamais 0). Réussite au tir et arrêts % recalculés sur le tableau."""
    other = "B" if side == "A" else "A"
    mine, adv = sheet.get(side) or {}, sheet.get(other) or {}
    out = {key: (mine[src], adv.get(src)) for src, key in SHEET_TO_TEAM.items() if mine.get(src) is not None}
    if mine.get("tirs"):
        out["pct_tir"] = (half_up(100 * mine["buts"] / mine["tirs"]), None)
    if mine.get("arrets") is not None and adv.get("tirs_cadres"):
        out["pct_arrets"] = (half_up(100 * mine["arrets"] / adv["tirs_cadres"]), None)
    return out


def _team_sheet_matches(db, team, owner_id, exclude_ids, limit, unidentified=None):
    """P2-510 : matchs dont la seule donnée est un tableau de totaux par équipe importé (ni action codée, ni feuille de
    totaux par joueuse) : avant, absents du cumul alors que leur score figure au bilan."""
    from models import Match
    from match_stats_models import MatchBoxScore, MatchTeamSheet
    from analytics import team_sheet as team_sheet_mod
    from services.player_coded_stats import _side

    if limit <= 0:
        return []
    boxed = select(MatchBoxScore.match_id).where(MatchBoxScore.player_count > 0)
    q = (select(Match, MatchTeamSheet.sheet_json).join(MatchTeamSheet, MatchTeamSheet.match_id == Match.id)
         .where(Match.owner_id == owner_id, Match.team_id == team.id, Match.id.notin_(boxed)))
    if exclude_ids:
        q = q.where(Match.id.notin_(list(exclude_ids)))
    out = []
    for m, raw in db.execute(q.order_by(Match.id.desc()).limit(limit)).all():
        sheet = team_sheet_mod.from_json(raw)
        if not sheet:
            continue
        side = _side(m, None, team.name)
        if side is None:  # P1-461 : équipe non reconnue (jamais « A » supposé)
            if unidentified is not None:
                unidentified.append(m.id)
            continue
        out.append(_sheet_values(sheet, side))
    return out


def team_season_stats(db, team, owner_id, scores=None):
    """{rows: [{key, label, total, per_match, measured}], matches, partial, box} ou None sans match codé ni feuille.

    P2-273 : un match dont la seule donnée est une feuille de totaux par joueuse (aucune action codée) compte pour les
    indicateurs que la feuille donne pour toute l'équipe (somme des lignes, telle qu'importée) ; un match codé garde
    le codage (jamais les deux mélangés pour un même match)."""
    from models import Match
    from match_stats_models import MatchStatCoding
    from match_stats_routes import computed_stats
    from analytics.stats_export import TEAM_ROWS
    from services.player_coded_stats import _side

    matches = db.scalars(
        select(Match).join(MatchStatCoding, MatchStatCoding.match_id == Match.id)
        .where(Match.owner_id == owner_id, Match.team_id == team.id, MatchStatCoding.event_count > 0)
        .order_by(Match.id.desc()).limit(MAX_MATCHES)
    ).all()
    per_match, partial, unidentified = [], 0, []
    for m in matches:
        if (scores or {}).get(m.id, {}).get("missing_periods"):
            partial += 1
            continue
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        try:
            S = computed_stats(db, m)
            vals = _rows(S)
        except Exception:
            continue
        # P1-1042 : poids de la durée moyenne = possessions dont la durée est MESURÉE (P1-1031 : une possession sans fin
        # connue n'entre pas dans la moyenne du match), pas toutes les possessions codées.
        eq = (S or {}).get("equipes") or {}
        vals["_duree_n"] = tuple(eq.get(T, {}).get("duree_possession_n") for T in ("A", "B"))
        side = _side(m, coding, team.name)
        if side is None:  # P1-461 : équipe non reconnue dans le codage : hors cumul, dit sur la page
            unidentified.append(m.id)
            continue
        i = 0 if side == "A" else 1
        per_match.append({k: (v[i], v[1 - i]) for k, v in vals.items()})
    box_partial, box_doubt = [], []
    box = _box_only_matches(db, team, owner_id, {m.id for m in matches}, MAX_MATCHES - len(matches), unidentified,
                            box_partial, box_doubt)
    sheets = _team_sheet_matches(db, team, owner_id, {m.id for m in matches} | set(box_partial),
                                 MAX_MATCHES - len(matches) - len(box), unidentified)
    if not matches and not box and not sheets and not unidentified and not box_partial:
        return None
    per_match += box + sheets
    n = len(per_match)
    out = []
    for label, key, _ in TEAM_ROWS:
        label = label.replace('des 30 s', 'du temps de possession')  # P1-888 : 30 s ou 28 s selon les matchs cumulés
        if key in RATIOS:
            spec = RATIOS[key]
            if spec is None:  # durée moyenne pondérée par le nombre de possessions du match
                def _w(d):
                    n = d.get("_duree_n", (None,))[0]
                    return n if n is not None else d.get("possessions", (None,))[0]
                pairs = [(d[key][0], _w(d)) for d in per_match
                         if d.get(key, (None,))[0] is not None and _w(d)]
                den = sum(p for _, p in pairs)
                total = _half_up_dec(sum(v * p for v, p in pairs) / den, 1) if den else None
            else:
                num_k, den_k, factor = spec
                pairs = []
                for d in per_match:
                    a = d.get(num_k, (None, None))[0]
                    b = d.get(den_k[1], (None, None))[1] if isinstance(den_k, tuple) else d.get(den_k, (None,))[0]
                    if a is not None and b is not None and d.get(key, (None,))[0] is not None:
                        pairs.append((a, b))
                den = sum(b for _, b in pairs)
                # pourcentages arrondis à l'unité comme le rapport (P3-78 : 67 %, pas 66,7 %)
                # P2-459 : moitié vers le haut (1/8 = 13 %, comme le rapport), pas l'arrondi au pair de round()
                total = (half_up(100 * sum(a for a, _ in pairs) / den) if factor == 100
                         else _half_up_dec(sum(a for a, _ in pairs) / den, 2)) if den else None
            out.append({"key": key, "label": label, "total": total, "per_match": None, "measured": len(pairs),
                        "ratio": True, "percent": key != "buts_par_possession" and key != "duree_possession_moy"})
            continue
        vals = [d[key][0] for d in per_match if d.get(key, (None,))[0] is not None]
        total = sum(vals) if vals else None
        out.append({"key": key, "label": label, "total": total,
                    "per_match": _half_up_dec(total / len(vals), 1) if vals else None, "measured": len(vals),
                    "ratio": False, "percent": False})
    return {"rows": out, "matches": n, "partial": partial, "box": len(box), "sheet": len(sheets), "unidentified": len(unidentified),
            "box_partial": len(box_partial), "box_doubt": len(box_doubt)}
