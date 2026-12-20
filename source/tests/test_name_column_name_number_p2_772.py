"""P2-772 : colonne nom « Dupont 7 » (nom puis nombre sans marque) à côté d'une colonne bonnet."""
from analytics.app_bridge import merge_csv_files


def _csv(header, rows):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join([header, *rows]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_scorer_name_column_repeating_the_cap():
    parsed, errors, conflicts = _csv('periode,chrono,equipe,bonnet,nom,type,issue',
                                     ['1,7:00,A,7,Dupont 7,tir,but', '1,6:00,A,7,Dupont,tir,arret'])
    assert not errors and [p['nom'] for p in parsed] == ['Dupont', 'Dupont']
    assert not any('puis' in c for c in conflicts)


def test_scorer_name_column_with_another_number_is_not_attributed():
    parsed, errors, _ = _csv('periode,chrono,equipe,bonnet,nom,type,issue', ['1,7:00,A,7,Dupont 9,tir,but'])
    assert not errors and parsed[0]['joueur'] == '7' and parsed[0]['nom'] == ''
    assert 'bonnet 7 mais nom « Dupont 9 » (nombre 9)' in parsed[0]['note'] and 'à vérifier' in parsed[0]['note']


def test_assist_name_column():
    parsed, errors, _ = _csv('periode,chrono,equipe,joueur,passeur,nom_passeur,type,issue',
                             ['1,7:00,A,7,8,Martin 8,tir,but', '1,6:00,A,7,8,Martin 9,tir,but'])
    assert not errors and parsed[0]['joueur2'] == '8' and parsed[0]['nom_joueur2'] == 'Martin'
    assert parsed[1]['joueur2'] == '8' and 'nom de la passeuse non retenu' in parsed[1]['note']


def test_goalkeeper_name_column():
    parsed, errors, _ = _csv('periode,chrono,equipe,joueur,gardienne,nom_gardienne,type,issue',
                             ['1,7:00,A,7,1,Leroy 1,tir,arret', '1,6:00,A,7,1,Leroy 13,tir,arret'])
    assert not errors and [p['nom_gardienne'] for p in parsed] == ['Leroy', 'Leroy']
    assert 'nom de la gardienne non retenu' in parsed[1]['note']


def test_names_without_number_unchanged():
    parsed, errors, _ = _csv('periode,chrono,equipe,bonnet,nom,type,issue',
                             ['1,7:00,A,7,Jean-Marie Dupont,tir,but', '1,6:00,A,8,(8) Martin,tir,but'])
    assert not errors and [p['nom'] for p in parsed] == ['Jean-Marie Dupont', 'Martin']
    assert all(not p['note'] for p in parsed)
