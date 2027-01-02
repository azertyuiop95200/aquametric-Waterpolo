"""P3-2731 (lacune 710–712) : écarts de période qui se compensent — la ligne « P1 : … » (P3-2705) et la ligne « P1 et P2 : écarts
qui se compensent … » (P3-2320) répétaient mot pour mot le constat du tableau de score lu en fin de P1. Dit une fois en détail."""
from tests.test_period_gap_board_end_p3_2320 import EVENTS, NAMES, SHEETS, _readings
from analytics.box_score import period_goal_checks

FULL = ("le tableau de score lu par la vidéo en fin de P1 (1–0 à 89,9 s de la vidéo) compte 1 but de cette équipe jusqu'à P1, "
        "comme le codage")


def test_constat_dit_une_fois_en_detail():
    out = period_goal_checks(SHEETS, EVENTS, NAMES, observations=_readings(), board_side="left")
    assert sum(line.count(FULL) for line in out) == 1, out
    assert out[0].startswith("P1 : Granville 2 buts sur la feuille de P1, 1 codé — le tableau de score lu par la vidéo compte "
                             "comme le codage jusqu'à P1 (détail avec les écarts qui se compensent, ci-dessous) : la feuille "
                             "est plutôt à vérifier"), out


def test_sans_compensation_inchange():
    events = [e for e in EVENTS if e["periode"] == 1]
    out = period_goal_checks({1: {"A": 2, "B": 0}}, events, NAMES, observations=_readings(), board_side="left")
    assert FULL in out[0], out


def test_interpreteur_pauses_entre_periodes():
    from services.autonomous_engine import build_auto_summary
    text = build_auto_summary([], [], [])["scientific_honesty"]
    assert "pauses entre périodes" in text and "quarts-temps" not in text
