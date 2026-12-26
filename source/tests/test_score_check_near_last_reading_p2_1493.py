"""P2-1493 : contrôle tableau / codage P2-1490 muet quand un but est codé à ± 20 s de la dernière lecture du tableau
(cas fréquent : le dernier but tombe en fin de vidéo). Une lecture sûre plus ancienne du MÊME score, relu sans
interruption jusqu'à la dernière, et loin de tout but codé, est prise à la place."""
from analytics.app_bridge import coded_score_at_reading, score_check
from services.analysis_diagnostics import analysis_diagnostics


def _goal(team, video):
    return {"type": "tir", "issue": "but", "equipe": team, "video_s": video, "periode": 1, "chrono": 300}


def _row(second, home, away, conf=.8, clock=300):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 1,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"{home} {away} Q1", "is_replay": False,
            "is_break": False, "is_final": False}


def test_diagnostics_list_uninterrupted_same_score_readings():
    rows = [_row(1000, 2, 1), _row(1040, 3, 1), _row(1100, 3, 2), _row(1150, 3, 2), _row(1160, 2, 2, conf=.4),
            _row(1197, 3, 2)]
    d = analysis_diagnostics({"observations": rows}, [])
    assert d["latest_repeated_score"]["second"] == 1197
    # Lecture faible d'un autre score ignorée ; arrêt à la première lecture sûre d'un autre score (3–1 à 1040 s).
    assert d["latest_same_seconds"] == [1197.0, 1150.0, 1100.0]


def test_goal_coded_near_last_reading_uses_earlier_same_score_reading():
    rows = [_goal("A", 100), _goal("B", 400), _goal("A", 700), _goal("A", 1185)]
    assert coded_score_at_reading(rows, 1197.0) is None  # avant : indécidable
    reading = coded_score_at_reading(rows, 1197.0, same_seconds=[1197.0, 1150.0, 1100.0])
    assert reading == {"A": 2, "B": 1, "after": 1, "second": 1150.0, "last": 1197.0}
    check = score_check({"A": 3, "B": 1}, {"left": 2, "right": 1, "second": 1197.0}, a_side="left",
                        reading_coded=reading)
    assert check["status"] == "partiel" and check["reading_coded_match"] is True
    assert ("le codage donnait 2–1 à cette dernière lecture (1150 s, même score relu sans interruption jusqu'à 1197 s), "
            "comme le tableau") in check["message"]


def test_extra_goal_before_earlier_reading_is_an_ecart():
    rows = [_goal("A", 100), _goal("B", 400), _goal("A", 700), _goal("A", 900), _goal("A", 1190)]
    reading = coded_score_at_reading(rows, 1197.0, same_seconds=[1197.0, 1160.0, 1120.0])
    assert reading["second"] == 1160.0 and (reading["A"], reading["B"], reading["after"]) == (3, 1, 1)
    check = score_check({"A": 4, "B": 1}, {"left": 2, "right": 1, "second": 1197.0}, a_side="left",
                        reading_coded=reading)
    assert check["status"] == "ecart" and "le codage donnait déjà 3–1 à ce moment" in check["message"]


def test_no_reading_far_from_coded_goals_stays_undecidable():
    rows = [_goal("A", 100), _goal("A", 1160), _goal("B", 1190)]
    assert coded_score_at_reading(rows, 1197.0, same_seconds=[1197.0, 1175.0, 1150.0]) is None
    # Instants invalides ignorés ; lecture postérieure à la dernière jamais prise.
    assert coded_score_at_reading(rows, 1197.0, same_seconds=["x", None, 1300.0, float("nan")]) is None
    # Sans but près de la dernière lecture : la dernière lecture reste celle utilisée, sans « last ».
    assert coded_score_at_reading([_goal("A", 100)], 1197.0, same_seconds=[1197.0, 1100.0]) == {
        "A": 1, "B": 0, "after": 0, "second": 1197.0}
