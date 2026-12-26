"""P2-1392 : journal à colonne « partie » importé depuis la page de codage PENDANT l'assemblage des parties vidéo importées
(vidéo assemblée pas encore enregistrée) : le refus des lignes « partie 2 » parlait de liens YouTube. Il dit désormais
que les parties sont en cours d'assemblage et de réimporter ensuite (lignes toujours refusées : rien n'est deviné)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import video_action_routes
from main import app
from tests.tiny_video import tiny_mp4

JOURNAL = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n1,7:00,Granville,7,tir,but,0.2,1\n2,7:00,Granville,4,tir,but,0.3,2\n"


def test_part_rows_refused_during_assembly_say_so(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **k: None)  # assemblage « en cours »
    client = TestClient(app)
    assert client.post("/register", data={"name": "C", "email": f"p21392-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}"},
                    files=[("video_file", ("Q1.mp4", tiny_mp4(91), "video/mp4")),
                           ("video_file", ("Q2.mp4", tiny_mp4(92), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"},
                    files=[("files", ("journal.csv", JOURNAL.encode(), "text/csv"))], follow_redirects=True)
    page = r.text
    assert "partie 2 inconnue" in page
    assert "en cours d’assemblage" in page and "réimporter ce fichier" in page
    assert "pour des liens YouTube" not in page
