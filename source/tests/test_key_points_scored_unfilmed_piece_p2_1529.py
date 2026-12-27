"""P2-1529 : points clés « meilleure période / régularité » quand un morceau d'une période est absent de la vidéo et que le
score lu au tableau a changé pendant ce morceau (but marqué hors de la vidéo, 2ᵉ fichier commencé en cours de Q2 ; sonde du
passage 571). Seuls les morceaux sans but étaient dits (P2-1523) : la période était comparée comme entière."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,6:00,A,4,tir,but\n2,5:00,A,7,tir,but\n2,3:00,A,4,tir,but\n2,2:00,B,9,tir,but\n")
MIDDLE = {"period": 2, "clock_before": 280, "clock_after": 200, "score_before": [2, 0], "score_after": [2, 1]}


def test_morceau_avec_but_dit_dans_les_points_cles():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [MIDDLE]})
    assert not errors
    assert ("P2 4:40 → 3:20 non filmé (1:20 de jeu, 1 but marqué pendant ce morceau, selon le tableau) : meilleure "
            "période et régularité ci-dessus comparent une période incomplète à des périodes entières.") in html
    quiet = dict(MIDDLE, score_after=[2, 0])  # sans but : texte P2-1523 inchangé
    html2, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [quiet]})
    assert "P2 4:40 → 3:20 non filmé (1:20 de jeu, non codé)" in html2 and "selon le tableau)" not in html2
