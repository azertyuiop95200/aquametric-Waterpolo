"""P2-217 : page résultat d'un match créé depuis des fichiers de stats (aucune vidéo, aucun lien) — le bloc « Analyse
vidéo automatique » affichait « La fin du traitement… », « reconnaissance des actions non activée », « 0 lecture du
score », les mesures physiques… alors qu'aucun traitement vidéo n'a eu lieu, et l'étape 3 proposait « une analyse
Tracking 3D / Gemini du lien YouTube » sans lien. Un match avec lien garde ces blocs et la proposition."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = "periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,jeu_place\n1,6:00,B,2,tir,arret,jeu_place\n"


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2217-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_stats_only_match_has_no_video_processing_noise():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Adv"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="noVideoAnalysis"' in page
    assert "La fin du traitement ne signifie pas" not in page
    assert "lancez une analyse Tracking 3D / Gemini du lien YouTube" not in page
    assert "Nécessite le fichier vidéo (étape 1)." in page


def test_youtube_match_keeps_video_blocks_and_tracking_offer():
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                    follow_redirects=False)
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="noVideoAnalysis"' not in page
    assert 'id="trackingFromMatch"' in page
