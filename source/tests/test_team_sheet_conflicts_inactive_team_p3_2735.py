"""P3-2735 (sonde 713 `sonde_un_fichier_pause.py --pause 30 --q3-codage --feuilles mt-ecart --tableaux mt-ecart --xlsx
classeur-equipes --duree 7`) : avis d'import du tableau d'équipes « buts de la feuille A 3 – 1 B, buts codés A 2 – 0 B : écart pour
l'équipe A (…) » — l'équipe B (aucune action comptée : son seul but rejeté) n'était ni comparée ni dite."""
from analytics.app_bridge import team_sheet_conflicts


def _goal(team, period):
    return {"_tir": True, "_but": True, "_equipe": team, "periode": str(period)}


def test_equipe_sans_action_dite_non_comparee():
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 1})], [_goal("A", 1), _goal("A", 2)])
    assert len(out) == 1 and "écart pour l'équipe A" in out[0], out
    assert ("; équipe B : 1 but à la feuille, aucune action comptée au codage (codage d'une seule équipe, ou ses actions "
            "rejetées) : non comparée — à vérifier") in out[0], out


def test_rien_de_plus_si_equipe_sans_but_a_la_feuille():
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 0})], [_goal("A", 1), _goal("A", 2)])
    assert len(out) == 1 and "non comparée" not in out[0], out
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 1})], [_goal("A", 1), _goal("A", 2), _goal("B", 2)])
    assert len(out) == 1 and "non comparée" not in out[0], out


def test_nom_de_l_equipe_sur_la_page():
    from match_stats_routes import _sheet_score_names
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 1})], [_goal("A", 1), _goal("A", 2)])[0]
    named = _sheet_score_names(out, {"A": "Granville", "B": "Lille"})
    assert "écart pour Granville" in named and "; Lille : 1 but à la feuille, aucune action comptée" in named, named
