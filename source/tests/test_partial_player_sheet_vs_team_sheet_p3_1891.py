"""P3-1891 (sonde 629, `sonde_deux_fichiers.py --feuilles q12 --tableaux ecart`) : feuille par joueuse d'une partie du match seulement
(« Q1.csv » + « Q2.csv », P3 / P4 manquent : totaux de « Q1.csv » affichés, P1-1090) et tableau d'équipes du match ENTIER : la page
Statistiques disait « Buts : Granville 4 dans le tableau, 1 sur la feuille par joueuse (3 buts de cette équipe sans joueuse sur la
feuille) » et la page résultat « tableau d'équipes importé, qui compte aussi des buts sans joueuse » — faux : les buts manquants sont
ceux des périodes absentes de la feuille. Les deux fichiers ne sont plus comparés tant que la feuille est partielle, et c'est dit."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

TEAM = "Statistique;Granville;Lille\nButs;4;2\nTirs;7;4\n"
# P2-2683 : P2 reçue mais pas encore additionnée, dite comme telle
SCOPE = ("la feuille par joueuse ne couvre qu'une partie du match (totaux de « Q1.csv » (P1) seulement ; P2 reçue, "
         "pas encore additionnée ; manque(nt) : P3, P4)")


def _match_with_partial_sheet_and_team_sheet(client):
    mid = base._new(client)
    out = base._import(client, mid, [("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2])], "remplacer")
    assert not out["erreurs"], out
    out = base._import(client, mid, [("equipes.csv", TEAM)], "ajouter")
    assert out.get("tableau_equipes") or not out.get("erreurs"), out
    return mid


def test_partial_player_sheet_not_compared_to_team_sheet():
    import html
    client = base._client()
    mid = _match_with_partial_sheet_and_team_sheet(client)
    page = html.unescape(client.get(f"/matches/{mid}/statistiques").text)
    assert "une partie du match seulement" in page  # note P1-1090 gardée
    assert "sans joueuse sur la feuille" not in page and "qui compte aussi des buts sans joueuse" not in page
    assert "il compte des buts absents des lignes de joueuses" not in page
    assert "Tirs : Granville 7 dans le tableau" not in page  # aucun faux écart d'indicateur
    assert SCOPE in page
    result = html.unescape(client.get(f"/matches/{mid}/analysis/result").text)
    assert "compte aussi des buts sans joueuse" not in result
    assert SCOPE in result
    report = html.unescape(client.get(f"/matches/{mid}/analysis/report.html").text)
    assert "compte aussi des buts sans joueuse" not in report
    assert f"celui du tableau de totaux par équipe importé ({SCOPE} ; feuille par joueuse : 1 – 0)" in report


def test_complete_player_sheet_still_compared():
    import html
    client = base._client()
    mid = _match_with_partial_sheet_and_team_sheet(client)
    out = base._import(client, mid, [("Q3.csv", base.Q[3]), ("Q4.csv", base.Q[4])], "ajouter")
    assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
    page = html.unescape(client.get(f"/matches/{mid}/statistiques").text)
    assert "une partie du match seulement" not in page and SCOPE not in page
