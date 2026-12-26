"""P1-1070 : une feuille par équipe ET par quart (« Granville Q1.csv » … « Cherbourg Q4.csv ») donne les mêmes statistiques que la même feuille découpée
par équipe seulement. Avant, le quart d'une équipe sans contre-attaque ni supériorité écrite rendait ses tirs « situation non codée » (la période du nom
n'était pas lue faute des vrais noms d'équipe), alors que les autres quarts de cette équipe en codent."""
import pytest

from analytics.app_bridge import merge_csv_files
from test_same_match_same_numbers_p1_963 import ALIASES, NAMES, _match, _stats, _text, _workbook


def _quarters(rows):
    return {q: [x for x in rows if x[0] == q] for q in range(1, 5)}


@pytest.mark.parametrize('seed', [0, 1, 2, 3, 5, 11, 17])
def test_one_file_per_team_and_quarter_equals_one_file_per_team(seed):
    rows = _match(seed)
    per_team = [(f'{NAMES[T]}.csv', _text([x for x in rows if x[2] == T])) for T in 'AB']
    quarters = _quarters(rows)
    side = lambda T, part: [x for x in part if x[2] == T]
    want = _stats(per_team)
    layouts = {
        'équipe × quart': [(f'{NAMES[T]} Q{q}.csv', _text(side(T, part))) for T in 'AB' for q, part in quarters.items()],
        'quart_équipe': [(f'Q{q}_{NAMES[T]}.csv', _text(side(T, part))) for T in 'AB' for q, part in quarters.items()],
        # 11, 17 : Cherbourg ne code AUCUNE situation ; ses mi-temps / onglets devenaient « jeu placé » par les contre-attaques de Granville.
        'équipe × mi-temps': [(f'{NAMES[T]} MT{h + 1}.csv', _text(side(T, quarters[2 * h + 1] + quarters[2 * h + 2]), shift=2 * h)) for T in 'AB' for h in (0, 1)],
        'classeur par équipe': [(f'{NAMES[T]}.xlsx', _workbook({f'Q{q}': side(T, part) for q, part in quarters.items()})) for T in 'AB'],
        'onglets équipe × quart': [('m.xlsx', _workbook({f'{NAMES[T]} Q{q}': side(T, part) for T in 'AB' for q, part in quarters.items()}))],
    }
    for name, files in layouts.items():
        assert _stats(files) == want, name


def test_a_quarter_of_one_team_is_not_coded_by_the_other_team():
    rows = [(1, 400, 'A', '5', 'but', 'But CA'), (2, 300, 'B', '4', 'but', 'But')]
    said = []
    _csv, kept, errors, _dup = merge_csv_files([('Granville Q1.csv', _text(rows[:1])), ('Cherbourg Q2.csv', _text(rows[1:]))], aliases=ALIASES, conflicts=said)
    assert errors == []
    assert any('sans situation codée' in c and 'Cherbourg Q2.csv' in c for c in said)


def test_a_quarter_without_situation_is_coded_by_the_same_team_other_quarter():
    rows = [(1, 400, 'A', '5', 'but', 'But CA'), (2, 300, 'A', '4', 'but', 'But')]
    said = []
    _csv, kept, errors, _dup = merge_csv_files([('Granville Q1.csv', _text(rows[:1])), ('Granville Q2.csv', _text(rows[1:]))], aliases=ALIASES, conflicts=said)
    assert errors == [] and not any('sans situation codée' in c for c in said)
    assert [r.get('situation') for r in kept if r.get('periode') == 2] == ['jeu_place']


def _reordered(rows):
    """Mêmes colonnes, autre ordre et autres mots (« Période », « N° », « Événement »)."""
    from test_same_match_same_numbers_p1_963 import _clock
    return 'Équipe;N°;Période;Chrono;Événement\n' + ''.join(f'{NAMES[T]};{c};{q};{_clock(t)};{w}\n' for q, t, T, c, _k, w in rows)


@pytest.mark.parametrize('seed', [12, 71])  # P2-1071 : un quart sans contre-attaque, écrit avec un autre en-tête, devenait « situation non codée »
def test_quarter_files_with_reordered_columns_are_one_sheet(seed):
    rows = _match(seed)
    quarters = _quarters(rows)
    files = [('Q1.csv', _text(quarters[1]))] + [(f'Q{q}.csv', _reordered(quarters[q])) for q in (2, 3, 4)]
    assert _stats(files) == _stats([('m.csv', _text(rows))])
