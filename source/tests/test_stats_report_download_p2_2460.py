"""P2-2460 : le rapport statistique complet (score par période, liste des buts, joueuses, fautes) ne pouvait être
téléchargé seul : « Télécharger le rapport (HTML) » est un rapport de preuves qui ne reprend que le résumé du codage,
et le rapport complet n'existait que dans le ZIP. Un match analysé depuis un fichier de stats n'avait donc aucun
tableau par joueuse ni par période à télécharger."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_result_page_rejected_rows_p2_796 import ACTIONS, _match


def test_full_stats_report_downloadable():
    client, match_id = _match(ACTIONS)
    r = client.get(f"/matches/{match_id}/statistiques/rapport.html")
    assert r.status_code == 200
    assert f'rapport-statistique-match-{match_id}.html' in r.headers["content-disposition"]
    assert r.headers["content-disposition"].startswith("attachment")
    html = r.text
    # contenu du rapport complet (absent du rapport de preuves) : tableau par période et liste des buts
    assert "Liste des buts" in html and "Statistiques individuelles" in html
    # lignes rejetées au dernier import, comme dans le ZIP
    assert "rejet" in html
    assert "Liste des buts" not in client.get(f"/matches/{match_id}/analysis/report.html").text


def test_links_to_full_stats_report():
    client, match_id = _match(ACTIONS.replace(",rate", ",arret"))
    link = f'href="/matches/{match_id}/statistiques/rapport.html"'
    assert link in client.get(f"/matches/{match_id}/analysis/result").text
    assert link in client.get(f"/matches/{match_id}/statistiques").text
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="fullStatsPointer"' in portable and "07_statistiques" in portable
    assert "href=" not in portable[portable.index('id="fullStatsPointer"'):].split("</p>")[0]


def test_full_stats_report_owner_only():
    client, match_id = _match(ACTIONS)
    from fastapi.testclient import TestClient
    from main import app
    other = TestClient(app)
    other.post("/register", data={"name": "X", "email": f"p2460-{uuid.uuid4().hex[:10]}@example.com",
                                  "password": "password123"})
    assert other.get(f"/matches/{match_id}/statistiques/rapport.html").status_code in (403, 404)
    assert TestClient(app).get(f"/matches/{match_id}/statistiques/rapport.html",
                               follow_redirects=False).status_code in (302, 303, 401, 403, 404)


def test_no_link_without_stats():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Y", "email": f"p2460b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": "Rouen", "opponent": "Nice", "video_url": ""}, follow_redirects=False)
    if r.status_code != 303:
        return
    mid = int(r.headers["location"].split("/")[2])
    assert 'id="statsReportDownload"' not in client.get(f"/matches/{mid}/analysis/result").text
