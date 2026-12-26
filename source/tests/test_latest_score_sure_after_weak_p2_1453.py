"""P2-1453 : bandeau « GRANVILLE 1 - 1 LILLE » relu à 61 %, 63 % puis 77 % en fin de vidéo (sonde du passage 541, vidéo
unique Q1 → Q2) : « Dernier score relu : 1–0 à 44,8 s » et « 1–1 relu 2 fois, jusqu'à 51,2 s, non retenu », la lecture
sûre de 59,8 s citée nulle part, alors que le but candidat 1–0 → 1–1 était listé. Une lecture sûre précédée d'une lecture
en jeu du même score est retenue ; une lecture sûre isolée ne l'est toujours pas."""
from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away, conf, replay=False):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 2,
            "clock_seconds": None, "numbers": [home, away], "raw_text": f"GRANVILLE {home}-{away} LILLE Q2",
            "is_replay": replay, "is_break": False, "is_final": False}


BASE = [_row(31.48, 1, 0, .827), _row(34.14, 1, 0, .823), _row(44.81, 1, 0, .837)]


def test_sure_reading_after_weak_readings_of_the_same_score_is_retained():
    d = analysis_diagnostics({"observations": BASE + [_row(46.95, 1, 1, .608), _row(51.21, 1, 1, .627),
                                                      _row(59.75, 1, 1, .773)]}, [])
    assert d["latest_repeated_score"]["left"] == 1 and d["latest_repeated_score"]["right"] == 1
    assert d["latest_repeated_score"]["second"] == 59.75
    assert d["later_uncertain_score"] is None and d["later_uncertain_scores"] == []


def test_isolated_sure_reading_or_replay_confirmation_is_not_retained():
    d = analysis_diagnostics({"observations": BASE + [_row(59.75, 1, 1, .773)]}, [])
    assert (d["latest_repeated_score"]["left"], d["latest_repeated_score"]["right"]) == (1, 0)
    d = analysis_diagnostics({"observations": BASE + [_row(50.0, 1, 1, .9, replay=True), _row(59.75, 1, 1, .773)]}, [])
    assert (d["latest_repeated_score"]["left"], d["latest_repeated_score"]["right"]) == (1, 0)
