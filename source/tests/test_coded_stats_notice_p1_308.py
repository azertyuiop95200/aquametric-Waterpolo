"""P1-308 : match créé depuis des fichiers de stats — les pages qui lisent seulement les événements tagués
(rapport coach, analyse approfondie, analyse tactique) affichaient « 0 événement » / « Score tagué —–— » sans dire où
étaient les statistiques importées ; les pages vision / interpréteur parlaient d'une « source tierce » et proposaient
une analyse automatique impossible (aucune vidéo)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,7:30,A,4,tir,but,jeu_place,4,10,
1,6:55,B,7,tir,arret,jeu_place,6,8,
2,5:00,B,7,tir,but,jeu_place,5,10,
3,4:00,A,5,tir,but,contre_attaque,2,10,
4,3:00,A,3,perte,,,,,
"""


def _stats_only_match():
    client = TestClient(app)
    email = f"p1308-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Coach", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_tagged_event_pages_point_to_imported_stats_with_coded_score():
    client, match_id = _stats_only_match()
    for page in ("report", "intelligence", "tactics", ""):
        html = client.get(f"/matches/{match_id}/{page}".rstrip("/")).text
        assert "STATISTIQUES CODÉES OU IMPORTÉES" in html, page
        assert "5 actions codées" in html and "2 – 1 Rivales" in html, page
        assert f'href="/matches/{match_id}/statistiques"' in html, page


def test_pages_without_coding_show_no_notice():
    client = TestClient(app)
    email = f"p1308b-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                    follow_redirects=False)
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    for page in ("report", "intelligence", "tactics", ""):
        assert "STATISTIQUES CODÉES OU IMPORTÉES" not in client.get(f"/matches/{match_id}/{page}".rstrip("/")).text, page
    # Lien seul : la page vision garde l'explication « source tierce », l'interpréteur n'offre pas d'analyse impossible.
    assert "Source tierce" in client.get(f"/matches/{match_id}/vision").text
    autonomy = client.get(f"/matches/{match_id}/autonomy").text
    assert "/autonomy/run" not in autonomy and "un lien seul ne suffit pas" in autonomy


def test_vision_and_autonomy_without_any_video_explain_instead_of_offering_a_run():
    client, match_id = _stats_only_match()
    vision = client.get(f"/matches/{match_id}/vision").text
    assert "Aucune vidéo pour ce match" in vision and "Source tierce" not in vision
    assert f"/matches/{match_id}/analysis/result#attachMatchVideo" in vision
    autonomy = client.get(f"/matches/{match_id}/autonomy").text
    assert "/autonomy/run" not in autonomy and "ce match n’a aucune vidéo" in autonomy
    # La route refuse toujours (garde-fou serveur inchangé).
    assert client.post(f"/matches/{match_id}/autonomy/run").status_code == 400
