"""P2-407 : plusieurs liens YouTube d'un même match collés sur UNE ligne (« ; », « | », sans espace) ou tous dans le
champ principal : chaque partie est gardée, dans l'ordre ; avant, la 2e vidéo était perdue sans le dire."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.video import normalize_video_url as norm, youtube_video_id
from services.youtube_parts import parse_links


def test_links_glued_or_separated_by_symbols_are_all_kept():
    for text in ("https://youtu.be/AAAAAAAAAAA;https://youtu.be/BBBBBBBBBBB",
                 "https://youtu.be/AAAAAAAAAAA | https://youtu.be/BBBBBBBBBBB",
                 "https://youtu.be/AAAAAAAAAAAhttps://youtu.be/BBBBBBBBBBB",
                 "Q1 : https://youtu.be/AAAAAAAAAAA…  Q2 : https://www.youtube.com/watch?v=BBBBBBBBBBB&amp;t=4"):
        parts, errors = parse_links(text)
        assert not errors and [p["video_id"] for p in parts] == ["AAAAAAAAAAA", "BBBBBBBBBBB"], (text, parts, errors)
        assert all("https" not in p["url"][8:] and "…" not in p["url"] and "&amp;" not in p["url"] for p in parts)
    # Le lien sous le chemin d'un autre site reste refusé (pas découpé en lien YouTube).
    assert youtube_video_id(norm("https://evil.example/https://youtu.be/AAAAAAAAAAA")) == ""


def test_all_links_pasted_in_main_field_become_parts(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from match_stats_models import MatchYoutubeParts
    from services.youtube_parts import loads
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2407-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales",
        "video_url": "Q1 https://youtu.be/AAAAAAAAAAA ; Q2 https://youtu.be/BBBBBBBBBBB",
        "extra_video_urls": "Q3 https://youtu.be/CCCCCCCCCCC", "input_device": "desktop"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert "partie=1" in r.headers["location"]
    db = SessionLocal()
    try:
        row = db.query(MatchYoutubeParts).filter_by(match_id=match_id).first()
        assert row is not None
        assert [p["video_id"] for p in loads(row.parts_json)] == ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"]
    finally:
        db.close()
    # Même vidéo dans le champ principal et dans « autres parties » : refus explicite, rien n'est créé.
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales",
        "video_url": "https://youtu.be/AAAAAAAAAAA https://youtu.be/BBBBBBBBBBB",
        "extra_video_urls": "https://youtu.be/BBBBBBBBBBB", "input_device": "desktop"}, follow_redirects=False)
    assert r.status_code == 400 and "déjà listée" in r.text
