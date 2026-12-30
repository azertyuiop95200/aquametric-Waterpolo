"""P2-2134 (sonde 653 : `sonde_deux_fichiers.py --duree 7:00 --q2-start 300 --lille-goal-unfilmed --sans-chrono --dater-fin
--feuilles q12 --tableaux mt-ecart`) : codage partiel (P1 seulement), feuille par joueuse d'une partie du match (« Q1.csv » +
« Q2.csv ») et tableau d'équipes du match ENTIER (4 – 2) : l'en-tête disait « Granville 1 – 0 Lille · Score partiel : … » sans
score final (la feuille partielle faisait tout taire, P1-1090), alors que le tableau d'équipes complet le donne."""
import html
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

TEAM = "Statistique;Granville;Lille\nButs;4;2\nTirs;7;4\n"
EVENTS = "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,5,tir,but\n"


def _match(client, team=True):
    r = client.post("/stats/import/new", files=[("files", ("journal.csv", EVENTS.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:400]
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    out = base._import(client, mid, [("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2])], "ajouter")
    assert not out["erreurs"], out
    if team:
        base._import(client, mid, [("equipes.csv", TEAM)], "ajouter")
    return mid


def test_header_gives_team_sheet_final_score_when_player_sheet_partial():
    client = base._client()
    mid = _match(client)
    page = html.unescape(client.get(f"/matches/{mid}/statistiques").text)
    assert "Score final 4 – 2 (tableau d'équipes importé, la feuille par joueuse ne couvrant qu'une partie du match" in page, \
        page[page.find("Score partiel"):][:800]
    result = html.unescape(client.get(f"/matches/{mid}/analysis/result").text)
    assert "score final 4 – 2 (tableau d'équipes importé, la feuille par joueuse ne couvrant qu'une partie du match" in result


def test_partial_player_sheet_alone_still_no_final_score():
    client = base._client()
    mid = _match(client, team=False)
    page = html.unescape(client.get(f"/matches/{mid}/statistiques").text)
    assert "Score final" not in page[:page.find("Points clés")] if "Points clés" in page else "Score final" not in page
