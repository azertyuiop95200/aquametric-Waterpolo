"""P1-763 : colonne receveuse AVANT la colonne passeuse : les passes décisives ne sont plus perdues selon l'ordre."""
from analytics.app_bridge import merge_csv_files


def _parse(header):
    cols = header.split(',')
    rows = []
    for t, typ, iss, j, rec, ast in (('5:00', 'passe', 'reussie', '7', '9', ''), ('3:00', 'tir', 'but', '9', '', '7')):
        vals = {'periode': '1', 'chrono': t, 'equipe': 'A', 'joueur': j, 'type': typ, 'issue': iss,
                'receveuse': rec, 'passeuse': ast}
        rows.append(','.join(vals[c] for c in cols))
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join([header, *rows]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_both_column_orders_give_the_same_result():
    for header in ('periode,chrono,equipe,joueur,type,issue,receveuse,passeuse',
                   'periode,chrono,equipe,joueur,type,issue,passeuse,receveuse'):
        parsed, errors, conflicts = _parse(header)
        assert not errors and [(p['type'], p['joueur2']) for p in parsed] == [('passe', '9'), ('tir', '7')], header
        assert not any('passeuse' in c for c in conflicts), header


def test_receiver_alone_is_still_never_an_assist():
    text = b'periode,chrono,equipe,joueur,type,issue,receveuse\n1,5:00,A,7,passe,reussie,9\n1,3:00,A,9,tir,but,7\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text)])
    assert not errors and [p['joueur2'] for p in parsed] == ['9', '']
