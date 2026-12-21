"""P2-216 : rapport statistique d'un match sans codage ni événement vérifié (lien YouTube seul) — le bandeau disait
« rapport construit à partir des événements vérifiés (chronologie approximée…) » pour un rapport entièrement vide ; il
dit maintenant que tout est non mesuré et comment l'obtenir. Les rapports nourris par des événements gardent l'ancien
bandeau ; la section tirs dit « Aucun tir codé » (P1-311), jamais « 0/0 »."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def test_empty_stats_report_says_nothing_measured():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2216-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                    follow_redirects=False)
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    page = client.get(f"/matches/{match_id}/statistiques")
    assert page.status_code == 200
    assert "Aucun codage statistique ni événement vérifié" in page.text
    assert "rapport construit à partir des événements vérifiés" not in page.text
    assert 'id="tirsNonCodes"' in page.text
    assert "0/0 (" not in page.text
