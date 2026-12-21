"""P2-263 : espace de travail du match (`/match-analysis/{id}`) et séance vidéo (`/analysis/video-session-elite`) d'un
match codé / importé depuis des fichiers de stats : seulement « 0 événements enregistrés » et, en séance vidéo,
« Ballons touchés 0 », « Tirs / buts 0 / 0 » (non mesuré présenté comme zéro). Bandeau des statistiques codées + lien,
indicateurs non mesurés dits tels."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,B,4,tir,but\n2,5:00,A,5,tir,but\n"


def test_workspace_and_video_session_show_coding():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2263-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    for url in (f"/match-analysis/{match_id}", f"/analysis/video-session-elite?match_id={match_id}"):
        html = client.get(url).text
        assert "coded-stats-notice" in html, url
        assert "score codé Lyon 2 – 1 Nice" in html, url
        assert f'href="/matches/{match_id}/statistiques"' in html, url
    session = client.get(f"/analysis/video-session-elite?match_id={match_id}").text
    assert "data-unmeasured" in session and "<span>Ballons touchés</span>" not in session
    assert not re.search(r"<b>0 / 0</b>", session)
