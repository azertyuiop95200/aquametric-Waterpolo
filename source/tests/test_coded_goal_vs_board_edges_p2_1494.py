"""P2-1494 : contrôle par but P2-1385 aveugle dans les 90 premières / dernières secondes lues (deux lectures exigées de
20 à 90 s après — ou avant — le but codé) : un but en trop codé juste avant la fin de la vidéo passait sans un mot."""
from analytics.scoreboard_clock import coded_goals_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(seconds, score=(3, 2), conf=.9):
    return [{"second": float(t), "home_score": score[0], "away_score": score[1], "ocr_confidence": conf, "period": 4,
             "clock_seconds": 100} for t in seconds]


def _goal(video, team="A"):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": 4, "chrono": 60,
            "video_s": video}


def test_goal_coded_near_end_with_single_last_reading_after_is_flagged():
    obs = _obs([1000, 1040, 1080, 1120, 1180])  # dernière lecture 1180 s, 60 s après le but codé à 1120 - …
    msgs = coded_goals_vs_board([_goal(1140)], obs, NAMES)
    assert len(msgs) == 1 and msgs[0].startswith("Granville but codé P4 01:00 à 1140 s de vidéo ; le tableau lu affiche "
                                                 "3–2 sans changement de 1080 s à 1180 s")


def test_goal_coded_near_start_with_single_first_reading_before_is_flagged():
    obs = _obs([10, 80, 120, 160])
    assert len(coded_goals_vs_board([_goal(50)], obs, NAMES)) == 1


def test_single_reading_not_at_video_edge_or_on_both_sides_is_not_judged():
    # Une seule lecture fiable après le but, mais d'autres lectures fiables plus tard (hors fenêtre) : rien.
    obs = _obs([1000, 1040, 1080, 1180, 1300])
    assert coded_goals_vs_board([_goal(1140)], obs, NAMES) == []
    # Une seule lecture de chaque côté (première et dernière de la vidéo) : rien.
    assert coded_goals_vs_board([_goal(100)], _obs([40, 160]), NAMES) == []
    # La lecture finale montre le but : rien.
    changed = _obs([1000, 1040, 1080]) + _obs([1180], score=(4, 2))
    assert coded_goals_vs_board([_goal(1140)], changed, NAMES) == []
