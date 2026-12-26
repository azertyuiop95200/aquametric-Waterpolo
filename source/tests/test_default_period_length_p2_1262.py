"""P2-1262 : la page de codage enregistre la durée de période dès la 1re sauvegarde (sélecteur à 8 min par défaut). Une
ligne 4 × 8 min ne se distingue donc pas d'un réglage jamais touché : sur un match à 4 × 7 min, le début de chaque période
était signalé « au moins 60 s de jeu absentes » à tort. Cette durée n'est retenue que si le bandeau la confirme (une
période lue au-delà de 7:00) ; une autre durée réglée (7 min…) reste prise telle quelle."""
import os
import re
import uuid

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_length_evidenced


def _row(second, period, clock, home=3, away=2):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def _youth_rows():
    # Match à 4 × 7 min : Q1 de 7:00 à 0:05, Q2 lu dès 7:00 deux secondes après (pause coupée), jamais au-delà de 7:00.
    return [_row(0, 1, 420), _row(10, 1, 410), _row(400, 1, 15), _row(410, 1, 5),
            _row(412, 2, 420), _row(422, 2, 410), _row(432, 2, 400)]


def test_evidence_needs_two_agreeing_readings_above_seven_minutes():
    assert not period_length_evidenced(_youth_rows(), 480)
    seniors = [_row(0, 1, 480), _row(10, 1, 470), _row(20, 1, 460)]
    assert period_length_evidenced(seniors, 480)
    # une seule lecture au-delà de 7:00 (erreur d'OCR possible) ne suffit pas
    assert not period_length_evidenced([_row(0, 1, 470), _row(10, 1, 400), _row(20, 1, 390)], 480)


def test_youth_match_with_default_row_reports_nothing_at_period_start():
    # Avec 480 s pris pour argent comptant, le début de Q2 était signalé (60 s) à tort.
    d = analysis_diagnostics({"observations": _youth_rows()}, [], period_s=480)
    assert any("début de Q2" in g["label"] for g in d["unfilmed_gaps"])
    _settings_check(_youth_rows(), period_s=480, overtime_s=0, expected=None)


def test_default_row_kept_when_video_shows_eight_minute_periods():
    rows = [_row(0, 1, 480), _row(10, 1, 470), _row(20, 1, 15), _row(30, 1, 5), _row(32, 2, 360), _row(42, 2, 350)]
    _settings_check(rows, period_s=480, overtime_s=0, expected=480)


def test_other_lengths_and_overtime_rows_are_explicit():
    _settings_check(_youth_rows(), period_s=420, overtime_s=0, expected=420)
    _settings_check(_youth_rows(), period_s=480, overtime_s=180, expected=480)


def _settings_check(rows, period_s, overtime_s, expected):
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from db import SessionLocal
    from main import app
    from match_stats_models import MatchStatSettings
    from models import Match
    from services.analysis_product import _explicit_period_s

    client = TestClient(app)
    client.post("/register", data={"name": "O", "email": f"dp-{uuid.uuid4().hex[:8]}@e.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "A", "opponent": "B"},
                    files={"files": ("j.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n", "text/csv")},
                    follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    with SessionLocal() as db:
        match = db.get(Match, mid)
        row = db.query(MatchStatSettings).filter_by(match_id=mid).first()
        if row is None:
            row = MatchStatSettings(match_id=mid, owner_id=match.owner_id)
            db.add(row)
        row.period_s, row.overtime_s = period_s, overtime_s
        db.commit()
        assert _explicit_period_s(db, match, rows) == expected
