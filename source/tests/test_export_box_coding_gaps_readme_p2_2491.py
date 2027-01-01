"""P2-2491 (sonde 689) : codage + feuille de totaux par joueuse qui ne concordent pas : la page Statistiques et
rapport_statistique.html disent « Écarts avec le codage, à vérifier : Rouen : 4 buts sur la feuille importée, 2 dans le
codage », mais le README de 07_statistiques du dossier .zip disait seulement « feuille de totaux importée (3 joueuses) »."""
from tests.test_export_partial_coding_readme_p2_2473 import _readme

ACT = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n2,06:30,A,7,tir,but\n3,05:00,B,5,tir,but\n"
       "4,05:00,B,5,tir,arret\n")


def test_ecarts_feuille_codage_dits_dans_le_readme():
    box = "equipe,bonnet,nom,buts,tirs\nA,4,Alice,1,3\nA,7,Bea,3,4\nB,5,Carla,1,2\n"
    text = _readme([("actions.csv", ACT), ("feuille.csv", box)])
    line = next(l for l in text.splitlines() if l.startswith("feuille_totaux.csv"))
    assert ("feuille_totaux.csv : feuille de totaux importée (3 joueuses) — écarts avec le codage, à vérifier (dits dans "
            "rapport_statistique.html) : Rouen : 4 buts sur la feuille importée, 2 dans le codage") in line, line
    assert line.endswith("(rien n'est corrigé).")


def test_rien_si_la_feuille_concorde():
    box = "equipe,bonnet,nom,buts\nA,4,Alice,1\nA,7,Bea,1\nB,5,Carla,1\n"
    text = _readme([("actions.csv", ACT), ("feuille.csv", box)])
    assert "écarts avec le codage" not in text
    assert "feuille_totaux.csv : feuille de totaux importée (3 joueuses)." in text


def test_feuille_et_tableau_equipes_discordants_p2_2493():
    """P2-2493 : feuille par joueuse et tableau d'équipes importés discordants (dit sur la page, P1-1214) : README muet."""
    box = "equipe,bonnet,nom,buts,tirs\nA,4,Alice,1,3\nA,7,Bea,3,4\nB,5,Carla,1,2\n"
    text = _readme([("feuille.csv", box), ("equipes.csv", "Statistique;Rouen;Nice\nButs;6;1\nTirs;20;9\n")])
    line = next(l for l in text.splitlines() if l.startswith("feuille_totaux.csv"))
    assert ("— ne concorde pas avec tableau_equipes_importe.csv, à vérifier (dit dans rapport_statistique.html) : Tirs : "
            "Rouen 20 dans le tableau, 7 sur la feuille par joueuse") in line, line
    ok = _readme([("feuille.csv", box), ("equipes.csv", "Statistique;Rouen;Nice\nButs;4;1\nTirs;7;2\n")])
    assert "ne concorde pas" not in ok
