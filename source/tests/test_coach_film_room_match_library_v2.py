from pathlib import Path
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_knowledge_compiles_and_is_visual_coach_grade():
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    env.get_template("knowledge.html")
    page = read("templates/knowledge.html")
    assert page.count("{{ frame(") >= 25
    assert page.count("{{ freeze(") >= 20
    assert page.count("youtube-nocookie.com/embed/") >= 4
    assert 'data-wing-reference="O1-O5-2to3m"' in page
    assert "Séance vidéo coach" in page
    assert "VIDEO → ARRÊT → LECTURE → CORRECTION → PISCINE" in page
    assert "Israël féminin U20" in page


def _client():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3102b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _library_ids():
    from sqlalchemy import select
    from db import SessionLocal
    from models import MatchLibraryItem

    with SessionLocal() as db:
        return {row.external_key: row.id for row in db.scalars(select(MatchLibraryItem)).all()}


def test_match_library_reviews_every_seeded_reference_match():
    """P3-102 : chaque match de référence semé a sa fiche RÉELLEMENT servie (page premium), avec les deux équipes et le
    score publié. L'ancien gabarit « detail » (jamais rendu, et porteur de chiffres tactiques non sourcés) est retiré."""
    from services.club_data import LIBRARY_MATCHES

    keys = [
        "EA-CLW-2024-FINAL-SABA-OLY",
        "EA-CLW-2025-FINAL-SABA-SA",
        "WA-U20W-2025-SF-ESP-GRE",
        "WA-U20W-2025-F-USA-ESP",
        "WA-U20W-2025-BRONZE-ITA-GRE",
        "WA-U20W-2025-7TH-CRO-BRA",
    ]
    client = _client()
    ids = _library_ids()
    seeded = {m["external_key"]: m for m in LIBRARY_MATCHES}
    for key in keys:
        assert key in ids, key
        html = client.get(f"/analysis-library/{ids[key]}").text
        item = seeded[key]
        assert item["team_a"] in html and item["team_b"] in html, key
        assert f"{item['score_a']}" in html and f"{item['score_b']}" in html, key
        # fiche servie : chaque buteuse renvoie vers son profil (résolveur de nom sûr)
        if any(p[0] == item["team_a"] for p in item["players"]):
            assert "/intelligence/player?name=" in html, key
    assert "FILM ROOM" in client.get("/analysis-library").text


def test_embeddable_library_matches_stay_inside_the_site():
    client = _client()
    ids = _library_ids()
    overview = client.get("/analysis-library").text
    for key, video_id in (("EA-CLW-2024-FINAL-SABA-OLY", "pIJu8tQT7-I"), ("WA-U20W-2025-SF-ESP-GRE", "bF-Am10VtF4")):
        assert f"/embed/{video_id}" in overview
        detail = client.get(f"/analysis-library/{ids[key]}").text
        assert f"/embed/{video_id}" in detail, key
        assert "Open official video" not in detail


def test_separate_tactics_entry_stays_removed():
    base = read("templates/base.html")
    assert 'href="/tactical-chess"' not in base
    assert base.count("Tactique & Connaissance") >= 1
