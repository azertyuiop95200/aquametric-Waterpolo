"""P2-278 : sans aucun événement confirmé, « Toutes les statistiques du match » affichait deux tableaux de ~30 lignes
« — · non mesuré » (ouverts dans le rapport portable), « 0 événement non confirmé exclu » et une section individuelle vide.
Une phrase les remplace ; dès qu'un événement est confirmé, les tableaux reviennent."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2278-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_youtube_link_without_data_has_one_sentence():
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Rouen", "opponent": "Nice", "category": "Women",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    mid = int(r.headers["location"].split("/")[2])
    for url in (f"/matches/{mid}/analysis/report.html", f"/matches/{mid}/analysis/result"):
        html = client.get(url).text
        i = html.index('id="completeMatchStatistics"')
        section = html[i:html.index("</section>", i)]
        assert 'id="noConfirmedMeasurements"' in section
        assert "non mesuré" not in section
        assert "0 événement non confirmé exclu" not in section
        assert "Statistiques individuelles du match" not in section


def test_tables_come_back_with_a_confirmed_event():
    from types import SimpleNamespace as NS
    from jinja2 import Environment, FileSystemLoader
    from services.measurement_report import match_statistics
    ev = NS(id=1, event_type="goal", player_id=1, match_id=1, player=NS(id=1, name="Alice", cap_number=3),
            second=10, confidence="CONFIRMED", note="",
            context_meta=NS(perspective="for", phase_tag="power_play", quality_tag=""))
    stats = match_statistics(NS(events=[ev]))
    assert stats["team"]["basic"]["goals"] == 1
    env = Environment(loader=FileSystemLoader("templates"))
    html = env.get_template("analysis_all_measurements.html").render(
        snapshot={"statistics": stats}, match=NS(team=NS(name="Rouen"), opponent="Nice"))
    assert 'id="noConfirmedMeasurements"' not in html
    assert "Statistiques individuelles du match" in html and "Alice" in html
