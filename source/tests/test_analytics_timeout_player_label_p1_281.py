"""P1-281 : une ligne temps mort dont la colonne « joueur » porte un libellé (« temps_mort », « coach ») ne doit pas
déclencher l'alerte « joueuses identifiées à la fois par numéro et par nom » : un temps mort n'est pas une joueuse."""
from analytics.cli import generate_report

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
BASE = ("1,7:00,A,4,tir,but,jeu_place\n"
        "1,6:00,B,7,tir,arret,jeu_place\n"
        "1,5:00,B,9,tir,but,jeu_place\n")


def test_timeout_label_not_a_player():
    for label in ('temps_mort', 'coach'):
        html, err = generate_report(HEAD + BASE + f"1,4:00,B,{label},temps_mort,,\n", team_names=('Nice', 'Lille'))
        assert not err
        assert 'à la fois par numéro' not in html
        assert '1 temps mort' in html


def test_real_name_mix_still_flagged():
    html, err = generate_report(HEAD + BASE + "1,4:00,B,Dupont,tir,arret,jeu_place\n", team_names=('Nice', 'Lille'))
    assert not err
    assert 'Lille : joueuses identifiées à la fois par numéro' in html
