from tracking3d.reference import align_goals


def test_restart_whistles_are_found_from_game_clock():
    # 3 buts aux temps de jeu 60, 100, 200 ; reprises réelles 95, 160, 290 ; sifflets parasites autour
    goals = [60.0, 100.0, 200.0]
    true = [95.0, 160.0, 290.0]
    whistles = [5.0, 30.0, 70.0, 95.0, 120.0, 140.0, 160.0, 200.0, 250.0, 290.0, 330.0]
    score = lambda w: 0.8 if w in true else 0.05      # scène de remise en jeu avant les vraies reprises
    assert align_goals(whistles, goals, 5.0, 600.0, score) == true
