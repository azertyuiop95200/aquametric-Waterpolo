"""P0-887 : bonnets rouges des gardiennes et ballon tricolore (choix automatique de la couleur du ballon)."""
from tracking3d.autocolors import choose

CAPS = {"blanc": 700, "bleu": 400, "jaune": 0, "vert": 0, "noir": 0, "bleu_fonce": 0}


def test_red_goalkeeper_caps_do_not_hide_a_yellow_ball():
    r = choose(CAPS, {"jaune": 22, "rose": 0, "tricolore": 53, "autre": 0}, 24)
    assert r["ball_color"] == "jaune" and any("tricolore" in w for w in r["warnings"])


def test_tricolour_ball_kept_when_no_other_ball_is_seen_often_enough():
    assert choose(CAPS, {"jaune": 3, "tricolore": 40, "autre": 0}, 24)["ball_color"] == "tricolore"
    assert choose(CAPS, {"jaune": 0, "rose": 2, "tricolore": 90, "autre": 0}, 24)["ball_color"] == "tricolore"
