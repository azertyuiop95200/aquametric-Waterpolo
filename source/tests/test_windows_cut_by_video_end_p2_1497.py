"""P2-1497 : temps mort / exclusion codés juste avant la fin de la vidéo qui borne le codage (P2-1468).

Avant : « temps mort, suivi d'un tir dans les 35 s : 0 » et « exclusion … suivie d'un but : 0 », « non » dans le
tableau des fautes, alors que la suite n'était pas filmée (donc pas codée) : un échec affirmé sans mesure. Désormais
ces fenêtres coupées par la fin de la vidéo sont dites « suite non filmée, non mesurée ».
"""
from analytics import events as ev
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:21,A,4,tir,but\n1,7:00,B,7,tir,arret\n1,5:45,A,3,exclusion,\n1,5:41,A,1,temps_mort,\n")
END = {"period": 1, "clock": 330.0, "second": 149.8, "later_periods": [2, 3, 4]}


def test_fenetres_coupees_par_la_fin_de_la_video():
    rows, _ = ev.load_events(CSV)
    to = ev.after_timeouts(rows, filmed_end=150)
    assert to["A"]["temps_morts"] == 1 and to["A"]["sans_tir_fin_video"] == 1 and to["A"]["sans_tir_fin_periode"] == 0
    ex = ev.after_exclusions(rows, 20, filmed_end=150)
    assert ex["B"]["exclusions"] == 1 and ex["B"]["fenetre_fin_video"] == 1
    # sans borne vidéo : comportement inchangé
    assert "sans_tir_fin_video" not in ev.after_timeouts(rows)["A"]
    assert "fenetre_fin_video" not in ev.after_exclusions(rows, 20)["B"]
    # fenêtre entièrement filmée (vidéo arrêtée 1:00 plus tard) : rien n'est coupé
    assert ev.after_timeouts(rows, filmed_end=200)["A"]["sans_tir_fin_video"] == 0


def test_rapport_dit_la_suite_non_filmee():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert not errors
    assert "dont 1 sans tir à moins de 35 s de la fin de la vidéo : suite non filmée, non mesurée" in html
    assert "à moins de 20 s de la fin de la vidéo : suite non filmée, non mesurée" in html
    assert "non mesuré (fin de vidéo)" in html
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert "fin de la vidéo" not in plain and "non mesuré (fin de vidéo)" not in plain
