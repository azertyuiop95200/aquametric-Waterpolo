"""P2-1970 : fin de période absente de la vidéo quand le chrono est resté FIGÉ avant la coupure (arrêt de jeu, pause
filmée : « Q1 0:30 » lu 30 s de suite, puis directement Q2 8:00). Avant, la dernière lecture de Q1 n'était « corroborée »
que par une lecture précédente qui décompte : le chrono figé l'empêchait, et rien ne disait que la fin de Q1 manquait
(« temps en tête … sur 3:00 de jeu filmé » alors que 0:30 de Q1 ne l'étaient pas ; sonde 637)."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_end_gaps


def _row(second, period, clock, home=1, away=0):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def _rows(frozen=(64.2, 77.0, 89.9), q1_clock=30):
    rows = [_row(38.5, 1, 51), _row(51.4, 1, 38)] + [_row(t, 1, q1_clock) for t in frozen]
    return rows + [_row(93.1, 2, 476), _row(105.9, 2, 463), _row(118.7, 2, 450)]


def test_frozen_clock_before_cut_reports_end_of_period():
    gaps = period_end_gaps(_rows())
    assert [(g["kind"], g["clock_before"], g["second_before"]) for g in gaps] == [("period_end", 30, 89.9)]
    # temps écoulé compté depuis la DERNIÈRE lecture figée : 30 − 3,2 s
    assert gaps[0]["missing_play_s"] == 26.8
    d = analysis_diagnostics({"observations": _rows()}, [])
    assert d["unfilmed_gaps"][0]["label"].startswith("fin de Q1 : dernier chrono lu 0:30 à 89,9 s, puis Q2 dès 93,1 s")


def test_frozen_clock_reaching_zero_is_not_a_gap():
    # chrono figé à 0:00 (fin de Q1 filmée, pause) : rien ne manque
    assert period_end_gaps(_rows(q1_clock=0)) == []


def test_frozen_run_only_without_descending_reading_stays_silent():
    # lectures de Q1 toutes figées (aucune ne décompte) : pas de preuve que le chrono est le temps restant
    rows = [_row(t, 1, 30) for t in (64.2, 77.0, 89.9)] + [_row(93.1, 2, 476), _row(105.9, 2, 463), _row(118.7, 2, 450)]
    assert period_end_gaps(rows) == []


def test_frozen_clock_at_start_of_next_period_reports_start_p2_1971():
    # 2ᵉ fichier ouvert à Q2 6:00 chrono arrêté (lu 3 fois), puis 5:50 : début de Q2 absent (période réglée à 8:00)
    rows = [_row(0, 1, 30), _row(10, 1, 20), _row(20, 1, 10), _row(30, 1, 0)]
    rows += [_row(t, 2, 360) for t in (32, 42, 52)] + [_row(62, 2, 350), _row(72, 2, 340)]
    gaps = period_end_gaps(rows, period_s=480)
    assert [(g["kind"], g["clock_after"], g["missing_play_s"]) for g in gaps] == [("period_junction", 360, 118.0)]
    # chrono de Q2 figé sans jamais décompter ensuite : rien (pas de preuve que c'est le temps restant)
    rows = rows[:7]
    assert period_end_gaps(rows, period_s=480) == []
