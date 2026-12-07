"""P1-197 : classification des tirs après la mi-temps (le but attaqué change)."""
import numpy as np

from tracking3d.ball3d import Flight, classify_flights
from tracking3d.config import Config

FPS = 25.0


def _shot_flight(cfg, f_start, towards_left):
    """Vol de 6 m droit vers le but (dans l'axe), à 18 m/s, relâché à 1 m de haut."""
    L, W = cfg.pool.length, cfg.pool.width
    x0 = 7.0 if towards_left else L - 7.0
    vx = -18.0 if towards_left else 18.0
    n = int(round(6.0 / 18.0 * FPS))
    return Flight(f_start, f_start + n, np.array([x0, W / 2, 1.0]), np.array([vx, 0.0, 1.5]), 0.5,
                  from_player=1, to_player=None)


def _players():
    return {1: {"team": "A", "cls": "A", "label": "C5"}}


def _kinds(cfg, flights, swapped):
    return [e["type"] for e in classify_flights(flights, _players(), cfg, FPS, swapped)]


def test_second_half_shot_towards_the_new_goal_is_a_shot():
    cfg = Config()
    left_def = cfg.team_a.defends_left_goal
    first = _shot_flight(cfg, 10, towards_left=not left_def)       # 1re mi-temps : vers le but adverse
    second = _shot_flight(cfg, 300, towards_left=left_def)         # 2e mi-temps : les buts ont été échangés
    swapped = np.arange(400) >= 200
    assert _kinds(cfg, [first, second], swapped) == ["tir", "tir"]
    # sans l'instant de mi-temps (comportement d'avant) le tir de 2e mi-temps n'est pas reconnu
    assert _kinds(cfg, [first, second], None) == ["tir", "vol"]


def test_own_goal_direction_not_a_shot_after_halftime():
    cfg = Config()
    left_def = cfg.team_a.defends_left_goal
    back = _shot_flight(cfg, 300, towards_left=not left_def)        # 2e mi-temps : vers son propre but
    assert _kinds(cfg, [back], np.arange(400) >= 200) == ["vol"]
