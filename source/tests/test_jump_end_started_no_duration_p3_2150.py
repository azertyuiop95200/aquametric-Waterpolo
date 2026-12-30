"""P3-2150 (lacune 653 (2)) : saut de la vidéo entre la fin de P1 lue à 0:40 et P2 lue dès 5:00, 40,2 s plus loin, durée
de période non réglée : « début de P2 non filmé si les périodes durent plus de 5:40 » comptait toute la vidéo du saut comme
du jeu de P2 et taisait le cas où la fin de P1 occupe cette vidéo (périodes de 5:00 à 5:40 : un morceau manque aussi). Même
cas, durée réglée, dans la note de variation de bandeau : fin et début comptés ensemble (comme P3-2132)."""
from analytics.scoreboard_clock import video_jump_between
from services.autonomous_engine import _across_period_jump_note


def _obs(second, period, clock):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": 0, "away_score": 0,
            "ocr_confidence": 0.95}


def _readings(after_clock):
    obs = [_obs(float(s), 1, 80 - s) for s in range(0, 40, 4)] + [_obs(39.8, 1, 40)]
    obs += [_obs(80.0 + s, 2, after_clock - s) for s in range(0, 20, 4)]
    return obs


def test_scoreboard_jump_counts_end_of_period_p3_2150():
    text = video_jump_between(_readings(300), 39.8, 80)
    assert text == ("P1 0:40 puis P2 5:00 en 40,2 s de vidéo : fin de P1 ou début de P2 non filmés si les périodes durent "
                    "plus de 5:00 (début de P2 s'ils durent plus de 5:40)"), text
    # chrono court après le saut : début de P2 sûr, inchangé (P3-2042)
    assert video_jump_between(_readings(90), 39.8, 80).endswith("début de P2 non filmé (une période dure au moins 3:00)")
    # fin de P1 lue à 0:00 : inchangé
    obs = [_obs(float(s), 1, 10 - s) for s in range(0, 10, 2)] + [_obs(10.0, 1, 0)]
    obs += [_obs(13.0 + s, 2, 356 - s) for s in range(0, 20, 2)]
    assert video_jump_between(obs, 10, 13).endswith("début de P2 non filmé si les périodes durent plus de 5:59")


def test_scoreboard_jump_end_started_sure_p3_2150():
    # P2 lue dès 2:20 après 40 s de vidéo, fin de P1 à 0:30 : début de P2 seul non sûr (2:20 + 40 s + 20 s > 3:00),
    # mais un morceau manque forcément (2:20 + 10 s + 20 s ≤ 3:00).
    obs = [_obs(float(s), 1, 70 - s) for s in range(0, 40, 4)] + [_obs(39.8, 1, 30)]
    obs += [_obs(80.0 + s, 2, 140 - s) for s in range(0, 20, 4)]
    text = video_jump_between(obs, 39.8, 80)
    assert text.endswith("fin de P1 ou début de P2 non filmés (une période dure au moins 3:00)"), text


def test_autonomous_note_end_started_p3_2150():
    prev, row = {"second": 39.8, "period": 1, "clock_seconds": 40}, {"second": 80, "period": 2, "clock_seconds": 300}
    note = _across_period_jump_note(prev, row)
    assert ("la fin de Q1 ou le début de Q2 n'est pas filmé (si les périodes durent plus de 5:00 ; début de Q2 s'ils durent "
            "plus de 5:40)") in note, note
    row = {"second": 80, "period": 2, "clock_seconds": 90}
    note = _across_period_jump_note(prev, row, period_s=420)
    assert "fin de Q1 et début de Q2 absents de la vidéo (au moins 330 s de jeu, périodes de 7:00)" in note, note
    # fin de Q1 lue à 0:00 : inchangé (P2-1528)
    prev = {"second": 79.8, "period": 1, "clock_seconds": 0}
    note = _across_period_jump_note(prev, {"second": 80, "period": 2, "clock_seconds": 300}, period_s=420)
    assert "le début de Q2 n'est pas filmé (environ 120 s de jeu, périodes de 7:00)" in note, note
