"""P3-583 : rapport d'un match masculin — « Fautive » (le joueur fautif) et « provocatrice » accordés au masculin ;
« équipe fautive » (adjectif de l'équipe) reste au féminin."""
from analytics.cli import generate_report
from analytics.wording import masculinize_text

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def test_fautive_noun_is_masculinized_but_team_adjective_is_not():
    assert masculinize_text('Fautive') == 'Fautif'
    assert masculinize_text('codés avec la fautive ; une faute sans fautive codée') == \
        'codés avec le fautif ; une faute sans fautif codé'
    assert masculinize_text('fautive ni provocatrice') == 'fautif ni provocateur'
    assert masculinize_text('Équipe fautive') == 'Équipe fautive'
    assert masculinize_text("quelle équipe est fautive") == "quelle équipe est fautive"
    assert masculinize_text("la recoder sur l'équipe fautive") == "la recoder sur l'équipe fautive"


def test_men_report_fouls_table_header():
    html, errors = generate_report(HEAD + "1,7:00,A,4,exclusion,,,3\n1,6:40,B,6,tir,but,superiorite,\n",
                                   categorie='hommes')
    assert errors == []
    assert '<th>Équipe fautive</th><th>Faute</th><th>Fautif</th>' in html
    assert '<th>Fautive</th>' not in html
    women, _ = generate_report(HEAD + "1,7:00,A,4,exclusion,,,3\n1,6:40,B,6,tir,but,superiorite,\n")
    assert '<th>Équipe fautive</th><th>Faute</th><th>Fautive</th>' in women


def test_excluded_player_phrases_masculinized():
    assert masculinize_text('#11 – non – exclue pour le reste du match (3e faute personnelle)') == \
        '#11 – non – exclu pour le reste du match (3e faute personnelle)'
    assert masculinize_text('(1re : Alpha #4, exclue à P4 03:09, tir à P4 03:00)') == \
        '(1re : Alpha #4, exclu à P4 03:09, tir à P4 03:00)'
    assert masculinize_text("alors qu'elle est exclue pour le reste du match") == \
        "alors qu'il est exclu pour le reste du match"
    # Une période / valeur « exclue » (féminin grammatical, pas une joueuse) reste telle quelle.
    assert masculinize_text('valeur contradictoire exclue des totaux') == 'valeur contradictoire exclue des totaux'


def test_pass_roles_masculinized():
    assert masculinize_text('Passes avec émettrice et receveuse') == 'Passes avec émetteur et receveur'
    assert masculinize_text('il faut une passe réussie codée avec passeuse et receveuse.') == \
        'il faut une passe réussie codée avec passeur et receveur.'
    assert masculinize_text('colonne « receveuse »') == 'colonne « receveuse »'
