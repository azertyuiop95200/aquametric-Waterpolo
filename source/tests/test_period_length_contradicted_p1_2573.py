"""P1-2573 : durée de période réglée à 7:00 alors que le tableau lit « Q2 7:48 » (sonde 697 :
`sonde_un_fichier_pause.py --duree 7 --pause-board blank --tableaux juste`) — rien ne le disait : le début de Q1 non filmé
était compté « au moins 330 s » sur 7:00 et le but codé Q2 7:30 refusé « chrono invalide (période de 7:00) » sans lien
avec ce que montre la vidéo. La contradiction est dite ; la durée n'est jamais changée seule."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_length_contradicted


def _obs(second, period, clock, home=1, away=0):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _rows(q2_start=468):
    q1 = [_obs(k * 6.0, 1, 90 - k * 6) for k in range(15)]  # Q1 1:30 → 0:06
    q2 = [_obs(120.0 + k * 6.0, 2, q2_start - k * 6) for k in range(12)]
    return q1 + q2


def test_contradiction_found_and_said():
    found = period_length_contradicted(_rows(), 420)
    assert found == {"period": 2, "clock": 468, "second": 120.0}
    diag = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=420)
    assert diag["period_length_contradicted"]["clock"] == 468
    assert ("Durée de période réglée à 7:00 contredite par le tableau : Q2 7:48 lu à 120,0 s de la vidéo (chrono plus "
            "haut que 7:00, relu de suite)") in diag["message"]


def test_no_contradiction():
    assert period_length_contradicted(_rows(), 480) is None  # 8:00 réglées : Q2 7:48 possible
    assert period_length_contradicted(_rows(), None) is None  # durée non réglée : rien à contredire
    assert period_length_contradicted(_rows(q2_start=418), 420) is None  # 6:58 ≤ 7:00
    diag = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [])
    assert diag["period_length_contradicted"] is None and "contredite par le tableau" not in diag["message"]


def test_single_isolated_reading_ignored():
    rows = _rows(q2_start=418)
    rows[16] = dict(rows[16], clock_seconds=500)  # une lecture isolée mal lue (8:20) : pas une preuve
    assert period_length_contradicted(rows, 420) is None


def test_stats_page_rejected_rows_hint():
    from match_stats_routes import _coding_rows_not_counted_html
    text = "periode,chrono,equipe,joueur,type,issue\n2,07:30,B,9,tir,but\n"
    errors = ["ligne 2 : chrono invalide (période de 7:00)"]
    plain = _coding_rows_not_counted_html(text, errors, ("Granville", "Lille"), 420)
    assert "Chrono plus long que la durée de période réglée" in plain and "tableau lu par la vidéo" not in plain
    hinted = _coding_rows_not_counted_html(text, errors, ("Granville", "Lille"), 420,
                                           board_longer={"period": 2, "clock": 468, "second": 120.0})
    assert "Le tableau lu par la vidéo affiche P2 7:48 : les périodes de ce match durent sans doute plus" in hinted


def test_import_rejection_hint(monkeypatch):
    import match_stats_routes as msr
    found = {"period": 2, "clock": 468, "second": 120.0}
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: found if key == "period_length_contradicted" else None)
    errors = ["codage existant, ligne 3 : chrono invalide (période de 7:00)"]
    html = msr._board_longer_rejection_html(None, None, errors)
    assert 'id="boardLongerHint"' in html and "affiche P2 7:48" in html
    assert msr._board_longer_rejection_html(None, None, ["ligne 3 : instant non daté"]) == ""
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: None)
    assert msr._board_longer_rejection_html(None, None, errors) == ""


def test_coding_page_notice_p2_2574(monkeypatch):
    """P2-2574 : la page « Coder le match » refuse « P2 7:20 » sur 7:00 ; elle dit désormais ce que montre le tableau."""
    import uuid
    from fastapi.testclient import TestClient
    import match_stats_routes as msr
    from main import app
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p22574-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert 'id="boardLongerCoding"' not in client.get(f"/matches/{match_id}/codage").text
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: {"period": 2, "clock": 468, "second": 1.0}
                        if key == "period_length_contradicted" else None)
    html = client.get(f"/matches/{match_id}/codage").text
    assert 'id="boardLongerCoding"' in html and "affiche P2 7:48 : les périodes de ce match durent sans doute plus que" in html


def test_stats_banner_p2_2575(monkeypatch):
    """P2-2575 : en-tête de la page Statistiques « Périodes de 7:00 (paramètre du codage) » : contradiction du tableau dite."""
    import uuid
    from fastapi.testclient import TestClient
    import match_stats_routes as msr
    from db import SessionLocal
    from main import app
    from models import Match
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p22575-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (420, None))
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert "tableau lu par la vidéo affiche" not in msr._stats_source(db, match)[2]
        monkeypatch.setattr(msr, "_video_diag", lambda d, m, key: {"period": 2, "clock": 468, "second": 1.0}
                            if key == "period_length_contradicted" else None)
        banner = msr._stats_source(db, match)[2]
    assert "Périodes de 7:00 (paramètre du codage)" in banner
    assert "À vérifier : le tableau lu par la vidéo affiche P2 7:48, plus que cette durée" in banner
