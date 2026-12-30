"""P3-1991 : bandeau « Vidéo commencée à P1 1:30 (première lecture du tableau) : début de P1 non filmé » de la page
Statistiques sans la quantité, alors que la page résultat dit « début de Q1 non filmé, au moins 330 s de jeu » (sonde 639
`sonde_deux_fichiers.py --duree 7:00 --q2-start 420 --q2-fige 20`). Même borne basse (``missing_play_s``) désormais."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,1:00,A,4,tir,but,30\n")


def _html(start):
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video": start}, period_s=420)
    assert not errors
    return html


def test_banner_gives_lower_bound():
    html = _html({"period": 1, "clock": 90.0, "second": 0.0, "missing_play_s": 330.0, "period_length_s": 420})
    assert ("Vidéo commencée à P1 1:30 (première lecture du tableau) : début de P1 non filmé (au moins 5:30 de jeu) ;"
            in html)


def test_banner_without_quantity_unchanged():
    html = _html({"period": 1, "clock": 90.0, "second": 0.0, "period_length_s": 420})
    assert "début de P1 non filmé ; aucune action" in html and "au moins" not in html.split('id="debutVideo"')[1][:300]
