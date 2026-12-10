"""P2-264 : statistiques codées / importées d'une joueuse de l'effectif, match par match.

La fiche joueuse (`/players/{id}`) ne lisait que les événements vérifiés de l'appli : une joueuse dont tous les matchs
sont codés (« Coder le match » ou fichiers de stats importés) n'y avait aucune statistique. Les valeurs viennent du même
calcul que le tableur « joueuses » du rapport statistique (``analytics.stats_export.players_csv``) : cellule vide = non
mesuré, affiché « – », jamais 0. Le rapprochement se fait par le bonnet de l'effectif (sinon par le nom lu dans les
fichiers, s'il est unique) : il est dit sur la fiche, et un nom lu différent est signalé à vérifier.
"""
import csv
import io
import unicodedata

from sqlalchemy import select

COLUMNS = [
    ("buts", "Buts"), ("tirs", "Tirs"), ("passes_decisives", "Passes déc."),
    ("exclusions_provoquees", "Excl. provoquées"), ("exclusions_commises", "Excl. commises"),
    ("interceptions", "Interceptions"), ("pertes", "Pertes"), ("contres", "Contres"),
    ("gardienne_arrets", "Arrêts (gardienne)"), ("minutes", "Minutes"),
]
MAX_MATCHES = 20


def _norm(x):
    x = unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in x).split())


def _side(match, coding, team_name):
    """'A' ou 'B' : côté de l'équipe de la joueuse dans le codage (A par défaut = équipe du match)."""
    from services.club_names import same_club
    a = (coding.team_a or "") if coding else ""
    b = (coding.team_b or "") if coding else ""
    if b and same_club(b, team_name) and not (a and same_club(a, team_name)):
        return "B"
    return "A"


def _number(text):
    if text in ("", None):
        return None
    try:
        v = float(str(text).replace(",", "."))
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def _find_row(rows, team_label, player):
    mine = [r for r in rows if r.get("equipe") == team_label]
    if player.cap_number is not None:
        for r in mine:
            if (r.get("joueuse") or "").strip() == str(player.cap_number):
                return r, "bonnet"
        return None, ""
    target = _norm(player.name)
    hits = [r for r in mine if target and _norm(r.get("nom")) == target]
    return (hits[0], "nom") if len(hits) == 1 else (None, "")


def player_coded_history(db, player, owner_id):
    """Lignes {match, values{col: nombre|None}, matched_by, read_name} + totaux sur les matchs où la colonne est mesurée."""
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
    for m in matches:
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == m.id))
        try:
            S = computed_stats(db, m)
            rows = list(csv.DictReader(io.StringIO(players_csv(S))))
        except Exception:
            continue
        side = _side(m, coding, team_name)
        label = _names(m, coding)[0 if side == "A" else 1]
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
        })
    totals = {}
    for k, _ in COLUMNS:
        vals = [r["values"][k] for r in out if r["values"][k] is not None]
        totals[k] = {"value": round(sum(vals), 1) if vals else None, "measured": len(vals), "of": len(out)}
    return {"rows": out, "columns": COLUMNS, "totals": totals}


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
    out = []
    for label, rec in found.items():
        is_cap = label.isdigit()
        name = max(rec["names"].items(), key=lambda kv: (kv[1], kv[0]))[0] if rec["names"] else ("" if is_cap else label)
        if (is_cap and label in roster_caps) or (name and _norm(name) in roster_names):
            continue
        out.append({"cap": label if is_cap else "", "name": name, "matches": len(rec["matches"]),
                    "other_names": sorted(n for n in rec["names"] if n != name)})
    out.sort(key=lambda r: (not r["cap"], int(r["cap"]) if r["cap"] else 0, r["name"]))
    return {"players": out, "match_count": len(matches)}
