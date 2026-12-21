"""P1-766 / P2-767 : colonne « nom » à côté d'une colonne bonnet : deux noms, ou un bonnet écrit dans le nom."""
from analytics.app_bridge import merge_csv_files


def _csv(rows, header='periode,chrono,equipe,bonnet,nom,type,issue'):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join([header, *rows]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_two_names_beside_a_cap_keep_the_cap_not_the_name():
    for cell in ('Dupont / Martin', 'Dupont & Martin', 'Dupont et Martin'):
        parsed, errors, _ = _csv([f'1,7:00,A,7,{cell},tir,but'])
        assert not errors and len(parsed) == 1, cell
        assert parsed[0]['joueur'] == '7' and parsed[0]['nom'] == '', cell
        assert 'deux noms' in parsed[0]['note'] and 'non retenu' in parsed[0]['note'], cell


def test_two_names_do_not_name_the_cap_in_another_row():
    parsed, errors, conflicts = _csv(['1,7:00,A,7,Dupont / Martin,tir,but', '1,6:00,A,7,Dupont,tir,arret'])
    assert not errors and [p['nom'] for p in parsed] == ['Dupont', 'Dupont']
    assert not any('puis' in c for c in conflicts)


def test_cap_written_in_the_name_column():
    parsed, errors, _ = _csv(['1,7:00,A,7,(7) Dupont,tir,but', '1,6:00,A,7,Dupont (7),tir,arret'])
    assert not errors and [p['nom'] for p in parsed] == ['Dupont', 'Dupont']
    assert all('non retenu' not in p['note'] for p in parsed)


def test_contradicting_cap_in_the_name_column_is_not_attributed():
    parsed, errors, _ = _csv(['1,7:00,A,7,(9) Dupont,tir,but'])
    assert not errors and parsed[0]['joueur'] == '7' and parsed[0]['nom'] == ''
    assert 'bonnet 7 mais nom' in parsed[0]['note'] and 'à vérifier' in parsed[0]['note']


def test_single_names_beside_caps_unchanged():
    parsed, errors, _ = _csv(['1,7:00,A,7,"Dupont, M.",tir,but', '1,6:00,B,3,García y López,tir,but',
                              '1,5:00,A,8,Jean-Marie Dupont,tir,but'])
    assert not errors and [p['nom'] for p in parsed] == ['Dupont, M.', 'García y López', 'Jean-Marie Dupont']


def test_assist_name_column_beside_plain_assist_cap_column_p2_768():
    header = 'periode,chrono,equipe,joueur,passeur,nom_passeur,type,issue'
    parsed, errors, conflicts = _csv(['1,7:00,A,7,8,Martin,tir,but', '1,6:00,A,9,-,,tir,but'], header=header)
    assert not errors and parsed[0]['joueur2'] == '8' and parsed[0]['nom_joueur2'] == 'Martin'
    assert parsed[1]['joueur2'] == '' and parsed[1]['nom_joueur2'] == ''
    assert not any('non lues' in c for c in conflicts)


def test_assist_name_column_beside_named_assist_column_stays_unread_p2_768():
    header = 'periode,chrono,equipe,joueur,passeur,nom_passeur,type,issue'
    parsed, errors, conflicts = _csv(['1,7:00,A,7,Durand,Martin,tir,but'], header=header)
    assert not errors and parsed[0]['joueur2'] == 'Durand' and parsed[0]['nom_joueur2'] == ''
    assert any('nom_passeur' in c for c in conflicts)


def test_two_names_in_assist_name_column_p2_768():
    header = 'periode,chrono,equipe,joueur,passeur,nom_passeur,type,issue'
    parsed, errors, _ = _csv(['1,7:00,A,7,8,Martin / Leroy,tir,but'], header=header)
    assert not errors and parsed[0]['joueur2'] == '8' and parsed[0]['nom_joueur2'] == ''
    assert 'deux noms' in parsed[0]['note']


def test_keeper_name_column_with_cap_p2_770():
    header = 'periode,chrono,equipe,joueur,gardien,nom_gardien,type,issue'
    parsed, errors, _ = _csv(['1,7:00,A,7,1,(13) Martin,tir,arret', '1,6:00,A,7,1,(1) Martin,tir,arret',
                              '1,5:00,A,7,,(1) Martin,tir,arret', '1,4:00,A,7,1,13,tir,arret'], header=header)
    assert not errors
    # le nom « Martin » du bonnet 1 vient des lignes suivantes (même gardienne), jamais du bonnet 13 contradictoire
    assert parsed[0]['gardienne'] == '1' and 'bonnet 1 mais nom' in parsed[0]['note']
    assert [p['gardienne'] for p in parsed[1:]] == ['1', '1', '1']
    assert [p['nom_gardienne'] for p in parsed[1:3]] == ['Martin', 'Martin']


def test_contradicting_keeper_name_alone_is_dropped_p2_770():
    header = 'periode,chrono,equipe,joueur,gardien,nom_gardien,type,issue'
    parsed, errors, _ = _csv(['1,7:00,A,7,1,(13) Martin,tir,arret'], header=header)
    assert not errors and parsed[0]['gardienne'] == '1' and parsed[0]['nom_gardienne'] == ''
