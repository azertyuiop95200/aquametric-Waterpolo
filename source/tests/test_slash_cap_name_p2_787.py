"""P2-787 : « 7/Dupont » (barre oblique après le bonnet) = bonnet 7 nommé Dupont ; « Dupont-7 » / « Dupont/7 » (nom puis
nombre, séparateur collé) traités comme « Dupont 7 » (P2-771) : reliés au bonnet 7 seulement s'il porte ce nom, sinon signalés."""
from analytics.app_bridge import merge_csv_files, split_cap_name

HEADER = 'periode,chrono,equipe,joueur,type,issue'


def _run(rows):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('a.csv', '\n'.join([HEADER, *rows]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_cap_slash_name_is_split():
    assert split_cap_name('7/Dupont') == ('7', 'Dupont')
    assert split_cap_name('#7 / Dupont') == ('7', 'Dupont')
    assert split_cap_name('7/8') == ('7/8', '')  # deux nombres : pas un nom


def test_name_dash_number_joined_when_cap_has_that_name():
    parsed, errors, conflicts = _run(['1,7:00,A,7/Dupont,tir,but', '1,6:00,A,Dupont-7,tir,arret', '1,5:00,A,7,tir,but'])
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7', '7']
    assert any('« Dupont-7 »' in c and 'relié au bonnet 7' in c for c in conflicts)


def test_name_slash_number_flagged_when_unknown():
    parsed, errors, conflicts = _run(['1,7:00,A,7 Martin,tir,but', '1,6:00,A,Dupont/7,tir,arret'])
    assert not errors and [p['joueur'] for p in parsed] == ['7', 'Dupont/7']
    assert any('« Dupont/7 »' in c and 'Non deviné' in c for c in conflicts)
