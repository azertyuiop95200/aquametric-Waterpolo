"""P2-2661 (sonde 706 `sonde_deux_fichiers.py --q1-sans-bandeau --bandeau-bas --feuilles mt-juste --tableaux mt-ecart
--xlsx fichiers --duree 8:00`) : fichier 1 sans aucune lecture du tableau, où P1 est codée (timeline Sportscode), puis
première lecture en P2 5:47. La page Statistiques taisait le début (l'avis P1-2312 n'était donné que si la première
période codée était celle de la première lecture) et écrivait « temps de jeu en tête … (sur 11:30 de jeu filmé : vidéo
arrêtée à P2 4:30 …) » alors que P1 n'est pas contrôlée par le tableau et que le début de P2 peut manquer."""
import re

from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,01:00,A,4,tir,but\n"
       "2,05:20,B,9,tir,but\n"
       "2,04:50,A,7,tir,but\n")
SUP = {"period": 2, "clock": 347, "second": 102.71, "missing_play_s": 30.3, "period_length_s": 480, "assumed": True,
       "defaut_non_confirme": True, "unread_files": {"files": [1], "q1": False, "missing_if_earlier_s": 120.3}}
END = {"period": 2, "clock": 270, "second": 179.75, "later_periods": [3, 4], "score": [2, 1]}


def _text(meta):
    html, _errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta, period_s=480)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_fichier_non_lu_avant_la_premiere_lecture_dit():
    txt = _text({"fin_video": END, "debut_video_suppose": SUP})
    assert "Tableau lu à partir de P2 5:47 (première lecture ; le fichier 1 de la vidéo, avant, n'a aucune lecture" in txt
    assert "les actions codées dans ce fichier ne sont pas contrôlées par le tableau" in txt
    assert "de jeu filmé" not in txt
    assert "début de P2 peut-être non filmé (première lecture du tableau à P2 5:47" in txt


def test_sans_fichier_non_lu_rien_de_plus():
    sup = {k: v for k, v in SUP.items() if k != "unread_files"}
    txt = _text({"fin_video": END, "debut_video_suppose": sup})
    assert "Tableau lu à partir de" not in txt and "peut-être non filmé" not in txt


def test_deroule_donne_l_alternative_du_fichier_non_lu_p3_2662():
    txt = _text({"fin_video": END, "debut_video_suppose": SUP})
    flow = txt.split("Déroulé du score", 1)[1].split("plus longue série", 1)[0]
    assert ("au moins 0:30 de jeu si les périodes durent 8:00, 2:00 si le fichier 1 montre une période d'avant)"
            in flow)
