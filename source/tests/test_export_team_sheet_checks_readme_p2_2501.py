"""P2-2501 (sonde 690) : codage + tableau d'équipes importé dont le score (3 – 1) diffère des buts codés (2 – 1) : le rapport
le dit (« À vérifier : score du tableau 3 – 1, buts codés 2 – 1 : but manquant, en trop ou mal attribué ? », puis les écarts
période par période, P2-1567), mais le README de 07_statistiques ne citait que « Tirs : Rouen 3 dans le tableau, 2 codés »."""
from tests.test_export_partial_coding_readme_p2_2473 import _readme

ACT = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n2,06:30,A,7,tir,but\n3,05:00,B,5,tir,but\n"
       "4,05:00,B,5,tir,arret\n")


def _line(text):
    return next(l for l in text.splitlines() if l.startswith("tableau_equipes_importe.csv"))


def test_score_du_tableau_et_buts_codes_dits_dans_le_readme():
    team = "Statistique;Rouen;Nice\nP1;2;0\nP2;0;0\nP3;1;1\nP4;0;0\nButs;3;1\nTirs;3;2\n"
    line = _line(_readme([("actions.csv", ACT), ("equipes.csv", team)]))
    assert ("à vérifier (dit dans rapport_statistique.html, rien n'est corrigé) : score du tableau 3 – 1, buts codés "
            "2 – 1 : but manquant, en trop ou mal attribué ?") in line, line
    assert "P1 : Rouen 2 buts au tableau d'équipes de P1, 1 codé" in line and "&#" not in line
    assert "écarts avec les actions codées (à vérifier, rien n'est corrigé) : Tirs : Rouen 3 dans le tableau, 2 codés" in line


def test_rien_si_le_tableau_concorde():
    team = "Statistique;Rouen;Nice\nButs;2;1\nTirs;2;2\n"
    line = _line(_readme([("actions.csv", ACT), ("equipes.csv", team)]))
    assert "à vérifier" not in line, line
