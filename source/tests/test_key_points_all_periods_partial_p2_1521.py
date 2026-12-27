"""P2-1521 : deux fichiers vidéo (Q1 commencée à 1:30, Q2 arrêtée à 6:30 ; sonde du passage 567) : les points clés disaient
« … comparent une période incomplète à des périodes entières » alors qu'AUCUNE période codée n'était entière."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,1:00,A,4,tir,but\n2,7:20,B,7,tir,but\n2,6:50,A,4,tir,but\n")
START = {"period": 1, "clock": 90, "second": 0.0, "missing_play_s": 383.0, "period_length_s": 473}
END = {"period": 2, "clock": 390.0, "second": 179.8, "later_periods": [3, 4]}


def test_toutes_les_periodes_codees_incompletes():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video": START, "fin_video": END})
    assert not errors
    assert ("P1 codée seulement à partir de 1:30 (début de période non filmé) ; P2 codée seulement jusqu'à 6:30 (vidéo "
            "arrêtée, suite non filmée) : meilleure période et régularité ci-dessus comparent des périodes toutes "
            "incomplètes (aucune période codée n'est entière).") in html
    assert "une période incomplète à des périodes entières" not in html


def test_deux_periodes_coupees_et_une_entiere():
    csv = CSV + "3,5:00,A,9,tir,but\n"
    end = dict(END, period=3, clock=200.0, later_periods=[4])
    html, _ = generate_report(csv, team_names=("Granville", "Lille"), meta={"debut_video": START, "fin_video": end})
    assert "comparent des périodes incomplètes à une période entière." in html
