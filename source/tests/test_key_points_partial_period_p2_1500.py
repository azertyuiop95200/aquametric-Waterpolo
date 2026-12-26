"""P2-1500 : vidéo arrêtée à P2 6:00 (codage borné, P2-1468) : « GRANVILLE marque autant dans chaque période (1 but) »
comparait une P2 codée sur 2:00 à une P1 entière, sans réserve (sonde du passage 562)."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:20,A,5,tir,but\n1,6:30,B,7,tir,but\n2,7:10,A,9,tir,but\n2,6:10,A,3,exclusion,\n")
END = {"period": 2, "clock": 360.0, "second": 239.8, "later_periods": [3, 4]}


def test_points_cles_disent_la_periode_incomplete():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert not errors
    assert "marque autant dans chaque période" in html
    assert ("P2 codée seulement jusqu'à 6:00 (vidéo arrêtée, suite non filmée) : meilleure période et régularité "
            "ci-dessus comparent une période incomplète à des périodes entières.") in html
    assert "Lille 0/1 (dont 1 en fin de vidéo, suite non filmée)" in html
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert "codée seulement" not in plain and "en fin de vidéo" not in plain
