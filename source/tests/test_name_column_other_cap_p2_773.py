"""P2-773 : colonne nom qui porte un AUTRE bonnet (« 9 » à côté du bonnet 7) : contradiction notée, rien inventé."""
from analytics.app_bridge import merge_csv_files


def _csv(header, rows):
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join([header, *rows]).encode())])
    return parsed, errors


def test_scorer_is_not_named_with_another_cap():
    parsed, errors = _csv('periode,chrono,equipe,bonnet,nom,type,issue', ['1,7:00,A,7,9,tir,but', '1,6:00,A,7,#9,tir,arret'])
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7'] and [p['nom'] for p in parsed] == ['', '']
    assert all('bonnet 7 mais colonne nom « 9 »' in p['note'] and 'à vérifier' in p['note'] for p in parsed)


def test_assist_and_goalkeeper_clash_is_noted():
    parsed, errors = _csv('periode,chrono,equipe,joueur,passeur,nom_passeur,type,issue', ['1,7:00,A,7,8,9,tir,but'])
    assert not errors and parsed[0]['joueur2'] == '8' and 'passeuse à vérifier' in parsed[0]['note']
    parsed, errors = _csv('periode,chrono,equipe,joueur,gardienne,nom_gardienne,type,issue', ['1,7:00,A,7,1,13,tir,arret'])
    assert not errors and parsed[0]['gardienne'] == '1' and 'gardienne à vérifier' in parsed[0]['note']


def test_same_cap_repeated_is_silent():
    parsed, errors = _csv('periode,chrono,equipe,bonnet,nom,passeur,nom_passeur,gardienne,nom_gardienne,type,issue',
                          ['1,7:00,A,7,07,8,#8,1,1,tir,but'])
    assert not errors and parsed[0]['nom'] == '' and parsed[0]['note'] == ''
    assert parsed[0]['joueur2'] == '8' and parsed[0]['gardienne'] == '1'
