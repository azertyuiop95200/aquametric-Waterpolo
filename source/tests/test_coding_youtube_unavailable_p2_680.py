"""P2-680 : page de codage d'un match enregistré par lien YouTube. Lecteur bloqué (réseau, bloqueur de publicité,
pare-feu) ou vidéo non intégrable (erreurs YouTube 101 / 150, fréquentes pour les diffusions de match) : la page
affichait « Vidéo YouTube du match chargée » sans aucun lecteur visible ni explication (vérifié Chromium).
Désormais : « en cours de chargement… » puis « chargée » seulement quand le lecteur est prêt ; sinon alerte avec la
raison, le lien à ouvrir sur YouTube et ce qui reste possible (video_s jamais inventé)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _coding_page():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2680-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    return client.get(f"/matches/{match_id}/codage").text


def test_youtube_status_not_claimed_loaded_before_player_ready():
    page = _coding_page()
    assert '<span id="ytStatus">Lecteur YouTube du match en cours de chargement…</span>' in page
    assert "Vidéo YouTube du match chargée ; ou choisir" not in page
    # « chargée » n'est écrit que par onReady du lecteur.
    assert "onReady:()=>{ytOk=true;const s=$('#ytStatus');if(s)s.textContent='Vidéo YouTube du match chargée'" in page


def test_youtube_failures_are_explained():
    page = _coding_page()
    assert "tag.onerror=()=>ytProblem('lecteur YouTube non chargé : réseau, bloqueur de publicité ou pare-feu')" in page
    assert "setTimeout(()=>{if(!ytOk&&!ytFailed)ytProblem(" in page
    assert "c===101||c===150?\"le propriétaire de la vidéo n'autorise pas sa lecture sur un autre site\"" in page
    assert "'vidéo introuvable, privée ou supprimée'" in page
    assert "l\\'instant vidéo (video_s) n\\'est pas enregistré (rien n\\'est deviné)" in page
    assert "a.href='https://www.youtube.com/watch?v='+encodeURIComponent(id)" in page
    assert "n.setAttribute('role','alert')" in page


def test_late_player_clears_timeout_alert():
    """Réseau lent : lecteur prêt après l'alerte des 15 s → alerte retirée, note d'origine rétablie."""
    page = _coding_page()
    assert "if(s)s.textContent='Vidéo YouTube du match chargée';ytRestore();showPart()" in page
    assert "function ytRestore(){if(!ytFailed)return;ytFailed=false;" in page and "n.textContent=YT_NOTE" in page
