"""P2-282 (passage 181) : la table « Phase de jeu » de l'analyse tactique affichait « Supériorité (6c5) : 0 — Aucune
séquence codée explicitement » juste sous le tableau du codage qui compte des possessions 6c5. La colonne compte les
séquences vérifiées sur la vidéo ; sans elles, la ligne renvoie au codage de la même situation."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _match_with_codage(csv_text):
    client = TestClient(app)
    email = f"phase-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "P", "email": email, "password": "password123"}, follow_redirects=False)
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("m.csv", csv_text.encode(), "text/csv")},
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client.get(f"/matches/{match_id}/analysis/result").text


def test_power_play_phase_points_to_coded_possessions():
    csv_text = ("periode,chrono,equipe,joueur,type,issue,situation\n"
                "1,07:00,A,4,tir,but,superiorite\n1,07:00,A,,possession,but,superiorite\n"
                "1,06:00,A,,possession,tir_rate,superiorite\n1,06:00,A,5,tir,arret,superiorite\n"
                "1,05:00,B,7,tir,arret,jeu_place\n1,04:00,B,3,tir,but,jeu_place\n")
    html = _match_with_codage(csv_text)
    assert "Séquences vérifiées (vidéo)" in html
    assert 'data-situation="superiorite"' in html
    assert "Le codage contient cette situation (2 possessions codées, 1 but)" in html
    # Pas de contre-attaque codée : la phrase générique reste.
    assert 'data-situation="contre_attaque"' not in html
    assert "Aucune séquence codée explicitement" in html


def test_without_codage_phase_rows_keep_generic_summary():
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p-{uuid.uuid4().hex[:8]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'class="phase-coded"' not in html


def test_even_attack_without_coded_situation_is_said_default_p2_1485():
    """P2-1485 : aucune situation codée → « Attaque à égalité » ne dit plus « Le codage contient cette situation » pour des
    tirs rangés en jeu placé par défaut (colonne situation vide)."""
    csv_text = ("periode,chrono,equipe,joueur,type,issue\n"
                "1,07:00,A,4,tir,but\n1,05:00,B,7,tir,arret\n1,04:00,B,3,tir,but\n2,03:00,A,5,tir,but\n")
    html = _match_with_codage(csv_text)
    assert 'data-situation="jeu_place"' in html
    assert ("Situation non codée : 3 buts du codage (hors penalties) rangés en jeu placé par défaut, non vérifié"
            in html)
    assert "Le codage contient cette situation (0 possession codée, 3 buts)" not in html
