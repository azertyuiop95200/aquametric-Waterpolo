"""P2-1510 : « Liste des buts » : score codé des buts qui suivent un but absent du codage (lu au tableau, P2-1509, ou
marqué pendant un morceau non filmé, P2-1474) affiché sans réserve (« 2–0 » alors que le tableau montrait 2–1)."""
from analytics.cli import generate_report
from tests.test_board_goal_cut_score_flow_p2_1509 import HEAD, _obs
from tests.test_unfilmed_goal_score_flow_p2_1474 import CSV, CSV_MISSING, GAP


def test_but_lu_au_tableau_absent_du_codage():
    csv = HEAD + "1,1:30,A,4,tir,but\n1,0:10,A,5,tir,but\n"
    html, _ = generate_report(csv, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert "<b>1–0</b></td>" in html                                   # avant la coupure : sans réserve
    assert '<b>2–0</b> <span class="sub">score codé, à vérifier</span>' in html
    assert ("Score codé faux à partir de P1 0:44 (but 1–0 → 1–1 lu au tableau, absent du codage) : colonne « Score » du "
            "but suivant à vérifier.") in html
    plain, _ = generate_report(csv, team_names=("Granville", "Lille"))
    assert "scoreCodeFauxApres" not in plain and "à vérifier</span>" not in plain.split('id="listeButs"')[1].split("</table>")[0]


def test_but_non_filme_absent_du_codage():
    html, _ = generate_report(CSV_MISSING, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert ("Score codé faux à partir de P2 5:00 (1 but marqué pendant un morceau absent de la vidéo (P2 5:00 → 3:20) et "
            "absent du codage) : colonne « Score » du but suivant à vérifier.") in html
    # but non filmé CODÉ (dans le morceau) : score juste, aucune réserve
    ok, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert "scoreCodeFauxApres" not in ok
