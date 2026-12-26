"""P1-1082 : 2e mi-temps importée SEULE (« Ajouter » après la 1re, ou la 2e avant la 1re) dont les quarts recommencent à 1 : avant, ses actions
étaient fondues dans les quarts 1 et 2 du codage existant (buts par période faux, au mieux un « doublon à 5 s » signalé). Renumérotée 3 et 4 comme
dans une paire MT1 + MT2 importée ensemble ; dit dans les points à vérifier. Une 2e mi-temps avec le seul quart 2 reste telle quelle (ambigu)."""
import random

import pytest

from analytics import bundle
from analytics.app_bridge import merge_csv_files
from test_add_quarter_keeps_sheet_form_p2_1072 import _add_one_by_one, _coded_and_plain
from test_same_match_same_numbers_p1_963 import ALIASES, NAMES, _match, _stats, _text


def _halves(seed):
    q = _coded_and_plain(seed) if seed % 2 else {k: [x for x in _match(seed) if x[0] == k] for k in range(1, 5)}
    return q


@pytest.mark.parametrize('seed', range(8))
def test_halves_added_one_by_one_equal_together(seed):
    q = _halves(seed)
    if seed % 3 == 0:
        files = [(f'{NAMES[T]} MT{h + 1}.csv', _text([x for x in q[2 * h + 1] + q[2 * h + 2] if x[2] == T], shift=2 * h)) for h in (0, 1) for T in 'AB']
    else:
        files = [(f'MT{h + 1}.csv', _text(q[2 * h + 1] + q[2 * h + 2], shift=2 * h)) for h in (0, 1)]
    random.Random(seed).shuffle(files)
    assert _add_one_by_one(files)[0] == _stats(files)


def test_lone_second_half_is_said_and_renumbered():
    rows = [(1, 400, 'A', '5', 'but', 'But'), (2, 300, 'B', '4', 'but', 'But')]
    said = []
    files = bundle.prepare([('MT2.csv', _text(rows).encode())], ALIASES, said)
    _csv, kept, errors, _dup = merge_csv_files(files, aliases=ALIASES)
    assert errors == [] and sorted(r['periode'] for r in kept) == [3, 4]
    assert any('2e mi-temps importée seule' in s for s in said)


def test_lone_second_half_with_quarter_two_only_is_untouched():
    rows = [(2, 300, 'B', '4', 'but', 'But')]
    files = bundle.prepare([('MT2.csv', _text(rows).encode())], ALIASES)
    assert sorted(r['periode'] for r in merge_csv_files(files, aliases=ALIASES)[1]) == [2]


def test_absolute_quarters_in_second_half_untouched():
    rows = [(3, 400, 'A', '5', 'but', 'But'), (4, 300, 'B', '4', 'but', 'But')]
    files = bundle.prepare([('MT2.csv', _text(rows).encode())], ALIASES)
    assert sorted(r['periode'] for r in merge_csv_files(files, aliases=ALIASES)[1]) == [3, 4]
