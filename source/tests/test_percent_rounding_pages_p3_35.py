"""P3-35 : pages secondaires (profil joueuse, scouting, analyse publique) — pourcentages arrondis moitié vers le haut,
comme le rapport statistique (P2-192) : 1/8 = 12,5 % s'écrit 13 %, pas 12 % (arrondi au pair de Python)."""
from types import SimpleNamespace

from analytics.rounding import half_up
from services.advanced_metrics import _side_preference, _target_preference
from services.scouting_player_resources import _shot_summary


def test_half_up():
    assert [half_up(v) for v in (12.5, 37.5, 62.5, 87.5, 0.5, 2.5)] == [13, 38, 63, 88, 1, 3]
    assert half_up(None) is None and half_up(12.49) == 12 and half_up(0) == 0


def test_profile_shot_preferences_half_up():
    # 5 tirs à gauche sur 8 côtés connus = 62,5 % -> 63 % (avant : 62 %).
    assert _side_preference({"left": 5, "right": 3})["share"] == 63
    # 1 tir dans la zone dominante sur 8 localisés : 12,5 % -> 13 %.
    bins = [[1, 1, 1], [1, 1, 1], [1, 1, 0]]
    assert _target_preference(bins)["share"] == 13


def test_scouting_shot_summary_half_up():
    def shot(side, outcome):
        return SimpleNamespace(pool_x=None, pool_y=None, goal_x=None, goal_y=None, shooter_side=side,
                               outcome=outcome, shot_context="unknown")
    shots = [shot("left", "goal")] + [shot("left", "saved") for _ in range(4)] + [shot("right", "saved") for _ in range(3)]
    s = _shot_summary(shots)
    # 1 but sur 8 issues connues = 12,5 % -> 13 % ; 5/8 à gauche = 62,5 % -> 63 %.
    assert s["efficiency"] == 13 and s["side_share"] == 63
