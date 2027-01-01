"""P2-2671 (sonde 707 `sonde_youtube_capture.py --debut 30 --lille-saut --xml --xml-decalage 2 --feuilles mt-ecart
--tableaux mt-ecart --sans-colonne-equipe --duree 7`) : vidéo arrêtée à la fin de P1 (dernier chrono lu « Q1 0:00 »), seule P1
codée. La page résultat dit « Q2, Q3, Q4 non filmées » ; la page Statistiques ne disait rien dans son en-tête, et le contrôle
du tableau d'équipes / de la feuille de MT1 (P1–P2) taisait que P2 n'était pas filmée. Rien n'est compté."""
from analytics.box_score import period_goal_checks
from analytics.cli import filmed_end_at_period_end

ROWS = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"},
        {"periode": 1, "type": "tir", "issue": "but", "equipe": "B"}]
END = {"period": 1, "clock": 0, "later_periods": [2, 3, 4], "score": [1, 1]}


def test_period_end_detected_only_at_zero_on_last_coded_period():
    assert filmed_end_at_period_end(END, ROWS) == {"period": 1, "later_periods": [2, 3, 4]}
    assert filmed_end_at_period_end(dict(END, clock=30), ROWS) is None  # arrêt en cours de période : P2-1468
    assert filmed_end_at_period_end(END, ROWS + [{"periode": 2}]) is None  # codage au-delà
    assert filmed_end_at_period_end(dict(END, period=4, later_periods=[]), [{"periode": 4}]) is None  # fin du match


def test_banner_on_stats_report():
    from analytics.cli import generate_report
    csv_text = ("periode,chrono,equipe,type,issue,joueur\n1,1:00,A,tir,but,4\n1,0:30,B,tir,but,9\n")
    html, _ = generate_report(csv_text, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert ('Vidéo arrêtée à la fin de P1 (dernière lecture du tableau : P1 0:00) : P2, P3, P4 non filmées ; score et '
            'statistiques des seuls moments filmés') in html
    assert 'finVideoFinPeriode' not in generate_report(csv_text, team_names=("Granville", "Lille"), meta={})[0]


def test_half_sheet_check_names_unfilmed_p2():
    halves = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
    names = {"A": "Granville", "B": "Lille"}
    msg = next(m for m in period_goal_checks(halves, ROWS, names, halves=True, video_end=END) if m.startswith("MT1"))
    assert msg.endswith("; P2 non filmée (vidéo arrêtée à la fin de P1) : des buts de P2 peuvent manquer au codage).")
    # quarts : inchangé (P1 entière filmée)
    quarters = {1: {"A": 2, "B": 1}}
    msg = next(m for m in period_goal_checks(quarters, ROWS, names, video_end=END) if m.startswith("P1"))
    assert "non filmée" not in msg
    # Granville déjà lue à 2 avant l'arrêt (côtés prouvés) : la fin non filmée n'explique rien
    msg = next(m for m in period_goal_checks(halves, ROWS, names, halves=True,
                                             video_end=dict(END, score=[2, 1], a_side="left")) if m.startswith("MT1"))
    assert "non filmée" not in msg


def test_pending_captures_not_called_unfilmed():
    from analytics.cli import generate_report
    csv_text = ("periode,chrono,equipe,type,issue,joueur\n1,1:00,A,tir,but,4\n1,0:30,B,tir,but,9\n")
    end = dict(END, uncaptured_parts=[2])
    assert filmed_end_at_period_end(end, ROWS)["waiting"] == "partie 2 du lien pas encore capturée"
    html, _ = generate_report(csv_text, team_names=("Granville", "Lille"), meta={"fin_video": end})
    assert ("Captures arrêtées à la fin de P1 (dernière lecture du tableau : P1 0:00) : P2, P3, P4 pas encore mesurées "
            "(partie 2 du lien pas encore capturée)") in html
    assert "non filmées ; score" not in html.split('id="finVideoFinPeriode"')[1][:400]
