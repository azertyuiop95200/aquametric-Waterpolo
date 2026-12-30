"""P2-1536 : vidéo arrêtée PENDANT le temps codé (partie Q3 ajoutée, vidéo arrêtée à Q3 7:00) mais codage poursuivi
au-delà (but de Lille codé à Q3 6:30 ; sonde du passage 576). Avant : rien ne le disait sur la page Statistiques, le
déroulé comptait ce temps sans dire qu'il n'est pas filmé et la liste des buts montrait « – » sans explication."""
from analytics import events as ev
from analytics.cli import coded_after_video_end, filmed_end, generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:00,A,4,tir,but,60\n2,7:00,B,7,tir,but,200\n3,7:30,A,4,tir,but,300\n3,6:30,B,9,tir,but,\n")
END = {"period": 3, "clock": 420.0, "second": 330.0, "later_periods": [4]}


def test_codage_apres_l_arret_de_la_video():
    rows, _ = ev.load_events(CSV)
    assert filmed_end(END, rows, ev.PERIOD_S) is None              # ne borne rien : actions codées après
    goals = [{"t": e["t"]} for e in rows if e["issue"] == "but"]
    got = coded_after_video_end(END, rows, goals, ev.PERIOD_S)
    assert got == {"period": 3, "clock": 420.0, "fin": 1020.0, "actions": 1, "buts": 1, "non_filme": 420.0,
                   "last_period": 3}
    assert coded_after_video_end({**END, "clock": 380.0}, rows, goals, ev.PERIOD_S) is None  # 10 s de tolérance
    assert coded_after_video_end({**END, "period": 4}, rows, goals, ev.PERIOD_S) is None     # cas P2-1535
    assert coded_after_video_end({**END, "clock": 0}, rows, goals, ev.PERIOD_S) is None
    assert coded_after_video_end({"period": None}, rows, goals, ev.PERIOD_S) is None


def test_rapport_dit_le_codage_non_filme():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert not errors
    assert 'id="codageApresVideo"' in html and 'id="finVideo"' not in html and 'id="finVideoNonCodee"' not in html
    assert ("Vidéo arrêtée à P3 7:00 (dernière lecture du tableau), mais le codage continue après : 1 action codée plus "
            "tard (dont 1 but)") in html
    # P3-2061 : ce temps va jusqu'à la fin de P3 (dernière période codée), il n'est pas « codé » (1 action à P3 6:30)
    assert "vidéo arrêtée à P3 7:00 : 7:00 de jeu comptées ensuite jusqu'à la fin de P3, non filmées" in html
    assert ("(7:00 de jeu non filmé de l'arrêt de la vidéo à la fin de P3, dernière période codée)" in html), html
    assert "jeu filmé" not in html.split('id="derouleScore"')[1].split("</p>")[0]
    assert html.count("codé après la fin de la vidéo (P3 7:00) : but non filmé") == 1
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert 'id="codageApresVideo"' not in plain and "apresVideo" not in plain


def test_points_cles_disent_le_but_code_apres_la_video_p2_1540():
    """P2-1540 : les points clés comparaient les périodes avec le but de Lille codé après l'arrêt de la vidéo, sans réserve."""
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    kp = html.split("Générés automatiquement")[1].split("Couverture des 12 familles")[0]
    assert ("Vidéo arrêtée à P3 7:00 : 1 but codé ensuite, non filmé (non vérifiable par la vidéo ni par le tableau de "
            "score), compté dans la meilleure période et la régularité ci-dessus.") in kp
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert "codé ensuite, non filmé" not in plain
    no_goal = CSV.replace("3,6:30,B,9,tir,but,", "3,6:30,B,9,tir,arret,")
    other, _ = generate_report(no_goal, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert "codé ensuite, non filmé" not in other
