"""P3-2320 : écarts de période qui se compensent (feuille de P1 2 buts / 1 codé, de P2 1 but / 2 codés) dont le but codé le
plus proche du changement de période n'est pas vu changer au tableau (marqué pendant un début de P2 non filmé) : le score lu
au tableau en fin de P1, qui compte comme le codage, désigne la feuille comme le fichier à vérifier."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _readings():
    # Fichier 1 : Q1 1:30 → 0:00 (1–0 dès 32 s) ; fichier 2 : Q2 4:56 → 3:30, déjà 2–0 (but marqué avant, non filmé).
    q1 = [_obs(t, 1 if t > 31 else 0, 0, 1, max(0, int(90 - t))) for t in (0.0, 12.8, 25.7, 32.1, 51.4, 77.0, 86.0, 89.9)]
    q2 = [_obs(93.1 + 6 * k, 2, 0, 2, 296 - 6 * k) for k in range(5)]
    return q1 + q2


def _goal(team, period, chrono, video_s):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono, "video_s": video_s}


EVENTS = [_goal("A", 1, 60, 30), _goal("A", 2, 297, 91), _goal("B", 2, 259, 130)]
SHEETS = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_board_at_period_end_agrees_with_coding():
    out = " ".join(period_goal_checks(SHEETS, EVENTS, NAMES, observations=_readings(), board_side="left"))
    assert ("but de Granville codé P2 4:57, le plus proche du changement de période, et le tableau de score lu par la vidéo "
            "en fin de P1 (1–0 à 89,9 s de la vidéo) compte 1 but de cette équipe jusqu'à P1, comme le codage : c'est plutôt "
            "la feuille qui le compte dans l'autre période") in out, out


def test_nothing_affirmed_without_proof():
    # Côté du bandeau non prouvé, côté inverse (le tableau compte 0 pour Granville), sans lectures : « à vérifier ».
    for kw in ({}, {"board_side": "right"}):
        out = " ".join(period_goal_checks(SHEETS, EVENTS, NAMES, observations=_readings(), **kw))
        assert "le plus proche du changement de période, à vérifier" in out, out
    assert "à vérifier" in " ".join(period_goal_checks(SHEETS, EVENTS, NAMES, board_side="left"))
    # Tableau qui compte comme la feuille (2–0 en fin de P1) : il ne désigne pas la feuille.
    board = [dict(o, home_score=2) if o["period"] == 1 and o["second"] > 80 else o for o in _readings()]
    out = " ".join(period_goal_checks(SHEETS, EVENTS, NAMES, observations=board, board_side="left"))
    assert "comme le codage" not in out and "à vérifier" in out, out
