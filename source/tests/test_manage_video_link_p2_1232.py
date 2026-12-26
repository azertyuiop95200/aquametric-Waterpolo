"""P2-1232 : « Ajouter / gérer la vidéo » (espace d'analyse détaillé) et « Aucune vidéo pour ce match » (page du match)
menaient à la page du match, qui n'a AUCUN formulaire d'import vidéo. Le lien doit mener au formulaire d'import de la
page résultat (``#attachMatchVideo``, ou le volet ``#attachVideoDetails`` d'un match à lien)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402


def _client_and_match(video_url=""):
    from fastapi.testclient import TestClient
    from main import app
    from models import Club, Match, Team, User
    client = TestClient(app)
    email = f"p21232-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        club = Club(name="Caen", owner_id=user.id)
        db.add(club)
        db.flush()
        team = Team(owner_id=user.id, club_id=club.id, name=f"Caen {uuid.uuid4().hex[:6]}")
        db.add(team)
        db.flush()
        match = Match(owner_id=user.id, team_id=team.id, opponent="Sète", video_url=video_url,
                      video_source="youtube" if video_url else "none", status="created")
        db.add(match)
        db.commit()
        return client, match.id


def test_match_sans_video_mene_au_formulaire_d_import():
    client, mid = _client_and_match()
    page = client.get(f"/matches/{mid}").text
    assert 'id="noMatchVideo"' in page
    assert f'href="/matches/{mid}/analysis/result#attachMatchVideo"' in page
    workspace = client.get(f"/match-analysis/{mid}").text
    link = workspace.split('id="manageVideoLink"', 1)[1].split(">", 1)[0]
    assert f'/matches/{mid}/analysis/result#attachMatchVideo' in link
    result = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="attachMatchVideo"' in result  # la cible existe bien


def test_match_a_lien_ouvre_le_volet_d_import():
    client, mid = _client_and_match("https://youtu.be/abcdefghik1")
    workspace = client.get(f"/match-analysis/{mid}").text
    link = workspace.split('id="manageVideoLink"', 1)[1].split(">", 1)[0]
    assert f'/matches/{mid}/analysis/result#attachVideoDetails' in link
    result = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="attachVideoDetails"' in result


def test_p2_1233_lien_non_youtube_propose_l_import():
    """P2-1233 : page du match d'un lien non YouTube (pas de lecteur) : seul « Ouvrir la vidéo en ligne » était proposé."""
    client, mid = _client_and_match("https://vimeo.com/123456789")
    page = client.get(f"/matches/{mid}").text
    block = page.split('id="onlineVideoOnly"', 1)[1].split("</p>", 1)[0]
    assert "https://vimeo.com/123456789" in block
    assert f'href="/matches/{mid}/analysis/result#attachVideoDetails"' in block
    result = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="attachVideoDetails"' in result


def test_p2_1235_lien_youtube_lecteur_propose_capture_et_import():
    """P2-1235 : page du match d'un lien YouTube (lecteur intégré) : aucun lien vers la capture ni vers l'import."""
    client, mid = _client_and_match("https://youtu.be/abcdefghik1")
    page = client.get(f"/matches/{mid}").text
    assert 'id="yt"' in page
    block = page.split('id="embedVideoActions"', 1)[1].split("</p>", 1)[0]
    assert f'href="/matches/{mid}/analysis/browser-capture"' in block
    assert f'href="/matches/{mid}/analysis/result#attachVideoDetails"' in block
    assert client.get(f"/matches/{mid}/analysis/browser-capture").status_code == 200
