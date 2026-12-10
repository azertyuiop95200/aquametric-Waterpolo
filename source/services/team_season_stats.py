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

MAX_MATCHES = 30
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


def team_season_stats(db, team, owner_id, scores=None):
    """{rows: [{key, label, total, per_match, measured}], matches, partial, of} ou None sans match codé."""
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
    if not matches:
        return None
    per_match, partial = [], 0
    for m in matches:
        if (scores or {}).get(m.id, {}).get("missing_periods"):
            partial += 1
            continue
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        try:
            vals = _rows(computed_stats(db, m))
        except Exception:
            continue
        i = 0 if _side(m, coding, team.name) == "A" else 1
        per_match.append({k: (v[i], v[1 - i]) for k, v in vals.items()})
    n = len(per_match)
    out = []
    for label, key, _ in TEAM_ROWS:
        if key in RATIOS:
            spec = RATIOS[key]
            if spec is None:  # durée moyenne pondérée par le nombre de possessions du match
                pairs = [(d[key][0], d["possessions"][0]) for d in per_match
                         if d.get(key, (None,))[0] is not None and d.get("possessions", (None,))[0]]
                den = sum(p for _, p in pairs)
                total = round(sum(v * p for v, p in pairs) / den, 1) if den else None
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
                total = (round(100 * sum(a for a, _ in pairs) / den) if factor == 100
                         else round(sum(a for a, _ in pairs) / den, 2)) if den else None
            out.append({"key": key, "label": label, "total": total, "per_match": None, "measured": len(pairs),
                        "ratio": True, "percent": key != "buts_par_possession" and key != "duree_possession_moy"})
            continue
        vals = [d[key][0] for d in per_match if d.get(key, (None,))[0] is not None]
        total = sum(vals) if vals else None
        out.append({"key": key, "label": label, "total": total,
                    "per_match": round(total / len(vals), 1) if vals else None, "measured": len(vals),
                    "ratio": False, "percent": False})
    return {"rows": out, "matches": n, "partial": partial}
