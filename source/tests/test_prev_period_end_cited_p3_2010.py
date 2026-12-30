"""P3-2010 (lacune du passage 640) : l'écart entre les feuilles des périodes précédentes et le tableau renvoyait à la première
lecture de la période de l'arrêt (« le tableau lu en P2 7:58 (1–0, première lecture de P2) ») alors que la fin de la période
précédente est lue (P1 0:00, 1–0) : plus tôt, et aucun but ne peut la suivre dans P1. Rien n'est corrigé ni affirmé."""
from analytics.app_bridge import score_check
from services.analysis_diagnostics import video_end_unfilmed

OCR = {"left": 1, "right": 1, "second": 179.9}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
START = {"left": 1, "right": 0, "clock": 478.0, "second": 92.0}
PREV = {"left": 1, "right": 0, "clock": 0.0, "second": 88.0, "period": 1}


def _msg(prev=PREV, clock=0.0, q=Q, ocr=OCR):
    end = {"period": 2, "clock": clock, "second": 179.9, "later_periods": [3, 4], "period_start": START}
    if prev is not None:
        end["prev_period_end"] = prev
    return score_check({"A": sum(v["A"] for v in q.values()), "B": sum(v["B"] for v in q.values())}, ocr, source="feuille", a_side="left", video_end=end, sheet_period_goals=q)["message"]


def test_fin_de_la_periode_precedente_lue_citee():
    msg = _msg()
    assert ("L'écart apparaît avant P2 : le tableau lu à la fin de P1 (P1 0:00, 1–0) compte déjà moins de buts que la feuille "
            "de P1.") in msg, msg
    assert "première lecture de P2" not in msg
    # arrêt en cours de P2 (branche P3-1760) : feuille de P2 1–1, tableau 2–1 à l'arrêt
    msg = _msg(clock=120.0, q={**Q, 2: {"A": 1, "B": 1}}, ocr={"left": 2, "right": 1, "second": 179.9})
    assert "le tableau lu à la fin de P1 (P1 0:00, 1–0) compte déjà moins de buts que la feuille de P1, un but" in msg, msg


def test_fin_precedente_conforme_ou_absente_premiere_lecture():
    for prev in (None, dict(PREV, left=2), dict(PREV, clock=12.0)):
        msg = _msg(prev)
        assert "le tableau lu en P2 7:58 (1–0, première lecture de P2) compte déjà moins" in msg, (prev, msg)
        assert "à la fin de P1" not in msg


def _row(period, clock, l, r, second):
    return {"period": period, "clock_seconds": clock, "home_score": l, "away_score": r,
            "second": second, "score_state_confirmed": True, "status": "playing", "confidence": 0.95}


def test_diagnostic_porte_la_fin_de_periode_precedente():
    rows = [_row(1, 30, 1, 0, 60), _row(1, 0, 1, 0, 88), _row(2, 478, 1, 0, 92), _row(2, 300, 1, 1, 150), _row(2, 200, 1, 1, 179)]
    end = video_end_unfilmed(rows)
    assert end is not None, end
    assert end.get("prev_period_end", {}).get("clock") == 0, end
    assert (end["prev_period_end"]["left"], end["prev_period_end"]["right"], end["prev_period_end"]["period"]) == (1, 0, 1)
