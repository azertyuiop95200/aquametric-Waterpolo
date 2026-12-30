"""P3-2111 (sonde 651 `sonde_un_fichier_pause.py --pause 30 --pause-board blank --q1-coupe 30 --tm-vide 10 --tableaux ecart`) :
en-tête « Score final 3 – 1 (… écart avec le score codé (2 – 1) … ; morceau absent de la vidéo (P1 1:03 → fin de P1) où le
tableau de score lu passe de 0–0 à 1–0 : un but a pu y être marqué, sans pouvoir être codé) » alors que ce but de Granville
est codé P1 1:00, DANS le morceau : il n'explique pas le but de Granville qui manque. Non cité quand chaque but du morceau
est déjà codé dedans (côtés du bandeau prouvés) ; sinon inchangé."""
from analytics.app_bridge import unfilmed_goal_pieces
from analytics.box_score import _coded_period_unfilmed_pieces

DIAG = {"unfilmed_gaps": [{"kind": "period_end", "period": 1, "clock_before": 63, "clock_after": None,
                           "score_before": [0, 0], "score_after": [1, 0]}]}


def _goal(team, period, chrono):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono}


def test_goal_coded_inside_piece_not_cited():
    pieces = unfilmed_goal_pieces(DIAG)
    assert pieces[0]["label"] == "Q1 1:03 → fin de Q1"
    events = [_goal("A", 1, 60), _goal("B", 2, 440), _goal("A", 2, 410)]
    assert _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, "left", events) == ""


def test_goal_coded_outside_piece_or_sides_unknown_unchanged():
    pieces = unfilmed_goal_pieces(DIAG)
    events = [_goal("A", 1, 80), _goal("B", 2, 440)]  # but codé avant le morceau (P1 1:20)
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, "left", events)
    events = [_goal("B", 1, 60)]  # but de l'autre équipe dans le morceau
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, "left", events)
    events = [_goal("A", 1, 60)]
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, None, events)
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, "left")
