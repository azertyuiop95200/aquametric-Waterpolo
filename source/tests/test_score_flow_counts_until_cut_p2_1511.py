"""P2-1511 : déroulé du score avec un but absent du codage (lu au tableau, P2-1509, ou non filmé, P2-1474) :
changements en tête, égalisations, plus grand écart et séries étaient comptés sur tout le codage (« 0 égalisation »,
« +2 pour Granville », « série 2 » alors que le tableau montrait l'égalisation oubliée entre les deux buts codés)."""
from analytics import events as ev
from analytics.cli import filmed_gaps, generate_report
from tests.test_board_goal_cut_score_flow_p2_1509 import HEAD, _obs
from tests.test_unfilmed_goal_score_flow_p2_1474 import CSV_MISSING, GAP


def test_comptes_jusqu_a_la_coupure_du_tableau():
    csv = HEAD + "1,1:30,A,4,tir,but\n1,0:10,A,5,tir,but\n"
    html, _ = generate_report(csv, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert ("Déroulé du score (buts codés) jusqu'à P1 0:44 (score codé faux ensuite) : 0 changement d'équipe en tête · "
            "0 égalisation · plus grand écart : +1 pour Granville, Lille jamais en tête") in html
    assert "plus longue série de buts sans réponse : Granville 1, Lille 0" in html
    plain, _ = generate_report(csv, team_names=("Granville", "Lille"))
    assert "+2 pour Granville" in plain and "Granville 2, Lille 0" in plain and "score codé faux" not in plain


def test_comptes_jusqu_au_morceau_non_filme():
    rows, _ = ev.load_events(CSV_MISSING)
    S = ev.compute(rows)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([GAP], rows, ev.PERIOD_S))
    assert d["serie_max"] == {"A": 1, "B": 0} and d["ecart_max"] == {"A": 1, "B": 0}   # sans le but de P3 (après)
    full = ev.score_flow(S["timeline"], S["bornes_periodes"])
    assert full["serie_max"] == {"A": 2, "B": 0} and full["ecart_max"] == {"A": 2, "B": 0}
