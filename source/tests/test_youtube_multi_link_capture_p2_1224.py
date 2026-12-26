"""P2-1224 : match en plusieurs liens YouTube. (1) Les boutons « Analyser le lien » / « Reprendre sur ordinateur » ouvraient la
capture CLASSIQUE (lien principal seul, rattachée à aucune partie) qui, plus récente, remplaçait l'agrégat des parties et se
présentait comme l'analyse de tout le match ; (2) ``?partie=2`` non calée = JSON brut, ``?partie=9`` = « Dossier de match
indisponible » alors que le match existe."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402
from models import Match  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghij{q}" for q in range(1, 5))


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21224y-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _match(client, device="phone"):
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": device}, follow_redirects=False)
    assert r.status_code == 303
    return int(r.headers["location"].split("/")[2])


def test_result_page_capture_buttons_open_a_part():
    client = _client()
    mid = _match(client)
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert f'id="captureTabLink" href="/matches/{mid}/analysis/browser-capture?partie=1"' in page
    assert "Capturer la partie 1 (partage d’onglet" in page
    assert f'href="/matches/{mid}/analysis/browser-capture">' not in page  # plus aucune capture classique proposée
    # Un seul lien : inchangé.
    r = client.post("/analysis/url/create", data={"team_name": "Y", "opponent": "Adv", "video_url": "https://youtu.be/abcdefghij1",
                                                  "input_device": "phone"}, follow_redirects=False)
    single = int(r.headers["location"].split("/")[2])
    assert f'id="captureTabLink" href="/matches/{single}/analysis/browser-capture">' in client.get(f"/matches/{single}/analysis/result").text


def test_classic_capture_page_warns_and_part_refusals_are_readable():
    client = _client()
    mid = _match(client, "desktop")
    base = f"/matches/{mid}/analysis/browser-capture"
    plain = client.get(base).text
    assert 'id="youtubeUnlinkedCapture"' in plain and "4 liens YouTube" in plain and f"{base}?partie=1" in plain
    assert 'id="youtubeUnlinkedCapture"' not in client.get(base + "?partie=1").text
    html = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}  # navigateur ; sinon détail JSON inchangé (P2-525)
    assert client.get(base + "?partie=2").json()["detail"].startswith("Début de la partie 2 inconnu")
    late = client.get(base + "?partie=2", headers=html)
    assert late.status_code == 409 and 'id="youtubePartRefused"' in late.text and "Début de la partie 2 inconnu" in late.text
    assert "youtubeParts" in late.text and not late.text.lstrip().startswith("{")
    unknown = client.get(base + "?partie=9", headers=html)
    assert unknown.status_code == 404 and "partie 9 inconnue (4 lien(s)" in unknown.text
    assert "Dossier de match indisponible" not in unknown.text
    # Le match d'un autre compte reste introuvable (aucune fuite par ce chemin).
    other = _client()
    assert "youtubePartRefused" not in other.get(base + "?partie=9", headers=html).text


def test_unlinked_capture_of_multi_link_match_is_said_in_report():
    from models import VisionAnalysis
    from match_stats_models import MatchCapturePart
    from services.analysis_product import analysis_snapshot
    client = _client()
    mid = _match(client)
    with SessionLocal() as db:
        db.add(VisionAnalysis(match_id=mid, duration_seconds=50, sample_count=3, source_kind="browser_capture"))
        db.commit()
        snap = analysis_snapshot(db, db.get(Match, mid))
    assert snap["youtube_unlinked_capture"] == {"parts": 4}
    assert snap["vision"]["limitations"][0].startswith("Ce match a 4 liens YouTube, mais cette capture n'est rattachée à aucune partie")
    # Capture rattachée à une partie : agrégat, pas cette réserve.
    with SessionLocal() as db:
        v = VisionAnalysis(match_id=mid, duration_seconds=60, sample_count=4, source_kind="browser_capture")
        db.add(v)
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u{mid}-1", part=1, offset_s=0.0, vision_id=v.id))
        db.commit()
        snap = analysis_snapshot(db, db.get(Match, mid))
    assert "youtube_unlinked_capture" not in snap
    assert not any("rattachée à aucune partie" in x for x in snap["vision"]["limitations"])
