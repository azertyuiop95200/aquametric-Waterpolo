"""P1-92 : bloc d'équipe mesuré sur les seules images où au moins 3 joueuses de champ sont suivies."""
import pytest

from analytics import spatial
from analytics.pool import Pool

ATTACK = {"A": "gauche", "B": "droite"}
FULL = dict(t=0, players=[dict(team="A", x=2, y=8), dict(team="A", x=4, y=12), dict(team="A", x=10, y=10),
                          dict(team="B", x=3, y=10)])
SPARSE = dict(t=1, players=[dict(team="A", x=5, y=10), dict(team="B", x=6, y=10)])


def test_frames_with_one_or_two_players_do_not_lower_the_block():
    s = spatial.summarize_frames([FULL, SPARSE, dict(SPARSE, t=2)], Pool(), ATTACK)
    assert s["A"]["images"] == 1
    assert s["A"]["largeur"]["moy"] == pytest.approx(4) and s["A"]["profondeur"]["moy"] == pytest.approx(8)
    assert len(s["A"]["timeline"]) == 1


def test_team_never_tracked_with_three_players_has_no_block():
    s = spatial.summarize_frames([FULL, SPARSE], Pool(), ATTACK)
    assert s["B"] is None


def test_key_points_do_not_invent_zero_free_players_without_tracked_opponents():
    from analytics import events as ev
    from analytics.report import insights
    rows, _ = ev.load_events("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n")
    S = ev.compute(rows, Pool(), {"A": "Nice", "B": "Lille"})
    only_a = dict(t=0, players=[dict(team="A", x=2, y=8), dict(team="A", x=4, y=12), dict(team="A", x=10, y=10)])
    sp = spatial.summarize_frames([only_a], Pool(), ATTACK)
    assert sp["A"]["libres_2m"] is None
    text = " ".join(insights(S, sp))
    assert "surnombre dans la zone des 6 m" in text and "plus de 2 m d'une adversaire" not in text
