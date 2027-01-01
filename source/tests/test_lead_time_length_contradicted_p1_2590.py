"""P1-2590 (sonde 699 : vidéo assemblée Q1.mp4 + Q2.mp4, périodes réglées à 7:00, tableau lu « Q2 7:44 ») : le temps
passé en tête et la plus longue période sans marquer sont des temps écoulés calculés sur la durée réglée ; un chrono lu
au-dessus de cette durée donnait un temps négatif dans la période (« Granville 0:51 en tête … sur 1:21 de jeu filmé »).
Désormais : non mesurés, raison dite ; changements en tête, écarts et séries (ordre des buts) gardés."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,6:00,A,4,tir,but,60\n1,3:00,B,7,tir,but,240\n2,5:00,A,9,tir,but,500\n")
LONGER = {"period": 2, "clock": 464, "second": 93.1}


def _deroule(html):
    return html.split('id="derouleScore"')[1].split("</p>")[0]


def test_temps_en_tete_non_mesure_si_duree_contredite():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420,
                                   meta={"duree_contredite": LONGER})
    assert not errors
    d = _deroule(html)
    assert ("temps passé en tête et plus longue période sans marquer non mesurés (le tableau lu par la vidéo affiche "
            "P2 7:44, plus que les périodes de 7:00 réglées") in d, d
    assert "temps de jeu en tête :" not in d and "plus longue période sans marquer (temps de jeu)" not in d
    assert "1 changement d'équipe en tête" in d or "changement" in d
    assert "plus longue série de buts sans réponse" in d


def test_inchange_sans_contradiction_ou_duree_corrigee():
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420)
    assert "temps de jeu en tête :" in _deroule(plain)
    # durée corrigée à 8:00 ensuite : le diagnostic enregistré (7:44) ne contredit plus la durée en vigueur
    fixed, _ = generate_report(CSV, team_names=("Granville", "Lille"), period_s=480, meta={"duree_contredite": LONGER})
    assert "temps de jeu en tête :" in _deroule(fixed)
    assert "plus que les périodes" not in fixed


def test_bandeau_fin_de_video_ne_dit_plus_mesure():
    end = {"period": 2, "clock": 240.0, "second": 600.0, "later_periods": [3, 4]}
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420,
                              meta={"duree_contredite": LONGER, "fin_video": end})
    fin = html.split('id="finVideo"')[1].split("</p>")[0]
    assert "score et statistiques des seuls moments filmés." in fin
    assert "temps en tête et périodes sans marquer mesurés" not in fin
    ok, _ = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420, meta={"fin_video": end})
    assert "temps en tête et périodes sans marquer mesurés jusqu'à la fin de la vidéo" in ok


def test_equipe_sans_action_dont_le_but_est_rejete_p2_2591():
    """P2-2591 : la seule action de Lille (un but) rejetée à l'import : « extrait d'une seule équipe ? » était faux."""
    one = "periode,chrono,equipe,joueur,type,issue,video_s\n1,6:00,A,4,tir,but,60\n"
    html, _ = generate_report(one, team_names=("Granville", "Lille"), meta={"buts_rejetes": {"B": 1}})
    p = html.split('id="equipeSansAction"')[1].split("</p>")[0]
    assert "Lille : aucune action comptée dans ce codage (1 but rejeté de Lille à l'import, non compté — à recoder)" in p, p
    assert "extrait" not in p
    plain, _ = generate_report(one, team_names=("Granville", "Lille"))
    assert "extrait d'une seule équipe ?" in plain.split('id="equipeSansAction"')[1].split("</p>")[0]
