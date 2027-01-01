"""P2-2500 (sonde 690) : feuille de totaux par joueuse dont les contrôles internes échouent (« Nice #5 : 45 min de jeu …
plus que la durée maximale du match », « Rouen #4 : 4 fautes personnelles … », « 9 arrêts + 1 buts encaissés = 10 tirs
subis, plus que les 2 tirs de Nice ») : rapport_statistique.html les dit sous « Feuille de match importée », le README de
07_statistiques du dossier .zip disait seulement « feuille de totaux importée (5 joueuses) »."""
from tests.test_export_partial_coding_readme_p2_2473 import _readme

HEAD = "equipe,bonnet,nom,buts,tirs,fautes_perso,minutes,arrets,buts_encaisses\n"


def test_controles_de_la_feuille_dits_dans_le_readme():
    box = HEAD + ("A,1,Gard,0,0,0,32:00,9,1\nA,4,Alice,1,3,4,31:00,,\nA,7,Bea,3,4,1,20:00,,\n"
                  "B,1,GB,0,0,0,32:00,2,4\nB,5,Carla,1,2,0,45:00,,\n")
    text = _readme([("feuille.csv", box)])
    line = next(l for l in text.splitlines() if l.startswith("feuille_totaux.csv — contrôles de la feuille"))
    assert line.startswith("feuille_totaux.csv — contrôles de la feuille : 3 points à vérifier (dits dans "
                           "rapport_statistique.html, rien n’est corrigé) : "), line
    assert "Nice #5 : 45 min de jeu sur la feuille" in line
    assert "Rouen #4 : 4 fautes personnelles sur la feuille" in line
    assert "% d'arrêts non fiable" in line  # entités HTML décodées
    assert line.endswith(".") and "&#" not in line


def test_rien_si_la_feuille_est_coherente():
    box = HEAD + ("A,1,Gard,0,0,0,32:00,1,1\nA,4,Alice,1,3,1,31:00,,\nB,1,GB,0,0,0,32:00,2,1\nB,5,Carla,1,2,0,30:00,,\n")
    text = _readme([("feuille.csv", box)])
    assert "contrôles de la feuille" not in text
    assert "feuille_totaux.csv : feuille de totaux importée (4 joueuses)." in text


def test_buts_encaisses_impossibles_pas_repetes():
    """Déjà dit (P1-2475) dans la ligne feuille_totaux.csv : « les gardiennes de Rouen encaissent 3 buts … » — pas répété."""
    box = "equipe,bonnet,nom,buts,buts_encaisses\nA,1,Gard,0,3\nA,4,Alice,2,\nB,1,GB,0,2\nB,5,Carla,1,\n"
    text = _readme([("feuille.csv", box)])
    assert "encaissent 3 buts" in text
    assert "contrôles de la feuille" not in text  # seul point du rapport, déjà dit
