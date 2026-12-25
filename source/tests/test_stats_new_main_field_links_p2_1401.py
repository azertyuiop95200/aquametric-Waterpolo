"""P2-1401 : création du match depuis les statistiques (/stats/import/new) avec plusieurs liens YouTube collés dans le
champ principal (« Q1 : lien ; Q2 : lien »). Seul le 1er lien était gardé : la partie 2 disparaissait sans un mot et les
lignes « partie 2 » du fichier de stats étaient rejetées (« partie 2 inconnue »), but compris (score 1 – 0 au lieu de
1 – 1). Même lecture que /analysis/url/create (P2-407 / P2-1397) : chaque lien est une partie, libellé gardé."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

HEAD = "periode,chrono,equipe,joueur,type,issue,partie,video_s\n"
ROWS = "1,7:30,A,4,tir,but,1,40\n2,5:00,B,7,tir,but,2,100\n"


def _create(video_url, extra=""):
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21401-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("ev.csv", (HEAD + ROWS).encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales", "video_url": video_url,
                          "extra_video_urls": extra}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_several_links_in_the_main_field_are_all_parts():
    client, match_id = _create("Q1 : https://youtu.be/AAAAAAAAAAA ; Q2 : https://youtu.be/BBBBBBBBBBB")
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 1, "B": 1}
    page = client.get(f"/matches/{match_id}/codage").text
    assert 'data-youtube-id="AAAAAAAAAAA"' in page and "Partie 2" in page and "Q2" in page
    assert "partie 2 inconnue" not in client.get(f"/matches/{match_id}/statistiques?import=1").text
    # partie 2 calée ensuite : l'instant du fichier est posé (P2-1400)
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600})
    client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 500})
    events = client.get(f"/api/matches/{match_id}/codage").json()["events"]
    assert {e["chrono"]: e["video_s"] for e in events} == {"7:30": "40", "5:00": "700"}


def test_single_link_with_other_parts_field_unchanged():
    client, match_id = _create("https://youtu.be/AAAAAAAAAAA", "https://youtu.be/BBBBBBBBBBB")
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 1, "B": 1}
    assert "Partie 2" in client.get(f"/matches/{match_id}/codage").text
