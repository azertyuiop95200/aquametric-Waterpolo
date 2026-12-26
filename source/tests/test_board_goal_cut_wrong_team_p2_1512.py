"""P2-1512 : but de Lille lu au tableau, codé pour Granville (même nombre de buts) : déroulé du score codé faux ensuite,
mais P2-1509 (compte total) ne coupait pas. Seulement quand le côté du bandeau de l'équipe A est prouvé (noms lus)."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_cut
from tests.test_board_goal_cut_score_flow_p2_1509 import HEAD, _obs

WRONG = HEAD + "1,1:30,A,4,tir,but\n1,0:40,A,5,tir,but\n"


def test_but_code_pour_l_autre_equipe():
    rows, _ = ev.load_events(WRONG)
    assert board_goal_cut(rows, _obs()) is None                       # côté inconnu : total seul, 2 = 2
    assert board_goal_cut(rows, _obs(), a_side="right") is not None   # A à droite : les deux buts lus sont à B
    cut = board_goal_cut(rows, _obs(), a_side="left")
    assert cut["tableau"]["equipe"] == "B" and cut["tableau"]["autre_equipe"] is True
    html, _ = generate_report(WRONG, team_names=("Granville", "Lille"),
                              meta={"observations_tableau": _obs(), "cote_equipe_a": "left"})
    assert ("mesuré jusqu'à P1 0:44 : but de Lille lu au tableau (1–0 → 1–1, entre 76 s et 80 s de vidéo) codé pour "
            "l'autre équipe (ou absent du codage), score codé faux ensuite") in html
    assert ("Score codé faux à partir de P1 0:44 (but de Lille 1–0 → 1–1 lu au tableau, codé pour l'autre équipe) : "
            "colonne « Score » du but suivant à vérifier.") in html
    assert "plus grand écart : +1 pour Granville" in html
    assert "non mesurés (but lu au tableau codé pour l'autre équipe)" in html


def test_codage_juste_par_equipe_sans_coupure():
    ok = HEAD + "1,1:30,A,4,tir,but\n1,0:40,B,5,tir,but\n"
    rows, _ = ev.load_events(ok)
    assert board_goal_cut(rows, _obs(), a_side="left") is None
    missing = HEAD + "1,1:30,A,4,tir,but\n1,1:00,B,7,tir,arret\n1,0:20,A,5,tir,arret\n"
    rows, _ = ev.load_events(missing)
    cut = board_goal_cut(rows, _obs(), a_side="left")
    assert cut["tableau"]["equipe"] == "B" and cut["tableau"]["autre_equipe"] is False


def test_but_de_l_autre_equipe_dans_la_fenetre_n_est_pas_un_trou():
    # sonde : but de Granville codé à 0:40, à l'intérieur de la fenêtre du but de Lille lu au tableau (P1 0:44 → 0:40)
    rows, _ = ev.load_events(WRONG)
    S = ev.compute(rows)
    cut = board_goal_cut(rows, _obs(), a_side="left")
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=[cut])
    assert d["coupure_non_filmee"] is not None and d["trous_non_filmes"] == []
    assert d["temps"]["total"] == cut["debut"]
