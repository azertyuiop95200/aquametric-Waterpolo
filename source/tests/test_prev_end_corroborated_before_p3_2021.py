"""P3-2021 (sonde 642) : fin de P1 lue une seule fois (P1 0:00, 1–0, lecture non confirmée seule) puis but de Lille dans le
début non filmé de Q2 (première lecture de Q2 : 1–1) : la fin de P1 n'était ni confirmée ni relue à l'identique, donc
l'écart avec la feuille de P1 (2–0) renvoyait à « P2 6:00 (1–1, première lecture de P2) … pour une équipe » — comparaison
moins nette (le but de Lille de Q2 y est déjà). Même score que la lecture confirmée précédente de P1 : la fin de P1 est citée.
Score différent de la lecture précédente : non citée (inchangé)."""
from services.analysis_diagnostics import video_end_unfilmed


def _row(period, clock, l, r, second, confirmed=True):
    return {"period": period, "clock_seconds": clock, "home_score": l, "away_score": r,
            "second": second, "score_state_confirmed": confirmed, "status": "playing", "confidence": 0.95}


def _rows(end_score=(1, 0)):
    return [_row(1, 26, 1, 0, 64), _row(1, 13, 1, 0, 77), _row(1, 0, *end_score, 89.9, confirmed=False),
            _row(2, 360, 1, 1, 93), _row(2, 360, 1, 1, 96), _row(2, 300, 1, 1, 150), _row(2, 290, 1, 1, 179)]


def test_fin_de_p1_corroboree_par_la_lecture_precedente():
    end = video_end_unfilmed(_rows())
    assert end is not None
    prev = end.get("prev_period_end")
    assert prev and (prev["left"], prev["right"], prev["clock"], prev["period"]) == (1, 0, 0, 1), end


def test_fin_de_p1_differente_de_la_lecture_precedente_non_citee():
    end = video_end_unfilmed(_rows(end_score=(2, 0)))
    assert end is not None
    assert "prev_period_end" not in end, end
