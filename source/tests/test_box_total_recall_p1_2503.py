"""P1-2503 (sonde 690) : feuille de totaux dont la ligne « Total » (5 buts) diffère de la somme des lignes de joueuses lues (3) :
l'écart n'était dit qu'une fois, sur la page d'import ; la page Statistiques rouverte, le rapport exporté et le README du
dossier .zip donnaient 3 buts sans réserve. Maintenant rappelé tant que la feuille enregistrée est celle de cet import."""
from tests.test_score_column_recall_p1_2502 import _client_match, _readme

BOX = "equipe,bonnet,nom,buts,tirs\nA,4,Alice,1,3\nA,7,Bea,2,4\nA,Total,,5,7\nB,5,Carla,1,2\n"
GOOD = "equipe,bonnet,nom,buts,tirs\nA,4,Alice,1,3\nA,7,Bea,2,4\nA,Total,,3,7\nB,5,Carla,1,2\n"


def test_ligne_total_rappelee_page_rapport_readme():
    c, mid = _client_match(BOX)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="boxTotalRecall"' in page and "Rouen : buts 5 sur la ligne Total, 3 dans les lignes lues" in page
    assert c.get(f"/matches/{mid}/statistiques/rapport.html").text.count('id="boxTotalRecall"') == 1
    line = next(l for l in _readme(c, mid).splitlines() if "ligne Total du fichier importé" in l)
    assert "Rouen : buts 5 sur la ligne Total, 3 dans les lignes lues" in line and line.endswith(".")


def test_rien_sans_ecart_ou_apres_nouvelle_feuille():
    c, mid = _client_match(GOOD)
    assert 'id="boxTotalRecall"' not in c.get(f"/matches/{mid}/statistiques").text
    assert "ligne Total du fichier importé" not in _readme(c, mid)
    c, mid = _client_match(BOX)
    r = c.post(f"/matches/{mid}/codage/import", files=[("files", ("feuille.csv", GOOD.encode(), "text/csv"))],
               follow_redirects=False)
    assert r.status_code == 303, r.text
    assert 'id="boxTotalRecall"' not in c.get(f"/matches/{mid}/statistiques").text
