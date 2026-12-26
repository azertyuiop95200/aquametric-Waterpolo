"""P1-1388 : côtés du bandeau prouvés aussi quand l'OCR colle le score aux noms (« GRANVILLE2-1LILLE », RapidOCR)."""
from services.analysis_diagnostics import analysis_diagnostics, coded_team_side, scoreboard_sides


def _rows(text_fmt, scores):
    return [{"second": float(i * 3), "home_score": a, "away_score": b, "ocr_confidence": .97,
             "raw_text": text_fmt.format(a=a, b=b), "period": 2, "clock_seconds": 360 - i * 3}
            for i, (a, b) in enumerate(scores)]


SCORES = [(2, 1)] * 4 + [(3, 1)] * 4 + [(3, 2)] * 4


def test_glued_full_names_prove_the_sides():
    rows = _rows("GRANVILLE{a}-{b}LILLE Q25:00", SCORES)  # lecture réelle du passage 517
    sides = scoreboard_sides(rows, (("Granville",), ("Lille",)))
    assert sides and (sides["left"], sides["right"], sides["own_side"]) == ("Granville", "Lille", "left")
    latest = analysis_diagnostics({"observations": rows, "candidates": []}, [],
                                  team_names=(("Granville",), ("Lille",)))["latest_repeated_score"]
    assert (latest["left_team"], latest["right_team"]) == ("Granville", "Lille")
    assert coded_team_side({"A": "Granville", "B": "Lille"}, latest) == "left"


def test_glued_broadcast_codes_and_reversed_order():
    assert scoreboard_sides(_rows("GRA{a}-{b}LIL Q25:00", SCORES), (("Granville",), ("Lille",)))["own_side"] == "left"
    assert scoreboard_sides(_rows("LILLE{b}-{a}GRANVILLE Q25:00", SCORES), (("Granville",), ("Lille",)))["own_side"] == "right"


def test_still_nothing_when_order_is_mixed_or_names_absent():
    mixed = _rows("GRANVILLE{a}-{b}LILLE", SCORES[:6]) + _rows("LILLE{b}-{a}GRANVILLE", SCORES[6:])
    assert scoreboard_sides(mixed, (("Granville",), ("Lille",))) is None
    assert scoreboard_sides(_rows("{a}-{b} Q25:00", SCORES), (("Granville",), ("Lille",))) is None
