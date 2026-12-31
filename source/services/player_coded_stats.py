"""P2-264 : statistiques codées / importées d'une joueuse de l'effectif, match par match.

La fiche joueuse (`/players/{id}`) ne lisait que les événements vérifiés de l'appli : une joueuse dont tous les matchs
sont codés (« Coder le match » ou fichiers de stats importés) n'y avait aucune statistique. Les valeurs viennent du même
calcul que le tableur « joueuses » du rapport statistique (``analytics.stats_export.players_csv``) : cellule vide = non
mesuré, affiché « – », jamais 0. Le rapprochement se fait par le bonnet de l'effectif (sinon par le nom lu dans les
fichiers, s'il est unique) : il est dit sur la fiche, et un nom lu différent est signalé à vérifier.
"""
import csv
import io
from analytics.translit import fold_ascii

from sqlalchemy import select

COLUMNS = [
    ("buts", "Buts"), ("tirs", "Tirs"), ("tirs_cadres", "Tirs cadrés"), ("passes_decisives", "Passes déc."),
    ("exclusions_provoquees", "Excl. provoquées"), ("exclusions_commises", "Excl. commises"),
    ("fautes_ordinaires", "Fautes ord."),  # P2-499
    ("fautes_personnelles", "Fautes perso."),  # P2-514 : tableur joueuses du codage ou feuille importée
    ("interceptions", "Interceptions"), ("pertes", "Pertes"), ("contres", "Contres"),
    ("duels", "Duels"), ("duels_gagnes", "Duels gagnés"),  # P2-500
    ("passes", "Passes"), ("passes_reussies", "Passes réussies"), ("passes_recues", "Passes reçues"),  # P2-503
    ("gardienne_arrets", "Arrêts (gardienne)"), ("gardienne_buts_encaisses", "Buts encaissés (gardienne)"),
    ("relances", "Relances"), ("relances_reussies", "Relances réussies"),  # P2-502
    ("plus_moins", "+/-"),  # P2-505 : tableur joueuses du codage (compositions sûres) ou feuille importée (P2-504)
    ("minutes", "Minutes"),
]
MAX_MATCHES = 20
# P2-268 : colonnes de la feuille de totaux importée (analytics.box_score) -> colonnes de la fiche.
# P2-496 : tirs cadrés et buts encaissés de la gardienne (feuille P2-494, tableur joueuses du codage).
BOX_COLUMNS = {"buts": "buts", "tirs": "tirs", "tirs_cadres": "tirs_cadres", "passes_decisives": "passes_dec",
               "gardienne_buts_encaisses": "buts_encaisses",
               "exclusions_provoquees": "excl_provoquees", "exclusions_commises": "exclusions",
               "fautes_ordinaires": "fautes_ord",  # P2-499 : feuille P2-498
               "fautes_personnelles": "fautes_perso",  # P2-514
               "interceptions": "interceptions", "pertes": "pertes", "contres": "contres",
               "duels": "duels", "duels_gagnes": "duels_gagnes",  # P2-500
               "passes": "passes_tot", "passes_reussies": "passes_reussies", "passes_recues": "passes_recues",  # P2-503
               "relances": "relances", "relances_reussies": "relances_reussies",  # P2-502
               "gardienne_arrets": "arrets", "plus_moins": "plus_moins", "minutes": "minutes"}


def _foul_periods(row):
    """P2-517 : fautes personnelles PAR PÉRIODE de la joueuse dans ce match ([(libellé, n)], P5/P6 = prolongations),
    lues dans le tableur joueuses du codage (P2-40) ou la feuille de totaux importée (P2-515/516). Case vide ou colonne
    absente = période non mesurée, jamais 0 ; aucun total sur les matchs (une période sans colonne peut cacher des fautes)."""
    out = []
    for p in range(1, 7):
        v = _number(row.get(f"fautes_perso_p{p}"))
        if isinstance(v, int) and v >= 0:
            out.append((f"P{p}" if p <= 4 else f"prol. {p - 4}", v))
    return out


def _norm(x):
    x = fold_ascii(x)  # P2-430 : un nom cyrillique / grec n'est plus réduit à « » (toutes égales entre elles)
    # P2-473 : mots triés — « DUPONT Marie » (feuilles officielles : nom de famille d'abord) = « Marie Dupont » de
    # l'effectif ; avant, la joueuse n'était jamais retrouvée par son nom (fiche joueuse vide, ligne « hors effectif »).
    return " ".join(sorted("".join(c if c.isalnum() else " " for c in x).split()))


def _side(match, coding, team_name):
    """'A', 'B' ou None : côté de l'équipe de la joueuse dans le codage (noms du rapport : ceux du codage, sinon équipe
    / adversaire du match). P1-461 : None quand aucun côté n'est reconnu — le match est mis à part, jamais « A » supposé."""
    from services.club_names import team_side
    from match_stats_routes import _names
    a, b = _names(match, coding)
    return team_side(a, b, team_name, getattr(match, "opponent", None))


def _number(text):
    if text in ("", None):
        return None
    try:
        v = float(str(text).replace(",", "."))
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def _match_row(rows, side_value, cap_key, player):
    """Ligne de la joueuse : bonnet de l'effectif, sinon nom unique.

    P2-269 : si le bonnet de l'effectif est absent de ce match mais qu'une seule ligne porte exactement le nom de la
    joueuse, elle est proposée (« nom_autre_bonnet ») : la page la signale à vérifier et elle reste hors des totaux —
    jamais fusionnée toute seule."""
    mine = [r for r in rows if r.get("equipe") == side_value]
    target = _norm(player.name)
    by_name = [r for r in mine if target and _norm(r.get("nom")) == target]
    if player.cap_number is not None:
        for r in mine:
            if str(r.get(cap_key) or "").strip() == str(player.cap_number):
                return r, "bonnet"
        return (by_name[0], "nom_autre_bonnet") if len(by_name) == 1 else (None, "")
    return (by_name[0], "nom") if len(by_name) == 1 else (None, "")


def _find_row(rows, team_label, player):
    return _match_row(rows, team_label, "joueuse", player)


def _find_box_row(rows, side, player):
    """Ligne de la joueuse dans une feuille de totaux (bonnet de l'effectif, sinon nom unique)."""
    return _match_row(rows, side, "joueur", player)


def _box_only_rows(db, player, owner_id, team_name, exclude_ids, limit, cache=None, unidentified=None):
    """P2-268 : matchs de l'équipe dont la seule donnée est une feuille de totaux par joueuse (feuille officielle
    importée, aucune action codée). Valeurs telles qu'importées ; colonne absente de la feuille = non mesuré (None)."""
    from models import Match
    from match_stats_models import MatchBoxScore, MatchStatCoding
    from analytics import box_score

    if limit <= 0:
        return []
    q = (select(Match).join(MatchBoxScore, MatchBoxScore.match_id == Match.id)
         .where(Match.owner_id == owner_id, Match.team_id == player.team_id, MatchBoxScore.player_count > 0))
    if exclude_ids:
        q = q.where(Match.id.notin_(list(exclude_ids)))
    out = []
    for m in db.scalars(q.order_by(Match.id.desc()).limit(limit)).all():
        key = ("box", m.id)
        if cache is None or key not in cache:
            box = db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == m.id))
            try:
                rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
            except Exception:
                rows = None
            coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
            side0 = _side(m, coding, team_name)
            value = (rows, side0, _partial_sheet(db, m), _sheet_doubt(db, m, coding, rows, side0))
            if cache is not None:
                cache[key] = value
        else:
            value = cache[key]
        rows, side, partial_sheet, sheet_doubt = value
        if rows is None:
            continue
        if side is None:  # P1-461 : équipe non reconnue dans ce match
            if unidentified is not None:
                unidentified.add(m.id)
            continue
        row, how = _find_box_row(rows, side, player)
        if not row:
            continue
        read_name = (row.get("nom") or "").strip()
        out.append({
            "match": m,
            "values": {k: (row.get(src) if src in row else None) for k, src in BOX_COLUMNS.items()},
            "matched_by": how,
            "cap": str(row.get("joueur") or "").strip(),
            "read_name": read_name,
            "name_differs": bool(read_name and how == "bonnet" and _norm(read_name) != _norm(player.name)),
            "source": "feuille",
            "foul_periods": _foul_periods(row),
            # P1-2392 : feuille d'une partie du match seulement (totaux de « Q1.csv ») : hors total, dit sur la ligne
            "partial_sheet": partial_sheet,
            # P2-2432 : feuille incohérente (score ou arrêts de l'équipe « à vérifier ») : dit sur la ligne, valeurs telles qu'importées
            "sheet_doubt": sheet_doubt,
        })
    return out


def _sheet_doubt(db, match, coding, rows, side) -> str:
    """P2-2432 (lacune 682) : contrôles de la feuille qui touchent l'équipe de la joueuse (score de la feuille pas sûr, P1-2421 ;
    arrêts / buts encaissés de ses gardiennes impossibles, P2-494 / P1-1414), joints en une phrase ; '' si aucun. Rien n'est corrigé."""
    if not rows or side is None:
        return ""
    try:
        from analytics import box_score
        from match_stats_routes import _box_score_conceded_doubt, _names
        names = _names(match, coding)
        label = dict(zip("AB", names))
        notes = [n for n in box_score.conceded_checks(rows, label) if n.startswith(f"{label[side]} :")]
        doubt = _box_score_conceded_doubt(db, match, names)
        if doubt:
            notes.insert(0, doubt)
        return " ".join(n if n.endswith(".") else n + "." for n in notes)
    except Exception:
        return ""


def _partial_sheet(db, match) -> str:
    """P1-2392 : « la feuille par joueuse ne couvre qu'une partie du match (…) », ou '' (feuille du match entier)."""
    try:
        from match_stats_routes import _box_partial_scope
        return _box_partial_scope(db, match)
    except Exception:
        return ""


def _counted(r) -> bool:
    """Ligne comptée dans les totaux : ni « à vérifier » (autre bonnet), ni codage partiel, ni feuille partielle."""
    return r["matched_by"] != "nom_autre_bonnet" and not r.get("partial_periods") and not r.get("partial_sheet")


def player_coded_history(db, player, owner_id, cache=None):
    """Lignes {match, values{col: nombre|None}, matched_by, read_name, source} + totaux sur les matchs où la colonne
    est mesurée. ``source`` : « codage » (actions codées / journal importé) ou « feuille » (P2-268 : feuille de totaux
    seule, sans aucune action codée — un match codé garde le codage, ses écarts avec la feuille sont dans le rapport)."""
    from models import Match
    from match_stats_models import MatchStatCoding
    from match_stats_routes import computed_stats, _names
    from analytics.stats_export import players_csv

    matches = db.scalars(
        select(Match).join(MatchStatCoding, MatchStatCoding.match_id == Match.id)
        .where(Match.owner_id == owner_id, Match.team_id == player.team_id, MatchStatCoding.event_count > 0)
        .order_by(Match.id.desc()).limit(MAX_MATCHES)
    ).all()
    team_name = getattr(player.team, "name", "")
    out = []
    unidentified = set()
    for m in matches:
        key = ("codage", m.id)  # P2-271 : cache par requête (fiche équipe : toutes les joueuses de l'effectif)
        if cache is None or key not in cache:
            coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
            try:
                S = computed_stats(db, m)
                rows = list(csv.DictReader(io.StringIO(players_csv(S))))
                side = _side(m, coding, team_name)
                missing = list((S.get("qualite") or {}).get("periodes_non_codees") or [])
                value = (rows, _names(m, coding)[0 if side == "A" else 1] if side else None, missing)
            except Exception:
                value = None
            if cache is not None:
                cache[key] = value
        else:
            value = cache[key]
        if value is None:
            continue
        rows, label, missing = value
        if label is None:  # P1-461 : équipe non reconnue dans le codage de ce match
            unidentified.add(m.id)
            continue
        row, how = _find_row(rows, label, player)
        if not row:
            continue
        read_name = (row.get("nom") or "").strip()
        out.append({
            "match": m,
            "values": {k: _number(row.get(k)) for k, _ in COLUMNS},
            "matched_by": how,
            "cap": (row.get("joueuse") or "").strip(),
            "read_name": read_name,
            "name_differs": bool(read_name and how == "bonnet" and _norm(read_name) != _norm(player.name)),
            "source": "codage",
            "foul_periods": _foul_periods(row),
            # P2-272 : codage arrêté avant la fin (période réglementaire sans aucune action codée) -> comptes
            # sous-estimés : signalé sur la ligne et hors total (même règle que le cumul d'équipe P2-270).
            "partial_periods": missing,
        })
    out += _box_only_rows(db, player, owner_id, team_name, {m.id for m in matches}, MAX_MATCHES - len(out), cache,
                          unidentified)
    out.sort(key=lambda r: r["match"].id, reverse=True)
    totals = {}
    sure = [r for r in out if _counted(r)]
    for k, _ in COLUMNS:
        vals = [r["values"][k] for r in sure if r["values"][k] is not None]
        totals[k] = {"value": round(sum(vals), 1) if vals else None, "measured": len(vals), "of": len(sure)}
    to_check = sum(1 for r in out if r["matched_by"] == "nom_autre_bonnet")
    partial = sum(1 for r in out if r["matched_by"] != "nom_autre_bonnet" and r.get("partial_periods"))
    partial_sheet = sum(1 for r in out if r["matched_by"] != "nom_autre_bonnet" and r.get("partial_sheet"))
    # P2-2434 : lignes comptées issues d'une feuille incohérente (P2-2432), dénombrées pour le cumul par joueuse de l'effectif
    sheet_doubt = sum(1 for r in out if _counted(r) and r.get("sheet_doubt"))
    return {"rows": out, "columns": COLUMNS, "totals": totals, "to_check": to_check, "partial": partial,
            "partial_sheet": partial_sheet, "sheet_doubt": sheet_doubt,
            "unidentified": len(unidentified)}


def team_coded_roster(db, team, owner_id):
    """P2-265 : joueuses lues dans les matchs codés / importés de l'équipe et absentes de l'effectif.

    [{cap, name, matches}] : bonnet (ou libellé lu s'il n'est pas un numéro), nom le plus souvent lu, nombre de matchs.
    Rien n'est ajouté tout seul : la page propose l'ajout, l'utilisateur confirme (bonnets lus dans SES fichiers)."""
    from models import Match
    from match_stats_models import MatchStatCoding
    from match_stats_routes import computed_stats

    matches = db.scalars(
        select(Match).join(MatchStatCoding, MatchStatCoding.match_id == Match.id)
        .where(Match.owner_id == owner_id, Match.team_id == team.id, MatchStatCoding.event_count > 0)
        .order_by(Match.id.desc()).limit(MAX_MATCHES)
    ).all()
    roster_caps = {str(p.cap_number) for p in team.players if p.cap_number is not None}
    roster_names = {_norm(p.name) for p in team.players}
    found = {}
    for m in matches:
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        try:
            S = computed_stats(db, m)
        except Exception:
            continue
        side = _side(m, coding, team.name)
        if side is None:  # P1-461 : équipe non reconnue dans le codage
            continue
        names = S.get("noms_joueuses") or {}
        for (t, label) in (S.get("joueuses") or {}):
            label = str(label or "").strip()
            if t != side or not label:
                continue
            rec = found.setdefault(label, {"names": {}, "matches": set()})
            rec["matches"].add(m.id)
            nm = (names.get((t, label)) or "").strip()
            if nm:
                rec["names"][nm] = rec["names"].get(nm, 0) + 1
    # P2-274 : joueuses lues dans les feuilles de totaux seules (aucune action codée) de l'équipe
    from match_stats_models import MatchBoxScore
    from analytics import box_score
    box_q = (select(Match).join(MatchBoxScore, MatchBoxScore.match_id == Match.id)
             .where(Match.owner_id == owner_id, Match.team_id == team.id, MatchBoxScore.player_count > 0))
    if matches:
        box_q = box_q.where(Match.id.notin_([m.id for m in matches]))
    box_matches = db.scalars(box_q.order_by(Match.id.desc()).limit(MAX_MATCHES)).all()
    for m in box_matches:
        box = db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == m.id))
        try:
            rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
        except Exception:
            continue
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        side = _side(m, coding, team.name)
        if side is None:
            continue
        for r in rows:
            label = str(r.get("joueur") or "").strip()
            if r.get("equipe") != side or not label:
                continue
            rec = found.setdefault(label, {"names": {}, "matches": set()})
            rec["matches"].add(m.id)
            nm = (r.get("nom") or "").strip()
            if nm:
                rec["names"][nm] = rec["names"].get(nm, 0) + 1
    out = []
    for label, rec in found.items():
        is_cap = label.isdecimal()
        name = max(rec["names"].items(), key=lambda kv: (kv[1], kv[0]))[0] if rec["names"] else ("" if is_cap else label)
        if (is_cap and label in roster_caps) or (name and _norm(name) in roster_names):
            continue
        out.append({"cap": label if is_cap else "", "name": name, "matches": len(rec["matches"]),
                    "other_names": sorted(n for n in rec["names"] if n != name)})
    out.sort(key=lambda r: (not r["cap"], int(r["cap"]) if r["cap"] else 0, r["name"]))
    return {"players": out, "match_count": len(matches) + len(box_matches)}


ROSTER_KEYS = ("buts", "tirs", "passes_decisives", "exclusions_provoquees", "exclusions_commises", "gardienne_arrets")


def team_roster_totals(db, team, owner_id):
    """P2-271 : cumul par joueuse de l'effectif (fiche équipe), mêmes rapprochements et règles que la fiche joueuse
    (bonnet de l'effectif, « – » = non mesuré, matchs « à vérifier » hors total). Lignes sans aucun match omises."""
    cache = {}
    out = []
    for p in sorted(team.players, key=lambda p: (p.cap_number is None, p.cap_number or 0, p.name)):
        try:
            h = player_coded_history(db, p, owner_id, cache)
        except Exception:
            continue
        if not h["rows"]:
            continue
        sure = sum(1 for r in h["rows"] if _counted(r))
        out.append({"player": p, "matches": sure, "to_check": h["to_check"], "partial": h.get("partial", 0),
                    "partial_sheet": h.get("partial_sheet", 0), "sheet_doubt": h.get("sheet_doubt", 0),
                    "totals": {k: h["totals"][k] for k in ROSTER_KEYS}})
    labels = dict(COLUMNS)
    return {"rows": out, "columns": [(k, labels[k]) for k in ROSTER_KEYS]}
