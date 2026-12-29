"""P2-1455 : vidéo arrêtée en Q2 à 7:31 (sonde du passage 541, vidéo unique Q1 → Q2) : seul le trou de la fin de Q1
était signalé ; la fin de Q2, Q3 et Q4 non filmées n'étaient dites nulle part. Signalé seulement avec deux lectures en
jeu de la même période en fin de vidéo, jamais après une lecture « final », jamais en prolongation, et en Q4
seulement si le chrono décompte encore au-delà de 20 s."""
from services.analysis_diagnostics import analysis_diagnostics, video_end_unfilmed


def _row(second, period, clock, home=1, away=1, final=False):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": .88, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRANVILLE {home}-{away} LILLE Q{period}",
            "is_replay": False, "is_break": False, "is_final": final}


def test_video_stopped_in_q2_names_the_unfilmed_periods():
    rows = [_row(0, 1, 450, 0, 0), _row(5, 1, 445, 0, 0), _row(40, 2, 470), _row(51, 2, 459), _row(59.75, 2, 451)]
    d = analysis_diagnostics({"observations": rows}, [])
    assert d["video_end_unfilmed"] == {"period": 2, "clock": 451, "second": 59.75, "later_periods": [3, 4],
                                       # P3-1760 : première lecture confirmée de la période de l'arrêt
                                       "period_start": {"left": 1, "right": 1, "clock": 470, "second": 40.0},
                                       # P2-1940 : dernier score lu (gauche, droite)
                                       "score": [1, 1]}
    assert ("Vidéo arrêtée avant la fin du match (dernière lecture du tableau : Q2 7:31, à 59,8 s de la vidéo) : fin de "
            "Q2 et Q3, Q4 non filmées") in d["message"]


def test_q3_at_zero_and_q4_end():
    assert "Q4 non filmée" in analysis_diagnostics(
        {"observations": [_row(10, 3, 30), _row(40, 3, 0)]}, [])["message"]
    end = video_end_unfilmed([_row(10, 4, 100), _row(20, 4, 90)])
    assert end["later_periods"] == [] and end["period"] == 4


def test_not_reported_when_the_match_is_seen_to_end():
    assert video_end_unfilmed([_row(10, 4, 30), _row(20, 4, 15)]) is None       # Q4 presque finie (≤ 20 s)
    assert video_end_unfilmed([_row(10, 4, 100), _row(20, 4, 100)]) is None     # chrono arrêté : rien de prouvé
    assert video_end_unfilmed([_row(10, 2, 100), _row(20, 2, 90), _row(30, 2, 90, final=True)]) is None
    assert video_end_unfilmed([_row(10, 5, 100), _row(20, 5, 90)]) is None      # prolongation
    assert video_end_unfilmed([_row(10, 1, 300), _row(20, 2, 470)]) is None     # une seule lecture de Q2
    d = analysis_diagnostics({"observations": [_row(10, 4, 100), _row(20, 4, 15)]}, [])
    assert d["video_end_unfilmed"] is None and "Vidéo arrêtée" not in d["message"]
