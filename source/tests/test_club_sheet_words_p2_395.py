"""P2-395 : écritures de feuilles de club françaises refusées « type inconnu » : « Tir réussi », « Exclu », « TM »,
« Contre-attaque but », « Engagement gagné ». « EX » reste refusé (ailleurs « EX » = extra, supériorité)."""
from analytics.app_bridge import merge_csv_files

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'


def _rows(actions):
    csv = H + ''.join(f'1,{7 - i}:00,A,5,{a},\n' for i, a in enumerate(actions))
    text, _, errors, _ = merge_csv_files([('f.csv', csv)])
    return [line.split(',')[4:7] for line in text.strip().splitlines()[1:]], errors


def test_club_words_are_read():
    rows, errors = _rows(['Tir réussi', 'Exclu', 'Exclue', 'TM', 'Contre-attaque but', 'Engagement gagné'])
    assert not errors
    assert rows == [['tir', 'but', ''], ['exclusion', '', ''], ['exclusion', '', ''], ['temps_mort', '', ''],
                    ['tir', 'but', 'contre_attaque'], ['sprint', '', '']]


def test_ex_stays_refused():
    rows, errors = _rows(['EX'])
    # P2-775 : toujours refusé, désormais avec la raison (abréviation ambiguë) au lieu de « type inconnu 'ex' ».
    assert not rows and any("abréviation « EX » ambiguë" in e for e in errors)
