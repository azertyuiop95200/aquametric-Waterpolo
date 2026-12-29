"""P3-1932 (sonde du passage 633 : `sonde_un_fichier_pause.py --feuilles mt-juste --tableaux mt-ecart`) : codage partiel,
feuilles par joueuse 2 – 1, tableau d'équipes 3 – 1 : l'en-tête disait « score final 3 – 1 (tableau d'équipes importé ; à
vérifier : …) » sans rappeler que la feuille par joueuse en compte moins (dit seulement en fin de rapport), alors que la page
sans codage dit « compte aussi des buts sans joueuse ; feuille par joueuse : 2 – 1 ». Score pris dans les deux fichiers :
inchangé (P3-1822)."""
from tests.test_partial_coding_imported_final_score_p2_1217 import SHEET, _report


def test_tableau_plus_grand_que_la_feuille_rappelle_la_feuille():
    t = _report([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;4\n")])
    assert ("Score final 7 – 4 (tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : "
            "6 – 3)") in t, t


def test_score_pris_dans_les_deux_fichiers_inchange():
    t = _report([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;2\n")])
    assert "Score final 7 – 3 (tableau d'équipes importé et feuille par joueuse ; à vérifier" in t, t
    assert "qui compte aussi des buts sans joueuse ; feuille par joueuse" not in t.split("Score final", 1)[1][:200], t
