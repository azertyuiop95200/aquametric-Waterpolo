"""P2-1523 : points clés « meilleure période / régularité » quand un morceau d'une période est absent de la vidéo et non
codé (début de Q2 non filmé entre deux fichiers, P2-1522 ; morceau sans but au milieu d'une période, P2-1501) : la période
était comparée comme entière, sans réserve."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,6:00,A,4,tir,but\n2,5:00,A,7,tir,but\n2,3:00,A,4,tir,but\n2,2:00,B,9,tir,but\n")
START_Q2 = {"kind": "period_start", "period": 1, "clock_after": 360, "score_before": [1, 0], "score_after": [1, 0]}
MIDDLE = {"period": 2, "clock_before": 280, "clock_after": 200, "score_before": [2, 0], "score_after": [2, 0]}


def test_debut_de_periode_non_filme_dit_dans_les_points_cles():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [START_Q2]})
    assert not errors
    # P3-2063 : la phrase commence par une majuscule
    assert ("Début de P2 → P2 6:00 non filmé (2:00 de jeu, non codé) : meilleure période et régularité ci-dessus "
            "comparent une période incomplète à des périodes entières.") in html


def test_morceau_au_milieu_d_une_periode():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [MIDDLE]})
    assert "P2 4:40 → 3:20 non filmé (1:20 de jeu, non codé) : meilleure période" in html
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert "non filmé (" not in plain and "comparent une période incomplète" not in plain
    coded = CSV + "2,4:00,B,5,tir,arret\n"  # action codée dans le morceau : codage d'une autre source, rien n'est dit
    html2, _ = generate_report(coded, team_names=("Granville", "Lille"), meta={"trous_video": [MIDDLE]})
    assert "non filmé (1:20 de jeu, non codé)" not in html2
