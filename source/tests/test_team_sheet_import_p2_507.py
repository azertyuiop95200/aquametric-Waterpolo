"""P2-507 : un tableau de totaux PAR ÉQUIPE importé seul (avant : refusé « ce n'est pas un fichier action par action »)
est enregistré à part et montré dans le rapport tel qu'importé ; jamais converti en actions."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHEET = "Statistique;Rouen;Nice\nButs;9;7\nTirs;25;6\nQ1;2;1\nQ2;3;2\nQ3;2;2\nQ4;2;2\n"


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2507-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, text, name="bilan.csv"):
    return client.post("/stats/import/new", files=[("files", (name, text.encode(), "text/csv"))],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)


def test_team_sheet_alone_creates_report_with_score_and_section():
    client = _client()
    r = _new(client, SHEET)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "tableau de totaux par équipe importé" in html  # bandeau d'import
    head = html[html.index('<div class="score">'):html.index("</header>")]
    assert "9 – 7" in head and ("tableau d&#x27;équipes" in head or "tableau d'équipes" in head)
    assert 'id="tableauEquipes"' in html and "P2 3 – 2" in html
    assert "seul un tableau de totaux par équipe est importé" in html
    # 7 buts pour 6 tirs : dit « à vérifier », gardé tel quel
    assert "buts &gt; tirs" in html or "buts > tirs" in html
    match_id = int(r.headers["location"].split("/")[2])
    csv_export = client.get(f"/matches/{match_id}/statistiques.csv").text
    assert csv_export.count("\n") <= 1  # aucune action fabriquée


def test_coded_match_shows_sheet_score_gap():
    client = _client()
    r = _new(client, SHEET)
    match_id = int(r.headers["location"].split("/")[2])
    actions = "periode,chrono,equipe,type,issue,joueur\n1,7:00,A,tir,but,3\n"
    r2 = client.post(f"/matches/{match_id}/codage/import", files=[("files", ("a.csv", actions.encode(), "text/csv"))],
                     data={"mode": "remplacer"}, follow_redirects=False)
    assert r2.status_code == 303, r2.text
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="tableauEquipes"' in html
    assert "buts codés 1 – 0" in html


def test_unrecognised_teams_still_refused():
    client = _client()
    r = _new(client, "Statistique;Lyon;Paris\nButs;9;7\n")
    assert r.status_code == 400


def test_result_page_and_lists_show_team_sheet_score_p2_508():
    client = _client()
    r = _new(client, SHEET)
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert '<b>9 – 7</b> <small id="heroScoreTeamSheet">' in html
    assert 'id="stepStatsTeamSheet"' in html and 'id="teamSheetOnlyNote"' in html
    assert "1 point à vérifier" in html
    from main import _coded_scores
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        score = _coded_scores(db, [m], {}, {}).get(match_id)
    assert score and (score["a"], score["b"]) == ("9", "7")
