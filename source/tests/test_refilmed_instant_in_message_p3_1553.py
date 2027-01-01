"""P3-1553 (lacune du passage 582) : but codé pendant la 2ᵉ fois filmée d'un passage revu, signalé pour une autre raison
(« le tableau lu affiche … sans changement ») : le message donnait l'instant ramené à la 1re fois filmée (P1-1546), que le
codeur ne retrouve pas dans son codage. Désormais l'instant codé est dit, avec le moment de la 1re fois filmée."""
from analytics.scoreboard_clock import coded_goals_vs_board
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture
from tests.test_refilmed_goal_coded_in_replay_p1_1546 import NAMES, _row


def test_message_dit_l_instant_code_et_celui_de_la_1re_fois():
    v1 = [_row(g + .4, 400 - g, 0, 0) for g in range(0, 200, 4)]   # vidéo 1 : jeu 0–200 s, 0–0
    v2 = [_row(g - 160 + .4, 400 - g, 0, 0) for g in range(160, 400, 4)]  # vidéo 2 : reprend à 160 s de jeu
    auto = aggregate_captures([_capture(1, 0.0, v1), _capture(2, 200.0, v2)], 2)["automatic"]
    assert [w["parts"] for w in auto["overlap_windows"]] == [[1, 2]]
    goal = {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "A", "periode": 1, "chrono": 220,
            "video_s": 220.0}  # pendant la 2ᵉ fois filmée (jeu 180 s), but inexistant : tableau sans changement
    msgs = coded_goals_vs_board([goal], auto["observations"], NAMES)
    assert len(msgs) == 1, msgs
    assert "à 220 s de la chronologie du match (passage filmé deux fois : même moment que " in msgs[0]  # P2-2541 : 2 liens
    assert "1re fois filmée)" in msgs[0]
    plain = dict(goal, video_s=100.0, chrono=300)  # hors passage revu : message inchangé
    assert "à 100 s de la chronologie du match ; le tableau lu" in coded_goals_vs_board([plain], auto["observations"], NAMES)[0]
