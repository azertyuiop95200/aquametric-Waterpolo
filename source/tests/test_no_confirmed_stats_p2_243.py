"""P2-243 : match créé depuis un fichier de stats (aucun événement confirmé). Le rapport portable et la page résultat
affichaient un tableau « Buts : Non mesuré » pour les deux équipes juste au-dessus du « score codé 4 – 2 » : juste au
sens strict, trompeur pour le lecteur. Le tableau est remplacé par une phrase qui renvoie aux statistiques codées, sans
jamais présenter le codage comme confirmé / vérifié."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n2,5:00,B,7,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2243-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_portable_report_points_to_coded_stats_instead_of_unmeasured_table():
    client, match_id = _client_and_match()
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="noConfirmedStats"' in text and 'href="#codingSummary"' in text
    assert "ne sont pas des événements confirmés" in text
    section = text.split("Statistiques confirmées dans le dossier", 1)[1].split('id="codingSummary"', 1)[0]
    assert "Non mesuré" not in section and "<table>" not in section
    assert 'id="codingSummary"' in text


def test_result_page_points_to_coded_stats_instead_of_unmeasured_table():
    # Section visible seulement quand une vidéo / un lien existe (P2-217) : match YouTube codé à la main.
    from db import SessionLocal
    from models import Match
    client, match_id = _client_and_match()
    with SessionLocal() as db:
        db.get(Match, match_id).video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    text = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="noConfirmedStats"' in text
    section = text.split("Statistiques sportives vérifiées", 1)[1].split("</section>", 1)[0]
    assert "non mesuré" not in section and "metric-table" not in section
    assert "ne sont pas présentés comme vérifiés" in section


def test_table_kept_when_a_confirmed_event_exists():
    from db import SessionLocal
    from models import Event
    client, match_id = _client_and_match()
    with SessionLocal() as db:
        db.add(Event(match_id=match_id, second=12.0, event_type="goal", confidence="CONFIRMED", source="manual"))
        db.commit()
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="noConfirmedStats"' not in text
    section = text.split("Statistiques confirmées dans le dossier", 1)[1].split("</table>", 1)[0]
    assert "<th>Mesure</th>" in section
