"""P3-19 : accords singulier / pluriel des phrases du rapport (plus de « (s) » dans le déroulé, les suites
de temps morts / exclusions, la synthèse et les infobulles de passes)."""
from analytics.report import nb


def test_nb_agrees_in_french():
    assert nb(0, 'but') == '0 but'
    assert nb(1, 'but') == '1 but'
    assert nb(3, 'but') == '3 buts'
    assert nb(2, 'penalty', 'penalties') == '2 penalties'
    assert nb(2, 'temps mort', 'temps morts') == '2 temps morts'


def test_report_has_no_parenthesised_plurals_in_flow_and_follow_ups():
    from analytics.cli import generate_report
    head = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    rows = (head + '1,7:00,A,4,tir,but\n1,6:00,B,5,tir,but\n1,5:30,A,,temps_mort\n1,5:20,A,4,tir,but\n'
            '2,6:00,B,7,exclusion\n2,5:50,A,4,tir,but,superiorite\n2,4:00,B,3,tir,but\n'
            # Tir manqué codé : sans lui, codage « buts seuls » (P1-243) et la suite en tir n'est pas mesurée (P1-257).
            '3,5:00,A,4,tir,arret\n')
    html, _ = generate_report(rows)
    for bad in ("changement(s)", "égalisation(s)", "temps mort(s)", "suivi(s)", "exclusion(s) adverse(s)", "suivie(s)"):
        assert bad not in html, bad
    assert "1 temps mort, suivi d'un tir" in html
    assert "1 exclusion adverse, suivie d'un but" in html
