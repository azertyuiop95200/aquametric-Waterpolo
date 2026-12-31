"""P2-2440 (sonde 684) : le score d'une feuille par joueuse incohérente est « à vérifier » dans « Vos matchs » et l'historique
(P2-2423), mais le tableau des matchs de la fiche équipe, « Mon équipe » et « Reprendre une analyse » du tableau de bord
donnaient « 2 – 1 » sans réserve."""
import uuid

from tests.test_report_saves_checks_p1_2411 import BAD, GOOD


def _setup(sheet):
    from tests.test_agent_import_pipeline import _client
    from db import SessionLocal
    from models import Match
    client = _client()
    team = f"Granville {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.replace("Granville", team).encode(), "text/csv"))],
                    data={"team_name": team, "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        team_id = db.get(Match, mid).team_id
    return client, team_id


def _pages(client, team_id):
    team = client.get(f"/teams/{team_id}").text
    yield "fiche équipe", team[team.index('id="teamMatches"'):team.index('id="teamSeason"')]
    yield "tableau de bord", client.get("/dashboard").text
    yield "mon équipe", client.get("/my-team").text


def test_score_a_verifier_dans_toutes_les_listes():
    client, team_id = _setup(BAD)
    for name, html in _pages(client, team_id):
        assert "data-score-doubt" in html, name


def test_feuille_coherente_sans_reserve():
    client, team_id = _setup(GOOD)
    team = client.get(f"/teams/{team_id}").text
    assert "data-score-doubt" not in team[team.index('id="teamMatches"'):team.index('id="teamSeason"')]
