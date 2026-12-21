"""P2-683 : page de codage d'un match en plusieurs liens YouTube. Partie 2 non intégrable (erreur 150) puis retour à
la partie 1 lisible : l'alerte « Lecture YouTube impossible ici (partie 2) » restait affichée et le statut restait
« Lecteur YouTube indisponible » (constaté passage 374, vérifié Chromium avec un lecteur simulé). Désormais l'alerte
est retirée en changeant de partie ou dès que la lecture démarre ; une nouvelle erreur la réaffiche."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _coding_page():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2683-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA",
                                                  "extra_video_urls": "https://www.youtube.com/watch?v=BBBBBBBBBBB",
                                                  "input_device": "phone"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    page = client.get(f"/matches/{match_id}/codage").text
    assert 'data-part="1"' in page
    return page


def test_changing_part_clears_previous_part_alert():
    page = _coding_page()
    assert "i>=PARTS.length)return;ytRestore();cur=i;yt.loadVideoById(" in page


def test_playback_start_clears_alert_and_status():
    page = _coding_page()
    assert "onStateChange:e=>{if(e.data===1)ytRestore();" in page
    assert "const s=$('#ytStatus');if(s&&ytOk)s.textContent='Vidéo YouTube du match chargée'" in page
