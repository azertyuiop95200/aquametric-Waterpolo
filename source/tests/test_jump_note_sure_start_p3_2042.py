"""P3-2042 (sonde 644) : au saut entre deux captures (Q1 lue jusqu'à 0:00, Q2 dès 1:30), le contrôle des buts lus au
tableau disait « début de P2 non filmé si les périodes durent plus de 1:30 » alors que les autres messages du même rapport
disent « une période dure au moins 3:00 » (P3-2031) : le début de P2 manque forcément, c'est maintenant affirmé. Chrono
au-dessus (P2 5:56) : « si les périodes durent plus de … » inchangé."""
from analytics.scoreboard_clock import video_jump_between


def _obs(second, period, clock):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": 1, "away_score": 0,
            "ocr_confidence": .9}


def _readings(q2_clock, q1_last=0):
    return ([_obs(s, 1, 90 - s) for s in range(0, 88, 4)] + [_obs(89.8, 1, q1_last)]
            + [_obs(90 + k * 4, 2, q2_clock - k * 4) for k in range(10)])


def test_start_sure_below_shortest_period():
    txt = video_jump_between(_readings(90), 89.8, 90.0)
    assert txt == "P1 0:00 puis P2 1:30 en 0,2 s de vidéo : début de P2 non filmé (une période dure au moins 3:00)"


def test_start_maybe_above_shortest_period():
    txt = video_jump_between(_readings(356), 89.8, 90.0)
    assert txt.endswith("début de P2 non filmé si les périodes durent plus de 5:56")


def test_end_missing_and_start_sure():
    txt = video_jump_between(_readings(90, q1_last=60), 89.8, 90.0)
    assert txt.endswith("fin de P1 non filmée (et début de P2 : une période dure au moins 3:00)")
