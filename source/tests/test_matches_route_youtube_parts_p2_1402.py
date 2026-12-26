"""P2-1402 : POST /matches (bouton « Analyser sur téléphone » / formulaire sans JavaScript) avec plusieurs liens YouTube
(« Autres liens YouTube du même match », ou « Q1 : lien ; Q2 : lien » dans le champ principal) et un journal de stats à
colonne « partie ». Les autres liens étaient ignorés : partie 2 perdue sans un mot, but de la partie 2 rejeté
(« partie 2 inconnue », score 1 – 0 au lieu de 1 – 1) ; le champ principal à libellés était refusé (« http/https »)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

HEAD = "periode,chrono,equipe,joueur,type,issue,partie,video_s\n"
ROWS = "1,7:30,A,4,tir,but,1,40\n2,5:00,B,7,tir,but,2,100\n"


def _client():
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21402-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _post(client, video_url, extra="", stats=True, video=None):
    files = [("files", ("ev.csv", (HEAD + ROWS).encode(), "text/csv"))] if stats else []
    if video:
        files.append(("video_file", video))
    return client.post("/matches", files=files or None, data={
        "team_name": "Granville", "category": "Women", "opponent": "Rivales", "video_url": video_url,
        "extra_video_urls": extra}, follow_redirects=False)


def test_other_links_field_and_main_field_links_are_parts():
    for video_url, extra in (("https://youtu.be/AAAAAAAAAAA", "https://youtu.be/BBBBBBBBBBB"),
                             ("Q1 : https://youtu.be/AAAAAAAAAAA ; Q2 : https://youtu.be/BBBBBBBBBBB", "")):
        client = _client()
        r = _post(client, video_url, extra)
        assert r.status_code == 303, r.text
        match_id = int(r.headers["location"].split("/")[2])
        assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 1, "B": 1}
        page = client.get(f"/matches/{match_id}/codage").text
        assert 'data-youtube-id="AAAAAAAAAAA"' in page and "Partie 2" in page


def test_invalid_other_links_refused_and_nothing_created():
    client = _client()
    r = _post(client, "https://youtu.be/AAAAAAAAAAA", "https://example.com/video", stats=False)
    assert r.status_code == 400 and "Liens refusés" in r.text


def test_single_link_unchanged():
    client = _client()
    r = _post(client, "https://youtu.be/AAAAAAAAAAA", stats=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    assert "Partie 2" not in client.get(f"/matches/{match_id}/codage").text
