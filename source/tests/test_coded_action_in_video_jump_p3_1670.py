"""P3-1670 : action codée avec un instant vidéo au saut de la vidéo (fin de P1 lue puis P2 déjà avancée), alors que
son chrono codé tombe dans le passage non filmé : dit, jamais corrigé."""
from analytics.scoreboard_clock import coding_vs_board, usable_readings


def _obs():
    out = []
    for k in range(10):  # P1 0:09 → 0:00 de 80,9 s à 89,9 s
        out.append({"second": 80.9 + k, "period": 1, "clock_seconds": 9 - k, "home_score": 1, "away_score": 0})
    for k in range(12):  # P2 5:56 → … dès 93,2 s (début de P2 non filmé)
        out.append({"second": 93.2 + k, "period": 2, "clock_seconds": 356 - k, "home_score": 2, "away_score": 0})
    return out


def _goal(video, period, chrono):
    return {"type": "tir", "issue": "but", "equipe": "A", "joueur": "4", "periode": period, "chrono": chrono,
            "video_s": video}


NAMES = {"A": "Granville", "B": "Lille"}


def test_goal_coded_in_unfilmed_start_of_period_is_said():
    obs = _obs()
    msgs = coding_vs_board([_goal(91.0, 2, 475)], usable_readings(obs), NAMES, observations=obs)
    assert len(msgs) == 1
    m = msgs[0]
    assert m.startswith("Granville but codé P2 7:55 à 91 s de vidéo : le tableau lit P1 0:00 à 89,9 s puis P2 5:56 à 93,2 s")
    assert "passage absent de la vidéo" in m and "rien n'est corrigé" in m


def test_action_reachable_or_far_from_jump_says_nothing():
    obs = _obs()
    # P2 5:58 à 91 s : atteignable (le chrono a pu courir 2 s) → rien affirmé.
    assert coding_vs_board([_goal(91.0, 2, 358)], usable_readings(obs), NAMES, observations=obs) == []
    # Fin de P1 cohérente (P1 0:00 à 90,5 s) → rien.
    assert coding_vs_board([_goal(90.5, 1, 0)], usable_readings(obs), NAMES, observations=obs) == []


def test_action_after_unfilmed_end_of_period_is_said():
    obs = [{"second": 50.0 + k, "period": 1, "clock_seconds": 120 - k} for k in range(10)]  # P1 2:00 → 1:51
    obs += [{"second": 62.0 + k, "period": 2, "clock_seconds": 480 - k} for k in range(10)]  # P2 8:00 dès 62 s
    msgs = coding_vs_board([_goal(60.0, 1, 30)], usable_readings(obs), NAMES, observations=obs)
    assert len(msgs) == 1 and "P1 0:30 à 60 s de vidéo" in msgs[0] and "P1 1:51 à 59 s puis P2 8:00 à 62 s" in msgs[0]


def test_single_misread_at_boundary_is_not_enough():
    obs = [{"second": 80.9 + k, "period": 1, "clock_seconds": 9 - k} for k in range(10)]
    obs.append({"second": 93.2, "period": 2, "clock_seconds": 356})  # lecture isolée, non confirmée
    assert coding_vs_board([_goal(91.0, 2, 475)], usable_readings(obs), NAMES, observations=obs) == []
