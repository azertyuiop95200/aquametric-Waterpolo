"""P1-347 : « Bilan des exclusions favorable à X (+n) » affirmé alors que des supériorités sans exclusion codée
montrent que des exclusions manquent au codage (trouvé au parcours de bout en bout du passage 206).
"""
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def test_balance_not_asserted_when_trailing_team_has_uncoded_exclusions():
    # Granville obtient 1 exclusion codée ; Rouen attaque 2 fois « en supériorité » sans exclusion de Granville codée.
    text = HEAD + ('1,7:30,A,5,tir,but,jeu_place\n'
                   '1,6:00,B,3,exclusion,,\n'
                   '2,7:00,B,9,tir,arret,superiorite\n'
                   '3,5:00,B,4,tir,but,superiorite\n'
                   '3,3:00,A,6,tir,hors_cadre,jeu_place\n')
    html, _ = generate_report(text, team_names=('Granville', 'Rouen'))
    assert 'Bilan des exclusions favorable' not in html
    assert 'Bilan des exclusions non établi' in html and 'à vérifier' in html


def test_balance_is_a_minimum_when_leader_has_uncoded_exclusions():
    # Rouen : 1 exclusion obtenue codée + 1 tir « en supériorité » sans exclusion codée -> au moins +1.
    text = HEAD + ('1,7:30,A,5,tir,but,jeu_place\n'
                   '2,7:00,A,3,exclusion,,\n'
                   '2,6:50,B,4,tir,but,superiorite\n'
                   '1,6:10,B,9,tir,arret,superiorite\n')
    html, _ = generate_report(text, team_names=('Nageuses', 'Rivales'))
    assert 'Bilan des exclusions favorable à <b>Rivales</b> (au moins +1)' in html


def test_balance_unchanged_when_all_superiorities_have_an_exclusion():
    text = HEAD + ('1,7:30,A,3,exclusion,,\n'
                   '1,7:20,B,4,tir,but,superiorite\n'
                   '2,6:00,B,2,tir,arret,jeu_place\n')
    html, _ = generate_report(text, team_names=('Nageuses', 'Rivales'))
    assert 'Bilan des exclusions favorable à <b>Rivales</b> (+1)' in html
