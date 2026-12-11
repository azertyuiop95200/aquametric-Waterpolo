"""P1-334 : « Club A » hommes après « Club A » femmes = une autre équipe ; avant, le match hommes devenait féminin
(bassin 25 m au lieu de 30 m, libellé « Féminin »)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app
from db import SessionLocal
from models import Match, Team


def _client():
    client = TestClient(app)
    email = f"cat-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Cat", "email": email, "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def _team_of(location):
    import re
    match_id = int(re.search(r"/matches/(\d+)", location).group(1))
    with SessionLocal() as db:
        team = db.get(Team, db.get(Match, match_id).team_id)
        return team.id, team.category


def test_youtube_link_men_after_women_same_name_gets_men_team():
    client = _client()
    name = f"Club {uuid.uuid4().hex[:6]}"
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r1 = client.post("/analysis/url/create", data={"team_name": name, "category": "Women", "opponent": "B", "video_url": url},
                     follow_redirects=False)
    r2 = client.post("/analysis/url/create", data={"team_name": name, "category": "Men", "opponent": "C", "video_url": url},
                     follow_redirects=False)
    r3 = client.post("/analysis/url/create", data={"team_name": name, "category": "Women", "opponent": "D", "video_url": url},
                     follow_redirects=False)
    t1, t2, t3 = (_team_of(r.headers["location"]) for r in (r1, r2, r3))
    assert t1[1] == "Women" and t2[1] == "Men"
    assert t1[0] != t2[0]
    assert t3[0] == t1[0]  # même nom, même catégorie : même équipe


def test_stats_only_match_men_after_women_same_name_gets_men_team():
    client = _client()
    name = f"Club {uuid.uuid4().hex[:6]}"
    csv = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    locs = []
    for cat in ("Women", "Men"):
        r = client.post("/stats/import/new", data={"team_name": name, "category": cat, "opponent": "B"},
                        files={"files": ("j.csv", csv, "text/csv")}, follow_redirects=False)
        assert r.status_code == 303, r.text
        locs.append(r.headers["location"])
    (w_id, w_cat), (m_id, m_cat) = (_team_of(l) for l in locs)
    assert (w_cat, m_cat) == ("Women", "Men") and w_id != m_id


def test_matches_list_names_category_of_homonym_teams_p2_289():
    """P2-289 : la liste des matchs écrit la catégorie à côté de deux équipes du même nom, et seulement dans ce cas."""
    client = _client()
    name = f"Club {uuid.uuid4().hex[:6]}"
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    client.post("/analysis/url/create", data={"team_name": "Seule", "category": "Women", "opponent": "Z", "video_url": url})
    html = client.get("/matches").text
    assert "data-team-category" not in html
    for cat in ("Women", "Men"):
        client.post("/analysis/url/create", data={"team_name": name, "category": cat, "opponent": "B", "video_url": url})
    html = client.get("/matches").text
    assert html.count("data-team-category") == 2
    assert "· Féminin" in html and "· Masculin" in html
