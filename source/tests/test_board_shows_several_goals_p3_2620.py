"""P3-2620 (sonde 702) : feuille de mi-temps qui compte moins de buts que le codage alors que le tableau de score lu par la
vidéo montre PLUSIEURS de ces buts codés à leur instant vidéo : les dire tous, pas « un de ces buts codés »."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _readings():
    out = []
    # Q1 filmée de 0 à 60 s (0–0 → 1–0 vers 30 s), Q2 de 100 à 160 s (1–0 → 2–0 vers 130 s).
    for t in (2.0, 10.0, 18.0, 26.0, 29.0, 32.0, 40.0, 50.0, 58.0):
        out.append(_obs(t, 1 if t > 30 else 0, 0, 1, int(300 - t)))
    for t in (102.0, 110.0, 118.0, 126.0, 129.0, 132.0, 140.0, 150.0, 158.0):
        out.append(_obs(t, 2 if t > 130 else 1, 0, 2, int(400 - (t - 100))))
    return out


def _goal(team, period, chrono, video_s):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono, "video_s": video_s}


def test_all_goals_seen_on_board_are_named():
    events = [_goal("A", 1, 270, 30.5), _goal("A", 2, 370, 130.5), _goal("A", 2, 300, None)]
    halves = {1: {"A": 1, "B": 0}}
    out = " ".join(period_goal_checks(halves, events, NAMES, halves=True, observations=_readings(), board_side="left"))
    assert ("(le tableau de score lu par la vidéo montre 2 de ces 3 buts codés : en P1 (0–0 → 1–0 entre 29,0 s et 32,0 s "
            "de la vidéo), en P2 (1–0 → 2–0 entre 129,0 s et 132,0 s de la vidéo))") in out
    assert "montre un de ces buts codés" not in out


def test_every_coded_goal_seen():
    events = [_goal("A", 1, 270, 30.5), _goal("A", 2, 370, 130.5)]
    halves = {1: {"A": 1, "B": 0}}
    out = " ".join(period_goal_checks(halves, events, NAMES, halves=True, observations=_readings(), board_side="left"))
    assert "montre ces 2 buts codés : en P1 (" in out
