"""P1-1131 : colonnes « assist number » ET « assist » (nom) : passe décisive dont seul le NOM est écrit.

Avant : passeuse perdue sans le dire (la joueuse et la gardienne, elles, retombaient sur leur nom : P2-464).
Une case nom « - », « yes », un numéro ou une équipe ne devient jamais une passeuse."""
from analytics.app_bridge import merge_csv_files

HEAD = b'period,clock,team,type,result,player number,player,assist number,assist\n'


def _rows(body):
    _, parsed, errors, _ = merge_csv_files([('m.csv', HEAD + body)])
    assert not errors
    return parsed


def test_assist_name_used_when_cap_is_empty():
    rows = _rows(b'1,3:00,A,shot,goal,5,Ana,4,Bea\n1,2:00,A,shot,goal,7,,,Dupont\n')
    assert (rows[0]['joueur2'], rows[0]['nom_joueur2']) == ('4', 'Bea')
    assert rows[1]['joueur2'] == 'Dupont' and rows[1]['joueur'] == '7'


def test_placeholders_flags_and_teams_never_become_a_passer():
    rows = _rows(b'1,3:00,A,shot,goal,5,,,-\n1,2:00,A,shot,goal,5,,,yes\n1,1:00,A,shot,goal,5,,,Equipe\n')
    assert [r['joueur2'] for r in rows] == ['', '', '']
