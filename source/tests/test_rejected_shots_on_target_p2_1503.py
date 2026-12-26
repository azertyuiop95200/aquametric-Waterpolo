"""P2-1503 : un tir non marqué rejeté à l'import (« raté » : arrêté ou hors cadre ?) manque aussi au cadrage de
l'équipe qui tire et aux arrêts de la gardienne adverse. Sonde du passage 563 : « Arrêts % » de Lille 0 % et « Tirs
cadrés % » de Granville 100 % affichés sans réserve (seule la réussite au tir était dite surestimée)."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,0:30,A,5,tir,but\n1,0:10,B,4,exclusion,\n"
       "2,7:50,B,9,tir,arret\n2,7:30,B,3,tir,but\n")


def _cmp(html):
    cmp = html[html.index('<section id="comparatif">'):]
    return cmp[:cmp.index('</section>')]


def test_cadrage_et_arrets_adverses_avec_intervalle():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"tirs_non_marques_rejetes": {"A": 1}})
    cmp = _cmp(html)
    assert "Tirs cadrés % (sans les tirs rejetés)" in cmp and "Arrêts % (sans les tirs rejetés)" in cmp
    note = cmp[cmp.index('rejectedOnTargetNote'):]
    note = note[:note.index('</p>')]
    assert ("1 tir non marqué de Granville rejeté au dernier import (arrêté ou hors cadre ?) manque aussi au "
            "cadrage de Granville entre 1/2 = 50 % (tous hors cadre) et 2/2 = 100 % (tous arrêtés), affiché 100 % ; "
            "arrêts de la gardienne de Lille entre 0/1 = 0 % (tous hors cadre) et 1/2 = 50 % (tous arrêtés), "
            "affiché 0 %.") in note, note
    assert "de Lille rejeté" not in cmp  # rien pour l'équipe sans tir rejeté


def test_rien_sans_tir_rejete():
    for meta in (None, {"tirs_non_marques_rejetes": {}}, {"tirs_non_marques_rejetes": {"A": "x"}}):
        html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
        assert "rejectedOnTargetNote" not in html and "Arrêts % (sans" not in html
