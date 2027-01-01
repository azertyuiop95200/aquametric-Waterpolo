"""P2-2604 (sonde 700 : périodes réglées à 7:00, but de Lille « P2 7:08 » rejeté à l'import, chrono invalide) : le contrôle
des buts codés avec le tableau disait « But lu au tableau (1–0 → 1–1) … sans but codé à moins de 20 s — but oublié au
codage » : le but a été codé, c'est la ligne rejetée qui manque. Désormais nommée ; sans rejet : inchangé."""
from analytics.scoreboard_clock import board_goals_messages


def _obs():
    out = [{"second": float(s), "period": 1, "clock_seconds": 90 - s, "home_score": 1, "away_score": 0,
            "ocr_confidence": .9} for s in range(0, 90, 4)]
    out += [{"second": 90.0 + s, "period": 2, "clock_seconds": 464 - s, "home_score": 1,
             "away_score": 0 if s < 40 else 1, "ocr_confidence": .9} for s in range(0, 90, 2)]
    return out


EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 60, "video_s": 30.0},
          {"type": "tir", "issue": "arret", "equipe": "A", "periode": 2, "chrono": 400, "video_s": 170.0}]
NAMES = {"A": "Granville", "B": "Lille"}
REJ = [{"error": "Q2.xml, ligne 2 (action n° 2, début 40 s) : chrono invalide (période de 7:00)", "periode": "2",
        "chrono": "7:04", "equipe": "B", "joueur": "9", "type": "tir", "issue": "but"}]


def test_rejected_goal_named():
    msgs = board_goals_messages(EVENTS, _obs(), NAMES, placed_goals=True, rejected=REJ)
    m = [x for x in msgs if "1–0 → 1–1" in x]
    assert m and ("sans but compté à moins de 20 s ; le but de Lille codé P2 7:04, rejeté au dernier import (chrono "
                  "invalide (période de 7:00) ; non compté), est lu au tableau à ce moment : sans doute ce but") in m[0], msgs
    assert "oublié au codage" not in m[0]


def test_without_or_far_rejection_unchanged():
    plain = [x for x in board_goals_messages(EVENTS, _obs(), NAMES, placed_goals=True) if "1–0 → 1–1" in x]
    assert plain and "but oublié au codage" in plain[0]
    far = [dict(REJ[0], chrono="3:00")]
    other = [x for x in board_goals_messages(EVENTS, _obs(), NAMES, placed_goals=True, rejected=far) if "1–0 → 1–1" in x]
    assert "but oublié au codage" in other[0]
