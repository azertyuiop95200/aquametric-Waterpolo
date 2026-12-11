"""P2-313 : passe à la pointe (attaquante postée à ~2 m devant le but adverse).

``classify_flights`` comptait comme « tir » tout vol qui se termine à moins de 2,5 m du but attaqué, dans l'axe —
y compris la passe la plus courante du water-polo, de l'extérieur vers la pointe à 2 m, rattrapée par une
coéquipière. Un ballon rattrapé par une joueuse de la même équipe est une passe, pas un tir."""
import numpy as np

from tracking3d.ball3d import Flight, classify_flights
from tracking3d.config import Config

FPS = 25.0


def _flight(cfg, start_xy, end_xy, from_player, to_player, T=0.8):
    a = np.array([*start_xy, 1.0])
    b = np.array([*end_xy, 0.6])
    v0 = (b - a) / T
    v0[2] += 0.5 * 9.81 * T
    n = int(round(T * FPS))
    return Flight(10, 10 + n, a, v0, 0.5, from_player=from_player, to_player=to_player)


def _setup():
    cfg = Config()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0        # but attaqué par l'équipe A
    sgn = -1.0 if gx == L else 1.0                           # vers l'intérieur du bassin
    players = {
        1: {"team": "A", "cls": "A", "label": "A5"},        # extérieur
        2: {"team": "A", "cls": "A", "label": "A1"},        # pointe
        3: {"team": "B", "cls": "GK", "label": "GB"},       # gardienne adverse
    }
    return cfg, L, W, gx, sgn, players


def _kinds(cfg, flights, players):
    return [e["type"] for e in classify_flights(flights, players, cfg, FPS)]


def test_pass_to_centre_forward_at_two_metres_is_a_pass_not_a_shot():
    cfg, L, W, gx, sgn, players = _setup()
    fl = _flight(cfg, (gx + sgn * 7.0, W / 2 + 3.0), (gx + sgn * 2.0, W / 2 + 0.3), 1, 2)
    assert _kinds(cfg, [fl], players) == ["passe"]


def test_shot_caught_by_opposing_goalkeeper_and_shot_into_goal_stay_shots():
    cfg, L, W, gx, sgn, players = _setup()
    caught = _flight(cfg, (gx + sgn * 6.0, W / 2 + 1.0), (gx + sgn * 0.5, W / 2), 1, 3, T=0.4)
    scored = _flight(cfg, (gx + sgn * 6.0, W / 2 - 1.0), (gx - sgn * 0.3, W / 2 + 0.5), 1, None, T=0.4)
    assert _kinds(cfg, [caught, scored], players) == ["tir", "tir"]
