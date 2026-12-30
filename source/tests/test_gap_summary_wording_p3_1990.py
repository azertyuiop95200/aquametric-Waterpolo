"""P3-1990 : résumé des morceaux absents « 1 morceau de jeu absent de la vidéo aux changements de période (au moins 27 s de
jeu au chrono) » : la quantité d'un morceau de fin / début de période est une borne (chrono − vidéo écoulée entre les deux
lectures), pas un temps au chrono (la page Statistiques dit « 0:30 de jeu au chrono, dont au moins 27 s non filmées »,
P3-1980). Morceau à l'intérieur d'une période : « environ N s de jeu au chrono » inchangé."""
from services.analysis_diagnostics import analysis_diagnostics


def _row(second, period, clock, home=1, away=0):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def test_period_end_gap_summary_is_a_lower_bound():
    # Q1 décompte jusqu'à 0:30, chrono figé 0:30, puis Q2 8:00 3 s plus tard (sonde 639 --q1-coupe 60)
    rows = [_row(t, 1, 90 - t) for t in range(0, 61, 10)] + [_row(75, 1, 30), _row(89.9, 1, 30)]
    rows += [_row(93.1, 2, 476), _row(103, 2, 466), _row(113, 2, 456)]
    d = analysis_diagnostics({"observations": rows}, [])
    msg = d["message"]
    assert "1 morceau de jeu absent de la vidéo aux changements de période (au moins 27 s de jeu absentes) :" in msg
    assert "de jeu au chrono" not in msg


def test_inner_gap_summary_unchanged():
    # Q1 : chrono 7:00 → 6:00 en 10 s de vidéo : environ 50 s de jeu au chrono absentes
    rows = [_row(0, 1, 440), _row(10, 1, 430), _row(20, 1, 420), _row(30, 1, 360), _row(40, 1, 350), _row(50, 1, 340)]
    d = analysis_diagnostics({"observations": rows}, [])
    assert "à l’intérieur des périodes filmées (environ 50 s de jeu au chrono)" in d["message"]
