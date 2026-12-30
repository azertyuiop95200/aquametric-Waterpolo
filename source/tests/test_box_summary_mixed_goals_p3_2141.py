"""P3-2141 (sonde 654, `sonde_un_fichier_pause.py --reimport-after-parts --no-reimport --feuilles q3 --tableaux ecart`) : feuille par
joueuse et tableau d'équipes qui comptent chacun plus de buts pour une équipe (score pris dans les deux fichiers, P3-1822) : la ligne
« Feuille de totaux importée : 3 joueuses, buts 3 – 2 (tableau d’équipes importé, qui compte aussi des buts sans joueuse) » de la page
résultat et du rapport exporté attribuait au tableau d'équipes des buts qu'il ne compte pas (il dit 3 – 1). Elle nomme maintenant les
deux fichiers, comme l'en-tête."""
from tests.test_result_header_smaller_team_sheet_p3_1821 import MIXED, SHEET, _pages

WANT = ("Feuille de totaux importée : 2 joueuses, buts 2 – 2 (tableau d’équipes importé et feuille par joueuse : pour chaque équipe, "
        "le fichier qui compte le plus de buts ; feuille par joueuse : 1 – 2)")


def test_mixed_goals_summary_names_both_files():
    res, rep = _pages(MIXED)
    assert WANT in res, res[:4000]
    assert WANT in rep, rep[-4000:]
    assert "buts 2 – 2 (tableau d’équipes importé, qui compte aussi des buts sans joueuse)" not in res + rep


def test_team_sheet_above_both_unchanged():
    res, _ = _pages([SHEET, ("bilan.csv", "Statistique;{t};Sète\nButs;3;2\n")])
    assert "buts 3 – 2 (tableau d’équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 2 – 1)" in res, res[:4000]
