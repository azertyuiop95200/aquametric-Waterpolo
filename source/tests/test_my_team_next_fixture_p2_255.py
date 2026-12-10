"""P2-255 : « Mon équipe » affichait comme « Prochain match » le 1er match de la saison (« 09-12 », déjà joué le
10 décembre) et listait des matchs passés dans « Prochains adversaires »."""
import os
import uuid
from types import SimpleNamespace as NS

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_upcoming_fixtures_skip_played_and_finished():
    from main import _upcoming_fixtures
    rows = [NS(start_text="2026-09-12 20:00", status="scheduled"), NS(start_text="2026-12-10 20:00", status="finished"),
            NS(start_text="2026-12-10 20:30", status="scheduled"), NS(start_text="2027-01-09 20:00", status="scheduled"),
            NS(start_text="", status="scheduled")]
    got = _upcoming_fixtures(rows, today="2026-12-10")
    assert [r.start_text for r in got] == ["2026-12-10 20:30", "2027-01-09 20:00"]
    assert _upcoming_fixtures(rows, today="2027-06-01") == []


def test_my_team_next_match_is_not_in_the_past():
    import datetime as dt
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2255-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    page = client.get("/my-team").text
    kpi = page[page.index("<span>Prochain match</span>"):]
    kpi = kpi[:kpi.index("</article>")]
    today = dt.datetime.now(dt.timezone.utc).date()
    if today.isoformat() > "2026-09-12":
        assert "09-12" not in kpi and "12/09" not in kpi, kpi
    shown = kpi.split("<b>")[1].split("</b>")[0]
    if shown != "—":
        day, month = (int(x) for x in shown.split("/"))
        assert (today.month, today.day) <= (month, day) or month < 9  # date à venir (saison sept. → mai)
    else:
        assert "Aucun match à venir" in kpi and 'id="noUpcomingFixtures"' in page
