"""P2-1495 : but lu au tableau au BORD de la vidéo (premier / dernier score lu une seule fois) : les contrôles P2-1387
(équipe du but) et P2-1386 (but lu sans but codé) le voient quand le score voisin est lu au moins deux fois."""
from analytics.scoreboard_clock import board_goals_without_coded_goal, coded_goal_team_mismatch

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, _goal


def _r(second, left, right, conf=.9):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": conf}


# 3–2 lu de 0 à 120 s, puis 4–2 (but à gauche) lu UNE seule fois, à 130 s : dernière lecture de la vidéo
END = [_r(t, 3, 2) for t in range(0, 121, 10)] + [_r(130, 4, 2)]
# 2–2 lu une seule fois à 0 s (première lecture), puis 3–2 (but à gauche) de 10 à 120 s
START = [_r(0, 2, 2)] + [_r(t, 3, 2) for t in range(10, 121, 10)]


def test_team_mismatch_seen_at_the_end_and_the_start_of_the_video():
    assert coded_goal_team_mismatch([_goal(126, "B")], END, "left", NAMES) == [
        "Lille but codé à 126 s de vidéo ; au même moment le tableau montre un but de Granville (3–2 → 4–2 entre 120 s "
        "et 130 s) — équipe du but à vérifier."]
    assert coded_goal_team_mismatch([_goal(126, "A")], END, "left", NAMES) == []
    assert coded_goal_team_mismatch([_goal(4, "B")], START, "left", NAMES) == [
        "Lille but codé à 4 s de vidéo ; au même moment le tableau montre un but de Granville (2–2 → 3–2 entre 0 s "
        "et 10 s) — équipe du but à vérifier."]


def test_board_goal_without_coded_goal_seen_at_the_end_of_the_video():
    # codage jusqu'à 125 s (un but à 40 s, une action à 125 s), but lu à la fin sans but codé
    events = [_goal(40, "A"), {"type": "passe", "equipe": "A", "video_s": 125}]
    assert board_goals_without_coded_goal(events, END) == [(120.0, 130.0, (3, 2), (4, 2))]


def test_nothing_when_both_sides_are_read_once_or_in_the_middle():
    # une seule lecture des deux côtés du passage : rien
    once = [_r(0, 3, 2), _r(10, 4, 2)]
    assert coded_goal_team_mismatch([_goal(5, "B")], once, "left", NAMES) == []
    # score lu une seule fois AU MILIEU de la vidéo : toujours ignoré (lecture douteuse)
    middle = [_r(t, 3, 2) for t in range(0, 61, 10)] + [_r(70, 4, 2)] + [_r(t, 3, 2) for t in range(80, 141, 10)]
    assert coded_goal_team_mismatch([_goal(66, "B")], middle, "left", NAMES) == []
    # dernière lecture qui redescend : ignorée
    down = [_r(t, 3, 2) for t in range(0, 121, 10)] + [_r(130, 3, 1)]
    assert coded_goal_team_mismatch([_goal(126, "B")], down, "left", NAMES) == []
