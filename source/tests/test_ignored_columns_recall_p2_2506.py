"""P2-2506 (sonde 690) : « Colonnes non lues » d'un import (« a.csv : « vitesse_max » », aucune statistique n'en est tirée) :
dites seulement sur la page d'import ; la page Statistiques rouverte, le rapport exporté et le README n'en disaient rien."""
from tests.test_box_warnings_recall_p1_2505 import _client
from tests.test_score_column_recall_p1_2502 import _readme

ACT = "periode,chrono,equipe,joueur,type,issue,vitesse_max\n1,07:00,A,4,tir,but,12\n2,06:00,B,5,tir,arret,10\n"


def test_colonnes_non_lues_rappelees_codage():
    c, mid = _client([("a.csv", ACT)])
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="ignoredColumnsRecall"' in page and "vitesse_max" in page
    assert c.get(f"/matches/{mid}/statistiques/rapport.html").text.count('id="ignoredColumnsRecall"') == 1
    line = next(l for l in _readme(c, mid).splitlines() if l.startswith("Colonnes non lues au dernier import"))
    assert "vitesse_max" in line and line.endswith(".")


def test_colonnes_non_lues_rappelees_feuille_seule_et_rien_sinon():
    c, mid = _client([("f.csv", "equipe,bonnet,nom,buts,couleur_bonnet\nA,4,Alice,1,bleu\nB,5,Carla,1,blanc\n")])
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="ignoredColumnsRecall"' in page and "couleur_bonnet" in page  # feuille seule (sans codage) : rappelée aussi
    c, mid = _client([("a.csv", "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n")])
    assert 'id="ignoredColumnsRecall"' not in c.get(f"/matches/{mid}/statistiques").text
    assert "Colonnes non lues au dernier import" not in _readme(c, mid)
