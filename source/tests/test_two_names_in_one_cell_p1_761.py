"""P1-761 : deux joueuses NOMMÉES dans une case (« Dupont / Martin ») : jamais une joueuse « Dupont / Martin » inventée."""
from analytics.app_bridge import merge_csv_files


def _csv(rows, header='periode,chrono,equipe,joueur,type,issue,passeuse,gardienne'):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join([header, *rows]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_two_names_are_not_attributed_but_the_goal_is_kept():
    for cell in ('Dupont / Martin', 'Dupont & Martin', 'Dupont et Martin', 'Dupont and Martin', '7 Dupont / 8 Martin'):
        parsed, errors, conflicts = _csv([f'1,5:00,A,{cell},tir,but,Durand,'])
        assert not errors and len(parsed) == 1, cell
        assert parsed[0]['joueur'] == '' and parsed[0]['nom'] == '', cell
        assert parsed[0]['joueur2'] == 'Durand', cell
        assert 'deux joueuses' in parsed[0]['note'] and 'joueuse non attribuée' in parsed[0]['note'], cell
        assert any('joueur (2 noms / case)' in c for c in conflicts), cell


def test_two_keepers_or_passers_are_not_attributed():
    parsed, _, _ = _csv(['1,5:00,A,7,tir,arret,,Martin/Leroy', '1,4:00,A,7,tir,but,Durand + Petit,'])
    assert parsed[0]['gardienne'] == '' and 'gardienne non attribuée' in parsed[0]['note']
    assert parsed[1]['joueur2'] == '' and 'passeuse non attribuée' in parsed[1]['note']


def test_single_names_stay_read():
    rows = ['1,5:00,A,"Dupont, M.",tir,but,,', '1,4:00,A,García y López,tir,but,,', '1,3:00,A,Jean-Marie Dupont,tir,but,,',
            '1,2:00,A,7 / Dupont,tir,but,,']
    parsed, errors, conflicts = _csv(rows)
    assert not errors and all(p['joueur'] for p in parsed)
    assert not any('case' in c for c in conflicts)
