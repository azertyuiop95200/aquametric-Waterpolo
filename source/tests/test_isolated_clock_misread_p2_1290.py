"""P2-1290 : chrono lu faux de quelques secondes sous forte compression (« 5:05 » pour 5:09) entre deux lectures justes."""
from analytics.scoreboard_clock import clock_at, usable_readings


def _obs(second, clock, period=2, conf=0.88):
    return {'second': second, 'period': period, 'clock_seconds': clock, 'ocr_confidence': conf}


def test_isolated_misread_is_not_used_to_date_an_event():
    # Chrono qui tourne : 5:17 à 0 s … ; à 8 s le vrai chrono est 5:09 (309 s) mais la lecture donne 5:05 (305 s).
    obs = [_obs(0, 317), _obs(4, 313), _obs(8, 305), _obs(12, 305), _obs(16, 301)]
    readings = usable_readings(obs)
    assert (8.0, 2, 305) not in readings
    period, clock, reason = clock_at(8.0, readings)
    assert reason is None and period == 2
    assert abs(clock - 309) <= 1.5  # daté par les voisines cohérentes, jamais par la lecture fausse (305)


def test_legitimate_stops_and_restarts_are_kept():
    # Chrono arrêté (sifflet) puis relancé : toutes les lectures sont possibles, aucune n'est écartée.
    obs = [_obs(0, 317), _obs(4, 313), _obs(8, 313), _obs(12, 313), _obs(16, 309), _obs(20, 305)]
    assert len(usable_readings(obs)) == 6


def test_period_change_and_far_neighbours_are_not_judged():
    # Fin de Q1 (0:00) puis Q2 à 8:00 : périodes différentes, rien n'est écarté.
    obs = [_obs(0, 4, period=1), _obs(4, 0, period=1), _obs(8, 480, period=2), _obs(12, 476, period=2)]
    assert len(usable_readings(obs)) == 4
    # Voisines trop éloignées (30 s) : impossible de juger, lecture gardée.
    far = [_obs(0, 317), _obs(15, 290), _obs(30, 287)]
    assert len(usable_readings(far)) == 3


def test_two_inconsistent_neighbours_keep_everything_and_stay_to_check():
    # Deux lectures fausses de suite : la paire voisine n'est pas cohérente, rien n'est écarté ; clock_at refuse
    # toujours de dater entre des lectures incohérentes (« à vérifier »), il ne choisit pas.
    obs = [_obs(0, 317), _obs(4, 300), _obs(8, 320), _obs(12, 305)]
    readings = usable_readings(obs)
    assert len(readings) == 4
    _p, _c, reason = clock_at(6.0, readings)
    assert reason and 'incohérentes' in reason
