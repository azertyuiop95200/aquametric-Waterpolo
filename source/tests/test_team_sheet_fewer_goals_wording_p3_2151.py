"""P3-2151 (sonde 655, `sonde_deux_fichiers.py --duree 7:00 --q2-start 300 --sans-chrono --feuilles mt-ecart --tableaux juste`) :
feuille par joueuse complète à 3 – 1, tableau d'équipes à 2 – 1 : le comparatif de la page Statistiques disait « Un tableau de
totaux par équipe est aussi importé (buts Granville 2 – 1 Lille, il compte des buts absents des lignes de joueuses) » alors que
ce tableau compte MOINS de buts que la feuille."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

FEWER = "Statistique;Granville;Lille\nButs;3;2\nTirs;7;4\n"   # feuille FULL : 4 – 2
MORE = "Statistique;Granville;Lille\nButs;5;3\nTirs;7;4\n"


def _page(team_csv):
    import html
    client = base._client()
    mid = base._new(client)
    out = base._import(client, mid, [("feuille.csv", base.FULL)], "remplacer")
    assert not out["erreurs"], out
    base._import(client, mid, [("equipes.csv", team_csv)], "ajouter")
    return html.unescape(client.get(f"/matches/{mid}/statistiques").text)


def test_team_sheet_with_fewer_goals_not_said_to_count_more():
    page = _page(FEWER)
    assert "(buts Granville 3 – 2 Lille, ses buts diffèrent de ceux des lignes de joueuses)" in page, page
    assert "il compte des buts absents des lignes de joueuses" not in page


def test_team_sheet_with_more_goals_unchanged():
    page = _page(MORE)
    assert "(buts Granville 5 – 3 Lille, il compte des buts absents des lignes de joueuses)" in page
