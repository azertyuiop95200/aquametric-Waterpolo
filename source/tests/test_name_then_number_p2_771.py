"""P2-771 : « Dupont 7 » (nom puis nombre sans marque) : relié au bonnet 7 seulement si ce bonnet porte ce nom ailleurs."""
from analytics.app_bridge import merge_csv_files

HEADER = 'periode,chrono,equipe,joueur,type,issue'


def _run(*files):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([(n, '\n'.join([HEADER, *rows]).encode()) for n, rows in files],
                                           conflicts=conflicts)
    return parsed, errors, conflicts


def test_name_then_number_joined_when_cap_has_that_name():
    parsed, errors, conflicts = _run(('a.csv', ['1,7:00,A,7 Dupont,tir,but', '1,6:00,A,Dupont 7,tir,arret']))
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7']
    assert any('« Dupont 7 »' in c and 'relié au bonnet 7' in c and 'à vérifier' in c for c in conflicts)


def test_name_then_number_joined_across_files():
    parsed, errors, conflicts = _run(('a.csv', ['1,7:00,A,7 Dupont,tir,but']), ('b.csv', ['2,6:00,A,dupont 7,tir,arret']))
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7']


def test_name_then_number_not_guessed_when_cap_has_another_name():
    parsed, errors, conflicts = _run(('a.csv', ['1,7:00,A,7 Martin,tir,but', '1,6:00,A,Dupont 7,tir,arret']))
    assert not errors and [p['joueur'] for p in parsed] == ['7', 'Dupont 7']
    assert any('« Dupont 7 »' in c and 'Non deviné' in c for c in conflicts)


def test_name_then_number_alone_is_flagged_not_guessed():
    parsed, errors, conflicts = _run(('a.csv', ['1,7:00,A,Martin 9,tir,but']))
    assert not errors and parsed[0]['joueur'] == 'Martin 9'
    assert any('« Martin 9 »' in c and 'bonnet 9 ?' in c for c in conflicts)


def test_other_team_cap_with_same_name_not_joined():
    parsed, errors, _ = _run(('a.csv', ['1,7:00,B,7 Dupont,tir,but', '1,6:00,A,Dupont 7,tir,arret']))
    assert not errors and parsed[1]['joueur'] == 'Dupont 7'


def test_plain_names_and_marked_caps_unchanged():
    parsed, errors, conflicts = _run(('a.csv', ['1,7:00,A,Dupont #7,tir,but', '1,6:00,A,Dupont,tir,arret']))
    assert not errors and parsed[0]['joueur'] == '7'
    assert not any('sans marque' in c for c in conflicts)
