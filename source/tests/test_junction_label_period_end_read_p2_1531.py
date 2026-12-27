"""P2-1531 : Q1 lue jusqu'à 0:00 puis Q2 lue dès 5:56 (durée réglée 7:00) : seul le début de Q2 manque. Le libellé
disait « fin de Q1 et début de Q2 » (diagnostic) et « Q1 0:00 → Q2 5:56 » (contrôle du score) ; il dit maintenant
« début de Q2 ». Fin de Q1 réellement manquante (Q1 lue jusqu'à 6:30) : inchangé (test P2-1261)."""
from analytics.app_bridge import unfilmed_goal_pieces
from services.analysis_diagnostics import analysis_diagnostics


def _row(second, period, clock, home, away):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def _rows():
    rows = [_row(s, 1, 30 - s, 1, 0) for s in (0, 10, 20, 30)]
    return rows + [_row(33.2 + 10 * k, 2, 356 - 10 * k, 1, 1) for k in range(3)]


def test_label_says_start_of_next_period_only():
    d = analysis_diagnostics({"observations": _rows()}, [], period_s=420)
    [g] = d["unfilmed_gaps"]
    assert g["kind"] == "period_junction"
    assert g["label"].startswith("début de Q2 : dernier chrono lu 0:00 à 30,0 s, puis Q2 lu 5:56 dès 33,2 s")
    assert "fin de Q1" not in g["label"]
    [piece] = unfilmed_goal_pieces(d)
    assert piece["label"] == "début de Q2 → Q2 5:56"
