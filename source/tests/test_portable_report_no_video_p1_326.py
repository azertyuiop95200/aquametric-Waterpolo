"""P1-326 : rapport exporté (/analysis/report.html) d'un match créé depuis des fichiers de stats, SANS vidéo. Il
annonçait « Vidéo identifiée mais non analysée … Le lien seul ne permet pas d'observer le match », « Analyse sans
mesures sportives », « La reconnaissance des actions n'est pas activée » et 9 mesures physiques « Non mesuré » — alors
qu'aucune vidéo ni aucun lien n'existe. Même règle que la page résultat (P2-217) : un avis « Match sans vidéo », les
statistiques codées restent."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n2,5:00,B,7,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1326-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_export_of_stats_only_match_says_no_video():
    client, match_id = _client_and_match()
    r = client.get(f"/matches/{match_id}/analysis/report.html")
    assert r.status_code == 200
    text = r.text
    assert 'id="noVideoAnalysis"' in text and "Match sans vidéo" in text
    assert "Vidéo identifiée mais non analysée" not in text
    assert "Le lien seul ne permet pas" not in text
    assert "Analyse sans mesures sportives" not in text
    assert "Vitesse de nage" not in text
    assert 'id="codingSummary"' in text  # les statistiques codées restent


def test_export_of_link_only_match_keeps_the_link_notice():
    from db import SessionLocal
    from models import Match
    client, match_id = _client_and_match()
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        m.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "Vidéo identifiée mais non analysée" in text
    assert 'id="noVideoAnalysis"' not in text
