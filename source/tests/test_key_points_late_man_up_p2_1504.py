"""P2-1504 : points clés — « Granville convertit 0/1 supériorités (0 %) » sans dire que l'occasion (exclusion adverse
à P1 0:10) était écourtée par la fin de période ; seule la section Supériorité le disait (sonde du passage 563)."""
from analytics.cli import generate_report


def _keys(html):
    k = html[html.index('<section id="cles">'):]
    return k[:k.index('</section>')]


def test_occasion_ecourtee_dite_dans_les_points_cles():
    # P1-1564 : exclusion à P4 0:10 (fin du match : surnombre vraiment écourté) ; avant, P1 0:10 suivie de P2 codée
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,7:30,B,3,tir,but\n4,0:30,A,5,tir,but\n4,0:10,B,4,exclusion,\n")
    html, _ = generate_report(csv, team_names=("Granville", "Lille"))
    assert "convertit 0/1 supériorités (0 %, dont 1 écourtée par la fin de période)." in _keys(html)


def test_exclusion_poursuivie_apres_la_pause_non_ecourtee_p1_1564():
    """P1-1564 : exclusion à P1 0:10, P2 codée : le surnombre continue après la pause (art. 2.3.8.1), pas « écourtée »."""
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,0:30,A,5,tir,but\n1,0:10,B,4,exclusion,\n"
           "2,7:30,B,3,tir,but\n")
    html, _ = generate_report(csv, team_names=("Granville", "Lille"))
    keys = _keys(html)
    assert "convertit 0/1 supériorités (0 %)." in keys and "écourtée" not in keys and "supFinPeriode" not in html


def test_occasion_entiere_inchangee():
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,5:30,A,5,tir,but\n1,6:10,B,4,exclusion,\n"
           "2,7:30,B,3,tir,but\n")
    html, _ = generate_report(csv, team_names=("Granville", "Lille"))
    keys = _keys(html)
    assert "convertit 0/1 supériorités (0 %)." in keys and "écourtée" not in keys
