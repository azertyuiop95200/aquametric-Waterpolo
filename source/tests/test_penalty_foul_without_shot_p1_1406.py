"""P1-1406 : faute de penalty codée (« penalty_concede ») sans aucun tir de penalty de l'équipe adverse : le rapport
affichait « penalties obtenus 1 » et « Aucune incohérence détectée ». Signalé quand les tirs manqués de l'équipe sont
codés ; rien n'est retiré. Codage des seuls buts : pas de signalement (un penalty manqué n'y figure jamais)."""
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
BASE = ['1,7:40,A,4,tir,but,', '1,7:00,B,5,tir,arret,', '2,6:00,B,5,tir,but,', '2,5:00,A,6,tir,hors_cadre,',
        '3,4:00,A,7,penalty_concede,,']


def _html(rows):
    html, errors = generate_report(HEAD + '\n'.join(rows) + '\n', team_names=('Granville', 'Lille'))
    assert not errors
    return html


def test_penalty_foul_without_penalty_shot_is_flagged():
    html = _html(BASE + ['4,3:00,B,9,tir,hors_cadre,'])
    assert 'Lille : 1 faute de penalty adverse codée (1re : P3 04:00) pour 0 tir de penalty' in html
    assert 'Aucune incohérence détectée' not in html


def test_penalty_shot_coded_no_flag():
    html = _html(BASE + ['3,4:00,B,9,tir,arret,penalty'])
    assert 'faute de penalty adverse codée' not in html


def test_goals_only_coding_no_flag():
    html = _html(['1,7:40,A,4,tir,but,', '2,6:00,B,5,tir,but,', '3,4:00,A,7,penalty_concede,,'])
    assert 'faute de penalty adverse codée' not in html
