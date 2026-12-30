"""P3-2072 (sonde 647 `sonde_un_fichier_pause.py --pause 30 --pause-board blank --tableaux ecart --feuilles q3 --q3-codage
--reimport-after-parts`) : P1 commencée à 1:30, morceau non filmé en P2, vidéo arrêtée à P3 7:00 mais codage poursuivi jusqu'à
P3 6:30 : les points clés disaient « … comparent des périodes incomplètes à une période entière » — la seule période dite
entière (P3) n'est filmée que jusqu'à 7:00."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,1:00,A,4,tir,but\n2,7:30,B,9,tir,but\n2,7:10,A,7,tir,but\n3,7:30,A,4,tir,but\n3,6:30,B,9,tir,but\n")
START = {"period": 1, "clock": 90, "second": 0.0, "missing_play_s": 381.0, "period_length_s": 480}
END = {"period": 3, "clock": 420.0, "second": 269.8, "later_periods": [4]}
MIDDLE = {"kind": "period_end", "period": 2, "clock_before": 391, "clock_after": None, "score_before": [2, 1], "score_after": [2, 1]}


def test_periode_codee_apres_l_arret_de_la_video_pas_entiere():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"),
                                   meta={"debut_video": START, "fin_video": END, "trous_video": [MIDDLE]})
    assert not errors
    assert ("meilleure période et régularité ci-dessus comparent des périodes incomplètes à P3, codée jusqu'au bout mais "
            "filmée seulement jusqu'à P3 7:00.") in html, html[html.find("meilleure période et r"):][:300]
    assert "à une période entière" not in html


def test_periode_vraiment_entiere_inchangee():
    csv = CSV.replace("3,6:30,B,9,tir,but\n", "") + "4,5:00,B,9,tir,but\n"
    end = dict(END, period=4, clock=480.0, later_periods=[])
    html, _ = generate_report(csv, team_names=("Granville", "Lille"),
                              meta={"debut_video": START, "fin_video": end, "trous_video": [MIDDLE]})
    assert "filmée seulement jusqu'à" not in html
