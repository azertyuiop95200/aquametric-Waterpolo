"""P2-1261 : DÉBUT de période absent de la vidéo (fichiers Q1 puis Q2, le second commencé en cours de période). Signalé
seulement avec une durée de période RÉGLÉE (le défaut 480 s ferait signaler 60 s à tort sur un match à 4 × 7 min) ; si
la fin de Q1 manque aussi, un seul morceau (la vidéo écoulée n'est comptée qu'une fois). Rien n'est compté."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_end_gaps


def _row(second, period, clock, home=3, away=2):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def _rows(last_q1=390, first_q2=300, gap_s=2.0):
    rows = [_row(0, 1, last_q1 + 30), _row(10, 1, last_q1 + 20), _row(20, 1, last_q1 + 10), _row(30, 1, last_q1)]
    t = 30 + gap_s
    rows += [_row(t, 2, first_q2), _row(t + 10, 2, first_q2 - 10), _row(t + 20, 2, first_q2 - 20)]
    return rows


def test_end_and_start_missing_make_one_gap():
    gaps = period_end_gaps(_rows(), period_s=420)
    assert len(gaps) == 1
    g = gaps[0]
    assert (g["kind"], g["clock_before"], g["clock_after"], g["period_length_s"]) == ("period_junction", 390, 300, 420)
    # 390 (fin de Q1) + 120 (début de Q2) − 2 s de vidéo écoulée, comptées une seule fois.
    assert g["missing_play_s"] == 508.0
    d = analysis_diagnostics({"observations": _rows()}, [], period_s=420)
    assert [x["label"] for x in d["unfilmed_gaps"]] == [
        "fin de Q1 et début de Q2 : dernier chrono lu 6:30 à 30,0 s, puis Q2 lu 5:00 dès 32,0 s de la vidéo "
        "(période réglée à 7:00), au moins 508 s de jeu absentes"]
    assert "au moins 508 s de jeu absentes)" in d["message"] and "de jeu au chrono" not in d["message"]
    assert "au moins 508 s de jeu absentes" in d["message"]


def test_without_explicit_setting_only_end_is_reported():
    gaps = period_end_gaps(_rows())
    assert [(g["kind"], g["missing_play_s"]) for g in gaps] == [("period_end", 388.0)]
    d = analysis_diagnostics({"observations": _rows()}, [])
    assert d["unfilmed_gaps"][0]["label"].startswith("fin de Q1 : dernier chrono lu 6:30")


def test_start_only_when_end_of_period_was_filmed():
    # Q1 lu jusqu'à 0:03, puis Q2 lu 6:00 deux secondes après, période réglée 8 min : début de Q2 absent (≥ 118 s).
    rows = _rows(last_q1=3, first_q2=360)
    gaps = period_end_gaps(rows, period_s=480)
    assert [(g["kind"], g["clock_after"], g["missing_play_s"]) for g in gaps] == [("period_junction", 360, 121.0)]
    # Q1 sans chrono corroboré (lectures isolées) : début seul.
    rows = [_row(0, 1, 100), _row(30, 1, None), _row(32, 2, 360), _row(42, 2, 350), _row(52, 2, 340)]
    gaps = period_end_gaps(rows, period_s=480)
    assert [(g["kind"], g["missing_play_s"]) for g in gaps] == [("period_start", 118.0)]
    assert analysis_diagnostics({"observations": rows}, [], period_s=480)["unfilmed_gaps"][0]["label"] == (
        "début de Q2 : premier chrono lu 6:00 à 32,0 s de la vidéo (période réglée à 8:00), au moins 118 s de jeu absentes")


def test_period_starting_on_video_or_doubtful_reading_is_not_reported():
    # Q2 lu à 7:00 (= durée réglée) : rien ne manque au début.
    rows = [_row(0, 1, 15), _row(10, 1, 5), _row(130, 2, 420), _row(140, 2, 410)]
    assert period_end_gaps(rows, period_s=420) == []
    # premier chrono de Q2 > durée réglée (réglage faux ou OCR) : rien sur le début.
    rows = [_row(0, 1, 15), _row(10, 1, 5), _row(130, 2, 470), _row(140, 2, 460)]
    assert period_end_gaps(rows, period_s=420) == []
    # chrono de Q2 qui MONTE (temps écoulé) : aucune conclusion.
    rows = [_row(0, 1, 15), _row(10, 1, 5), _row(130, 2, 60), _row(140, 2, 70)]
    assert period_end_gaps(rows, period_s=420) == []
    # prolongation (Q5) : sa durée n'est pas celle d'une période.
    rows = [_row(0, 4, 15), _row(10, 4, 5), _row(130, 5, 60), _row(140, 5, 50)]
    assert period_end_gaps(rows, period_s=420) == []


def test_explicit_setting_is_read_from_database_never_the_default():
    import os
    import re
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from db import SessionLocal
    from main import app
    from match_stats_models import MatchStatSettings
    from models import Match
    from services.analysis_product import _explicit_period_s

    client = TestClient(app)
    client.post("/register", data={"name": "O", "email": f"ps-{uuid.uuid4().hex[:8]}@e.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "A", "opponent": "B"},
                    files={"files": ("j.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n", "text/csv")},
                    follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    with SessionLocal() as db:
        match = db.get(Match, mid)
        if db.query(MatchStatSettings).filter_by(match_id=mid).first() is None:
            assert _explicit_period_s(db, match) is None
            db.add(MatchStatSettings(match_id=mid, owner_id=match.owner_id, period_s=420))
        else:
            db.query(MatchStatSettings).filter_by(match_id=mid).update({"period_s": 420})
        db.commit()
        assert _explicit_period_s(db, match) == 420
