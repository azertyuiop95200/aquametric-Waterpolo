"""P3-2705 (lacune 708) : « P1 : Granville 2 buts sur la feuille de P1, 1 codé » sans rappeler dans la même ligne que le tableau
de score lu par la vidéo en fin de P1 (1–0) compte comme le codage (dit seulement au contrôle suivant)."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


READINGS = [_obs(t, 1 if t > 31 else 0, 0, 1, max(0, int(90 - t))) for t in (0.0, 12.8, 25.7, 32.1, 51.4, 77.0, 86.0, 89.9)]
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 60, "video_s": 30}]


def test_board_end_confirms_coding_in_same_line():
    out = period_goal_checks({1: {"A": 2, "B": 0}}, EVENTS, NAMES, observations=READINGS, board_side="left")
    assert out[0].startswith(
        "P1 : Granville 2 buts sur la feuille de P1, 1 codé — le tableau de score lu par la vidéo en fin de P1 (1–0 à 89,9 s "
        "de la vidéo) compte 1 but de cette équipe jusqu'à P1, comme le codage : la feuille est plutôt à vérifier"), out
    team = period_goal_checks({1: {"A": 2, "B": 0}}, EVENTS, NAMES, observations=READINGS, board_side="left", doc="tableau")
    assert ": le tableau d'équipes est plutôt à vérifier" in team[0], team  # P3-2801 : tableau d'équipes nommé


def test_nothing_without_proven_side_or_when_board_counts_like_sheet():
    assert "comme le codage" not in period_goal_checks({1: {"A": 2, "B": 0}}, EVENTS, NAMES, observations=READINGS)[0]
    board = [dict(o, home_score=2) if o["second"] > 80 else o for o in READINGS]
    assert "comme le codage" not in period_goal_checks({1: {"A": 2, "B": 0}}, EVENTS, NAMES, observations=board,
                                                       board_side="left")[0]
